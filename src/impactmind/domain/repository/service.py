"""Repository registration, inspection, history and raw diff production.

This service owns all Git knowledge. It returns typed contracts and a bounded
``DiffPayload``; the changes domain parses that payload without importing this module.
"""

from __future__ import annotations

import difflib
import os
import shutil
import stat
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from impactmind.contracts.api import ProposedFileInput
from impactmind.contracts.changes import DiffPayload
from impactmind.contracts.repository import (
    BranchRef,
    CommitRef,
    RepositoryInspection,
    RepositoryRef,
)
from impactmind.core.config import Settings
from impactmind.core.constants import IGNORED_DIRECTORIES
from impactmind.core.errors import (
    GitCommandError,
    InvalidReferenceError,
    InvalidRepositoryError,
    PathNotAllowedError,
)
from impactmind.core.limits import ResourceLimits, enforce_size
from impactmind.core.security import (
    derive_clone_dirname,
    ensure_within,
    validate_git_clone_url,
    validate_ref_string,
    validate_relative_repo_path,
    validate_repository_path,
)
from impactmind.domain.repository.git import GitRunner, clone_public_repository

_COMMIT_FORMAT = "%H%x1f%h%x1f%s%x1f%aI%x1f%P"
_BRANCH_FORMAT = "%(refname:short)%1f%(objectname)%1f%(HEAD)"
_MAX_HISTORY = 1000


@dataclass(frozen=True)
class ResolvedDiff:
    """A diff and the exact commit references resolved while producing it.

    Passing both through orchestration avoids re-resolving the same refs, which was
    the dominant cost of a commit-pair analysis in Phase 9 measurements.
    """

    payload: DiffPayload
    base: CommitRef | None
    target: CommitRef | None


def _parse_commit_line(line: str) -> CommitRef:
    """Parse one commit record emitted with ``_COMMIT_FORMAT``."""
    fields = line.strip("\x1e").split("\x1f")
    if len(fields) != 5:
        raise GitCommandError(
            "Unexpected Git commit record", details={"record": line[:200]}
        )
    sha, short_sha, subject, authored_at, parents = fields
    try:
        parsed_date = datetime.fromisoformat(authored_at)
    except ValueError as exc:
        raise GitCommandError(
            "Git commit date could not be parsed", details={"value": authored_at}
        ) from exc
    return CommitRef(
        sha=sha,
        short_sha=short_sha,
        message_summary=subject,
        authored_at=parsed_date,
        parents=tuple(parents.split()) if parents else (),
    )


def _force_rmtree(path: Path) -> None:
    """Remove a directory tree even when Git packfiles are marked read-only on Windows."""

    def _on_error(func: Callable[[str], object], target: str, _exc_info: object) -> None:
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            func(target)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onerror=_on_error)


def _git_header_paths(rel_path: str) -> tuple[str, str]:
    if " " in rel_path or '"' in rel_path:
        escaped = rel_path.replace('"', '\\"')
        return f'"a/{escaped}"', f'"b/{escaped}"'
    return f"a/{rel_path}", f"b/{rel_path}"


def _build_file_diff_section(rel_path: str, old_text: str | None, new_text: str) -> str:
    """Build a Git-style unified diff section for one new or modified file."""
    new_norm = new_text.replace("\r\n", "\n")
    old_norm = None if old_text is None else old_text.replace("\r\n", "\n")
    if old_norm == new_norm:
        return ""
    header_a, header_b = _git_header_paths(rel_path)
    lines = [f"diff --git {header_a} {header_b}"]
    if old_norm is None:
        lines.append("new file mode 100644")
        diff_lines = list(
            difflib.unified_diff(
                [],
                new_norm.splitlines(),
                fromfile="/dev/null",
                tofile=f"b/{rel_path}",
                lineterm="",
            )
        )
        if diff_lines:
            lines.extend(diff_lines)
        else:
            lines.append("--- /dev/null")
            lines.append(f"+++ b/{rel_path}")
        return "\n".join(lines)

    diff_lines = list(
        difflib.unified_diff(
            old_norm.splitlines(),
            new_norm.splitlines(),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            lineterm="",
        )
    )
    if not diff_lines:
        return ""
    lines.extend(diff_lines)
    return "\n".join(lines)


