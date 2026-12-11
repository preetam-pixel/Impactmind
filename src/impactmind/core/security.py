"""Repository path and Git reference validation.

Security rules implemented here:
- repository paths must resolve inside an explicitly configured allowlist;
- resolution follows symlinks, so symlink escapes are rejected by the same check;
- NUL bytes, empty paths and over-long paths are rejected before filesystem access;
- Git refs are restricted to a conservative character set so no shell metacharacters
  can reach a subprocess, even though all Git calls are already shell-free.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from impactmind.core.errors import InvalidReferenceError, PathNotAllowedError, SecurityError

_MAX_PATH_LENGTH = 4096
_SAFE_REF_PATTERN = re.compile(r"^[A-Za-z0-9._/\-@^{}~]+$")
_FORBIDDEN_REF_FRAGMENTS = ("..", "//", "\\", "@{", "^{")


def validate_repository_path(
    raw_path: str | Path,
    allowed_roots: Sequence[Path],
    *,
    must_exist: bool = True,
    max_path_length: int = _MAX_PATH_LENGTH,
) -> Path:
    """Validate and resolve a repository path against the allowlist.

    Args:
        raw_path: User-supplied path (absolute or relative).
        allowed_roots: Resolved absolute roots the path must live under. An empty
            sequence denies every path.
        must_exist: Require the resolved path to exist on disk.
        max_path_length: Reject longer input strings before touching the filesystem.

    Returns:
        The resolved absolute path.

    Raises:
        PathNotAllowedError: If the path is malformed, missing or outside the allowlist.
    """
    text = str(raw_path)
    if not text.strip():
        raise PathNotAllowedError("Repository path must not be empty")
    if "\x00" in text:
        raise PathNotAllowedError("Repository path must not contain NUL bytes")
    if len(text) > max_path_length:
        raise PathNotAllowedError(
            f"Repository path exceeds the {max_path_length}-character limit",
            details={"length": len(text), "limit": max_path_length},
        )

    try:
        candidate = Path(text).expanduser().resolve(strict=must_exist)
    except (OSError, RuntimeError) as exc:
        raise PathNotAllowedError(f"Repository path cannot be resolved: {exc}") from exc

    if not candidate.is_absolute():
        raise PathNotAllowedError("Repository path must resolve to an absolute path")

    if not allowed_roots:
        raise PathNotAllowedError("No repository roots are configured; all paths are denied")

    for root in allowed_roots:
        try:
            resolved_root = root.resolve(strict=False)
            if candidate == resolved_root or resolved_root in candidate.parents:
                return candidate
        except (OSError, RuntimeError):
            continue

    raise PathNotAllowedError(
        "Repository path is outside the configured allowlist",
        details={"path": str(candidate), "allowed_roots": [str(root) for root in allowed_roots]},
    )


def validate_ref_string(ref: str, *, allow_working_tree: bool = False) -> str:
    """Validate a Git reference or revision string.

    Permits hex SHAs, branch/tag names and simple expressions such as ``HEAD~2``.
    Rejects shell metacharacters, path traversal and whitespace.

    Args:
        ref: User-supplied revision string.
        allow_working_tree: Allow the sentinel values ``WORKING_TREE`` / ``WORKTREE``.

    Returns:
        The trimmed, validated reference.

    Raises:
        InvalidReferenceError: If the reference is not safe.
    """
    if not isinstance(ref, str) or not ref.strip():
        raise InvalidReferenceError("Git reference must not be empty")
    value = ref.strip()
    if allow_working_tree and value.upper() in {"WORKING_TREE", "WORKTREE"}:
        return "WORKING_TREE"
    if len(value) > 256:
        raise InvalidReferenceError("Git reference is too long")
    # A leading dash would be parsed as a git option even with shell=False.
    if value.startswith("-"):
        raise InvalidReferenceError("Git reference must not start with '-'")
    if any(char.isspace() for char in value):
        raise InvalidReferenceError("Git reference must not contain whitespace")
    if any(fragment in value for fragment in _FORBIDDEN_REF_FRAGMENTS):
        raise InvalidReferenceError("Git reference contains a forbidden fragment")
    if not _SAFE_REF_PATTERN.fullmatch(value):
        raise InvalidReferenceError("Git reference contains unsupported characters")
    return value


def ensure_within(root: Path, candidate: Path) -> Path:
    """Ensure ``candidate`` resolves inside ``root`` and return the resolved path."""
    resolved_root = root.resolve(strict=False)
    try:
        resolved_candidate = candidate.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise SecurityError(f"Cannot resolve candidate path: {exc}") from exc
    if resolved_candidate != resolved_root and resolved_root not in resolved_candidate.parents:
        raise PathNotAllowedError(
            "Candidate path escapes its root",
            details={"root": str(resolved_root), "candidate": str(resolved_candidate)},
        )
    return resolved_candidate


def validate_relative_repo_path(raw_path: str) -> str:
    """Validate and normalise a relative POSIX file path inside a repository."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise InvalidReferenceError("File path must not be empty")
    text = raw_path.strip().replace("\\", "/")
    if "\x00" in text or any(ord(ch) < 0x20 for ch in text):
        raise InvalidReferenceError("File path contains invalid control characters")
    if len(text) > 1024:
        raise InvalidReferenceError("File path is too long")
    while text.startswith("./"):
        text = text[2:]
    if text.startswith("/") or text.startswith("-") or ":" in text.split("/", 1)[0]:
        raise InvalidReferenceError("File path must be a relative path inside the repository")
    parts = [part for part in text.split("/") if part]
    if not parts or any(part in {".", "..", ".git"} for part in parts):
        raise InvalidReferenceError(
            "File path contains forbidden traversal or Git metadata segments"
        )
    return "/".join(parts)


def validate_git_clone_url(raw_url: str) -> str:
    """Validate a public HTTP(S) Git repository URL for anonymous cloning."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise InvalidReferenceError("Git repository URL must not be empty")
    text = raw_url.strip()
    if "\x00" in text or any(ch.isspace() or ord(ch) < 0x20 for ch in text):
        raise InvalidReferenceError(
            "Git repository URL contains invalid whitespace or control characters"
        )
    if len(text) > 2048:
        raise InvalidReferenceError("Git repository URL is too long")
    if text.startswith("-"):
        raise InvalidReferenceError("Git repository URL must not start with '-'")
    parsed = urlsplit(text)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise InvalidReferenceError("Only public http:// or https:// Git URLs are supported")
    if not parsed.netloc or not parsed.hostname:
        raise InvalidReferenceError("Git repository URL must include a valid host")
    if parsed.username or parsed.password:
        raise InvalidReferenceError("Git repository URL must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise InvalidReferenceError("Git repository URL must not contain query or fragment parts")
    if not parsed.path or parsed.path == "/":
        raise InvalidReferenceError("Git repository URL must include a repository path")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path.rstrip("/"), "", ""))


def derive_clone_dirname(clone_url: str) -> str:
    """Derive a safe directory slug from a validated Git URL."""
    parsed = urlsplit(clone_url)
    parts = [part for part in parsed.path.strip("/").split("/") if part and part not in {".", ".."}]
    if parts:
        last = parts[-1]
        if last.endswith(".git"):
            last = last[:-4]
        parts[-1] = last
    parts = [part for part in parts if part]
    raw_slug = "--".join(parts[-2:]) if len(parts) >= 2 else (parts[0] if parts else "repo")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_slug).strip(".-")
    return (safe or "repo")[:80]