class RepositoryService:
    """High-level, allowlist-enforced operations on local Git repositories."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._limits = ResourceLimits.from_settings(settings)

    def _runner(
        self,
        raw_path: str | Path,
        *,
        allowed_roots: tuple[Path, ...] | None = None,
    ) -> GitRunner:
        """Validate the path and resolve it to its allowlisted repository root.

        Accepting a subdirectory is safe only because the resolved top-level is validated
        against the allowlist a second time. Both Git facts are requested in one process;
        Phase 10 measured two separate ``rev-parse`` calls here on every operation.
        """
        effective_roots = (
            self._settings.allowed_repo_root_paths if allowed_roots is None else allowed_roots
        )
        root = validate_repository_path(
            raw_path,
            effective_roots,
            must_exist=True,
        )
        probe = GitRunner(root, self._limits)
        result = probe.run(
            "rev-parse",
            "--is-inside-work-tree",
            "--show-toplevel",
            check=False,
            max_output_bytes=4096,
        )
        lines = result.stdout.splitlines()
        if result.returncode != 0 or not lines or lines[0].strip() != "true":
            raise InvalidRepositoryError(
                "Path is not a Git working tree",
                details={"path": str(root), "stderr": result.stderr.strip()[:300]},
            )
        if len(lines) < 2 or not lines[1].strip():
            raise InvalidRepositoryError(
                "Git working tree could not be resolved",
                details={"path": str(root), "stderr": result.stderr.strip()[:300]},
            )
        top = Path(lines[1].strip()).resolve()
        validated_top = validate_repository_path(
            top,
            effective_roots,
            must_exist=True,
        )
        return GitRunner(validated_top, self._limits)

    def _show_commit(self, runner: GitRunner, ref: str) -> CommitRef:
        """Resolve one validated ref with a single ``git show`` process."""
        safe_ref = validate_ref_string(ref)
        result = runner.run(
            "show",
            "-s",
            f"--format={_COMMIT_FORMAT}",
            "--end-of-options",
            f"{safe_ref}^{{commit}}",
            check=False,
        )
        if result.returncode != 0:
            raise GitCommandError(
                "Git reference did not resolve to a commit",
                details={"ref": safe_ref, "stderr": result.stderr.strip()[:300]},
            )
        return _parse_commit_line(result.stdout)

    def _resolve_head(self, runner: GitRunner) -> CommitRef | None:
        """Return HEAD, or ``None`` for a repository with no commits yet."""
        result = runner.run(
            "show",
            "-s",
            f"--format={_COMMIT_FORMAT}",
            "--end-of-options",
            "HEAD^{commit}",
            check=False,
        )
        if result.returncode != 0:
            return None
        return _parse_commit_line(result.stdout)

    def _branches(self, runner: GitRunner) -> tuple[BranchRef, ...]:
        """List local branches with their commit and current-branch flag."""
        current = runner.run("symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip()
        result = runner.run("for-each-ref", f"--format={_BRANCH_FORMAT}", "refs/heads")
        branches: list[BranchRef] = []
        for line in result.stdout.splitlines():
            fields = line.split("\x1f")
            if len(fields) != 3:
                continue
            name, sha, head_marker = fields
            branches.append(
                BranchRef(
                    name=name,
                    commit_sha=sha,
                    is_current=bool(head_marker.strip()) or name == current,
                )
            )
        return tuple(branches)

    def describe(self, path: str | Path) -> RepositoryInspection:
        """Validate and inspect a repository without persisting anything."""
        runner = self._runner(path)

        head = self._resolve_head(runner)
        branches = self._branches(runner)
        current = (
            runner.run("symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip() or None
        )
        dirty = bool(runner.run("status", "--porcelain").stdout.strip())

        branch_names = [branch.name for branch in branches]
        default: str | None
        if "main" in branch_names:
            default = "main"
        elif "master" in branch_names:
            default = "master"
        else:
            default = current or (branch_names[0] if branch_names else None)

        return RepositoryInspection(
            root_path=str(runner.root),
            default_branch=default,
            current_branch=current,
            head=head,
            branches=branches,
            is_dirty=dirty,
        )

    def register(self, display_name: str, path: str | Path) -> RepositoryRef:
        """Validate a repository and return a typed registration record."""
        if not display_name.strip():
            raise InvalidRepositoryError("Repository display name must not be empty")
        inspection = self.describe(path)
        return RepositoryRef(
            repository_id=uuid4(),
            display_name=display_name.strip(),
            root_path=inspection.root_path,
            default_branch=inspection.default_branch,
        )

    def clone(
        self,
        url: str,
        *,
        display_name: str | None = None,
        depth: int | None = 50,
    ) -> RepositoryRef:
        """Clone a public HTTP(S) Git repository into the allowlist without login."""
        roots = self._settings.allowed_repo_root_paths
        if not roots:
            raise PathNotAllowedError(
                "No repository roots are configured; set IMPACTMIND_ALLOWED_REPO_ROOTS first"
            )
        safe_url = validate_git_clone_url(url)
        slug = derive_clone_dirname(safe_url)
        clone_parent = ensure_within(roots[0], roots[0] / "_cloned")
        clone_parent.mkdir(parents=True, exist_ok=True)
        destination = ensure_within(clone_parent, clone_parent / slug)
        if destination.exists():
            destination = ensure_within(
                clone_parent, clone_parent / f"{slug}-{uuid4().hex[:6]}"
            )
        try:
            clone_public_repository(safe_url, destination, self._limits, depth=depth)
            resolved_name = (display_name or "").strip() or slug.replace("--", "/")
            return self.register(resolved_name, destination)
        except Exception:
            if destination.exists():
                shutil.rmtree(destination, ignore_errors=True)
            raise

    @contextmanager
    def clone_temporary(
        self,
        urls: Sequence[str],
        *,
        depth: int | None = 150,
        on_source_start: Callable[[int, int, str], None] | None = None,
    ) -> Iterator[list[tuple[str, Path, str]]]:
        """Clone public HTTP(S) Git URLs into a transient folder without registering them."""
        roots = self._settings.allowed_repo_root_paths
        if not roots:
            raise PathNotAllowedError(
                "No repository roots are configured; set IMPACTMIND_ALLOWED_REPO_ROOTS first"
            )
        safe_urls = [validate_git_clone_url(url) for url in urls]
        tmp_parent = ensure_within(roots[0], roots[0] / "_ml_tmp")
        tmp_parent.mkdir(parents=True, exist_ok=True)
        session_dir = Path(tempfile.mkdtemp(prefix="train-", dir=tmp_parent))
        cloned: list[tuple[str, Path, str]] = []
        try:
            total = len(safe_urls)
            for idx, safe_url in enumerate(safe_urls):
                slug = derive_clone_dirname(safe_url)
                display_name = slug.replace("--", "/")
                if on_source_start is not None:
                    on_source_start(idx, total, display_name)
                dest = ensure_within(session_dir, session_dir / f"{idx:02d}-{slug}")
                clone_public_repository(safe_url, dest, self._limits, depth=depth)
                cloned.append((display_name, dest, safe_url))
            yield cloned
        finally:
            _force_rmtree(session_dir)
            try:
                if tmp_parent.is_dir() and not any(tmp_parent.iterdir()):
                    tmp_parent.rmdir()
            except OSError:
                pass

    def pull(self, path: str | Path) -> RepositoryInspection:
        """Fast-forward pull the latest commits for a repository without interactive login."""
        runner = self._runner(path)
        result = runner.run("pull", "--ff-only", check=False)
        if result.returncode != 0:
            raise GitCommandError(
                f"Git pull failed: {result.stderr.strip()[:300] or 'unable to fast-forward'}",
                details={"path": str(runner.root), "stderr": result.stderr.strip()[:500]},
            )
        return self.describe(runner.root)

    def resolve_ref(self, path: str | Path, ref: str) -> CommitRef:
        """Resolve a validated Git reference to a full ``CommitRef``."""
        validate_ref_string(ref)
        runner = self._runner(path)
        return self._show_commit(runner, ref)

    def history(
        self, path: str | Path, *, limit: int = 20, ref: str = "HEAD"
    ) -> tuple[CommitRef, ...]:
        """Return the most recent commits reachable from ``ref``, newest first."""
        safe_ref = validate_ref_string(ref)
        bounded = max(1, min(limit, _MAX_HISTORY))
        runner = self._runner(path)
        if safe_ref == "HEAD" and self._resolve_head(runner) is None:
            return ()
        result = runner.run(
            "log", f"--format={_COMMIT_FORMAT}", f"-n{bounded}", safe_ref, check=False
        )
        if result.returncode != 0:
            raise GitCommandError(
                "Git history could not be read",
                details={"ref": safe_ref, "stderr": result.stderr.strip()[:300]},
            )
        return tuple(
            _parse_commit_line(line) for line in result.stdout.splitlines() if line.strip()
        )

    def read_file_text(self, path: str | Path, rel_path: str) -> tuple[str, str]:
        """Return normalised relative path and UTF-8 text for one file inside the repository."""
        runner = self._runner(path)
        clean_path = validate_relative_repo_path(rel_path)
        target = ensure_within(runner.root, runner.root / clean_path)
        if not target.is_file():
            raise InvalidReferenceError(f"File '{clean_path}' does not exist in the repository")
        raw = target.read_bytes()
        enforce_size(raw, self._limits.max_file_bytes, "repository file")
        if b"\x00" in raw:
            raise InvalidReferenceError(f"File '{clean_path}' appears to be binary")
        return clean_path, raw.decode("utf-8", errors="replace")

    def diff_commits_with_refs(
        self,
        path: str | Path,
        base_ref: str,
        target_ref: str,
        *,
        allowed_roots: tuple[Path, ...] | None = None,
    ) -> ResolvedDiff:
        """Produce a bounded diff and return the commits resolved during that work.

        One validated runner serves path resolution, both commit lookups and the diff.
        This replaced three separate runner constructions in the Phase 9 code path.
        """
        validate_ref_string(base_ref)
        validate_ref_string(target_ref)
        runner = self._runner(path, allowed_roots=allowed_roots)
        base = self._show_commit(runner, base_ref)
        target = self._show_commit(runner, target_ref)
        text = runner.diff(base.sha, target.sha)
        payload = DiffPayload(
            text=text,
            source="commits",
            byte_size=len(text.encode("utf-8")),
            base_commit=base.sha,
            target_commit=target.sha,
        )
        return ResolvedDiff(payload=payload, base=base, target=target)

    def diff_commits(self, path: str | Path, base_ref: str, target_ref: str) -> DiffPayload:
        """Produce a bounded unified diff between two validated references."""
        return self.diff_commits_with_refs(path, base_ref, target_ref).payload

    def diff_proposed_files_with_refs(
        self, path: str | Path, proposed_files: Sequence[ProposedFileInput]
    ) -> ResolvedDiff:
        """Build a bounded unified diff against proposed pre-commit files."""
        runner = self._runner(path)
        head = self._resolve_head(runner)
        sections: list[str] = []
        seen: set[str] = set()
        for item in proposed_files:
            clean_path = validate_relative_repo_path(item.path)
            if clean_path in seen:
                raise InvalidReferenceError(f"Duplicate proposed file path: {clean_path}")
            seen.add(clean_path)
            content_bytes = item.content.encode("utf-8", errors="replace")
            enforce_size(content_bytes, self._limits.max_file_bytes, "proposed file")
            if b"\x00" in content_bytes:
                raise InvalidReferenceError(f"Proposed file '{clean_path}' must be UTF-8 text")
            existing_path = ensure_within(runner.root, runner.root / clean_path)
            old_text: str | None = None
            if existing_path.is_file():
                raw = existing_path.read_bytes()
                if len(raw) <= self._limits.max_file_bytes and b"\x00" not in raw:
                    old_text = raw.decode("utf-8", errors="replace")
            section = _build_file_diff_section(clean_path, old_text, item.content)
            if section:
                sections.append(section)

        text = "\n".join(sections) + ("\n" if sections else "")
        raw_diff = text.encode("utf-8")
        enforce_size(raw_diff, self._limits.max_diff_bytes, "diff")
        payload = DiffPayload(
            text=text,
            source="proposed_files",
            byte_size=len(raw_diff),
            base_commit=head.sha if head else None,
            target_commit=None,
        )
        return ResolvedDiff(payload=payload, base=head, target=None)

    def diff_working_tree_with_refs(
        self, path: str | Path, *, include_untracked: bool = False
    ) -> ResolvedDiff:
        """Diff the working tree and return the HEAD commit resolved during that work."""
        runner = self._runner(path)
        head = self._resolve_head(runner)
        sections: list[str] = []
        if head is not None:
            tracked_diff = runner.diff("HEAD")
            if tracked_diff.strip():
                sections.append(tracked_diff.rstrip("\n"))
        if include_untracked:
            untracked = runner.run(
                "ls-files", "--others", "--exclude-standard", check=False
            ).stdout.splitlines()
            for raw_rel in sorted(untracked):
                rel = raw_rel.strip().replace("\\", "/")
                if not rel:
                    continue
                if any(part in IGNORED_DIRECTORIES for part in rel.split("/")):
                    continue
                candidate = ensure_within(runner.root, runner.root / rel)
                if not candidate.is_file():
                    continue
                raw = candidate.read_bytes()
                if len(raw) > self._limits.max_file_bytes or b"\x00" in raw:
                    continue
                section = _build_file_diff_section(rel, None, raw.decode("utf-8", errors="replace"))
                if section:
                    sections.append(section)
        text = "\n".join(sections) + ("\n" if sections else "")
        raw_diff = text.encode("utf-8")
        enforce_size(raw_diff, self._limits.max_diff_bytes, "diff")
        payload = DiffPayload(
            text=text,
            source="working_tree",
            byte_size=len(raw_diff),
            base_commit=head.sha if head else None,
            target_commit=None,
        )
        return ResolvedDiff(payload=payload, base=head, target=None)

    def diff_working_tree(self, path: str | Path) -> DiffPayload:
        """Produce a bounded diff of staged and unstaged changes relative to HEAD.

        Untracked files are intentionally excluded: they are not part of Git's index or
        HEAD tree and must be staged before analysis. This is recorded in Phase 2 evidence.
        """
        return self.diff_working_tree_with_refs(path).payload

    def read_commit_file_log(
        self,
        path: str | Path,
        *,
        ref: str = "HEAD",
        limit: int = 300,
    ) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
        """Return ``(commit_sha, author_email, touched_paths)`` newest-first, safely."""
        safe_ref = validate_ref_string(ref)
        bounded = max(1, min(limit, _MAX_HISTORY))
        runner = self._runner(path)
        result = runner.run(
            "log",
            "--format=__COMMIT__%H%x1f%ae",
            "--name-only",
            f"-n{bounded}",
            safe_ref,
            check=False,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return ()

        entries: list[tuple[str, str, tuple[str, ...]]] = []
        current_sha: str | None = None
        current_author = "unknown"
        current_files: list[str] = []

        for raw_line in result.stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("__COMMIT__"):
                if current_sha is not None:
                    entries.append((current_sha, current_author, tuple(current_files)))
                header = line[len("__COMMIT__") :]
                parts = header.split("\x1f", 1)
                current_sha = parts[0].strip()
                current_author = (parts[1] if len(parts) > 1 else "").strip().lower() or "unknown"
                current_files = []
            elif current_sha is not None:
                current_files.append(line.replace("\\", "/"))

        if current_sha is not None:
            entries.append((current_sha, current_author, tuple(current_files)))
        return tuple(entries)

    def list_tree_blobs(
        self,
        path: str | Path,
        ref: str,
        *,
        extensions: tuple[str, ...] = (".py",),
        max_files: int | None = None,
        allowed_roots: tuple[Path, ...] | None = None,
    ) -> tuple[tuple[str, str, int], ...]:
        """Return sorted ``(rel_path, blob_sha, size)`` entries for a Git commit tree."""
        safe_ref = validate_ref_string(ref)
        runner = self._runner(path, allowed_roots=allowed_roots)
        result = runner.run("ls-tree", "-r", "-l", "-z", safe_ref, check=False)
        if result.returncode != 0 or not result.stdout:
            return ()

        limit = self._limits.max_graph_nodes if max_files is None else max_files
        blobs: list[tuple[str, str, int]] = []
        for entry in result.stdout.split("\x00"):
            if not entry or "\t" not in entry:
                continue
            meta, raw_rel = entry.split("\t", 1)
            parts = meta.split()
            if len(parts) < 4:
                continue
            _mode, obj_type, blob_sha, size_token = parts[0], parts[1], parts[2], parts[3]
            if obj_type != "blob" or size_token == "-":
                continue
            try:
                size = int(size_token)
            except ValueError:
                continue
            if size > self._limits.max_file_bytes:
                continue
            rel = raw_rel.replace("\\", "/").lstrip("/")
            if not rel:
                continue
            segments = rel.split("/")
            if any(
                seg in IGNORED_DIRECTORIES or seg.startswith(".")
                for seg in segments[:-1]
            ):
                continue
            if extensions and not any(rel.lower().endswith(ext) for ext in extensions):
                continue
            blobs.append((rel, blob_sha, size))

        blobs.sort(key=lambda item: item[0])
        return tuple(blobs[:limit])

    def read_blob_text(
        self,
        path: str | Path,
        blob_sha: str,
        *,
        allowed_roots: tuple[Path, ...] | None = None,
    ) -> str | None:
        """Read UTF-8 text for one Git blob SHA, or ``None`` if binary."""
        safe_sha = validate_ref_string(blob_sha)
        runner = self._runner(path, allowed_roots=allowed_roots)
        result = runner.run(
            "cat-file",
            "blob",
            safe_sha,
            check=False,
            max_output_bytes=self._limits.max_file_bytes,
        )
        if result.returncode != 0:
            raise GitCommandError(
                "Git blob could not be read",
                details={"blob": safe_sha, "stderr": result.stderr.strip()[:300]},
            )
        if "\x00" in result.stdout:
            return None
        return result.stdout

    def collect_sources_at_ref(
        self,
        path: str | Path,
        ref: str,
        *,
        extensions: tuple[str, ...] = (".py",),
        max_files: int | None = None,
        allowed_roots: tuple[Path, ...] | None = None,
    ) -> dict[str, str]:
        """Read supported UTF-8 source files from a historical Git tree snapshot."""
        safe_ref = validate_ref_string(ref)
        runner = self._runner(path, allowed_roots=allowed_roots)
        entries = self.list_tree_blobs(
            runner.root,
            safe_ref,
            extensions=extensions,
            max_files=max_files,
            allowed_roots=allowed_roots,
        )
        sources: dict[str, str] = {}
        blob_cache: dict[str, str | None] = {}
        for rel_path, blob_sha, _size in entries:
            if blob_sha not in blob_cache:
                result = runner.run(
                    "cat-file",
                    "blob",
                    validate_ref_string(blob_sha),
                    check=False,
                    max_output_bytes=self._limits.max_file_bytes,
                )
                if result.returncode != 0:
                    raise GitCommandError(
                        "Git blob could not be read",
                        details={
                            "ref": safe_ref,
                            "path": rel_path,
                            "stderr": result.stderr.strip()[:300],
                        },
                    )
                blob_cache[blob_sha] = None if "\x00" in result.stdout else result.stdout
            text = blob_cache[blob_sha]
            if text is not None:
                sources[rel_path] = text
        return sources
