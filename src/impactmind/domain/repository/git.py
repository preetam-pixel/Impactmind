"""Shell-free Git command execution.

Every command is an argument array passed to ``subprocess.run`` with ``shell=False``.
User-supplied refs are validated by ``core.security.validate_ref_string`` before they
reach this module, and Git-specific hardening flags disable external diff drivers and
textconv filters so reading a repository can never execute repository-provided code.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from impactmind.core.errors import GitCommandError, ResourceLimitError
from impactmind.core.limits import ResourceLimits

# Deterministic, non-interactive Git environment. GIT_CONFIG_NOSYSTEM prevents a
# machine-level config from defining external diff or filter drivers.
_GIT_ENV_OVERRIDES: dict[str, str] = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_ATTR_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_LFS_SKIP_SMUDGE": "1",
    "GIT_ASKPASS": "",
    "SSH_ASKPASS": "",
    "LC_ALL": "C",
}

# Flags appended to every diff invocation: no hooks, no filters, no colour codes.
_DIFF_SAFETY_FLAGS: tuple[str, ...] = (
    "--no-ext-diff",
    "--no-textconv",
    "--no-color",
    "--find-renames",
)


@dataclass(frozen=True)
class GitResult:
    """Captured output of one Git command."""

    stdout: str
    stderr: str
    returncode: int


class GitRunner:
    """Run Git commands against one validated repository root."""

    def __init__(self, root: Path, limits: ResourceLimits) -> None:
        self._root = root
        self._limits = limits

    @property
    def root(self) -> Path:
        """The validated repository root."""
        return self._root

    def run(
        self,
        *args: str,
        check: bool = True,
        max_output_bytes: int | None = None,
    ) -> GitResult:
        """Execute ``git -C <root> <args>`` without a shell.

        Args:
            *args: Git arguments. Callers must validate any user-supplied value first.
            check: Raise ``GitCommandError`` when the exit status is non-zero.
            max_output_bytes: Override the stdout size cap (defaults to max_diff_bytes).

        Raises:
            GitCommandError: On timeout, spawn failure or non-zero exit when ``check``.
            ResourceLimitError: When stdout exceeds the configured size cap.
        """
        command = ["git", "-C", str(self._root), *args]
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith("GIT_")
            and key.upper() not in {"SSH_ASKPASS", "SSH_AUTH_SOCK", "GIT_ASKPASS"}
        }
        environment.update(_GIT_ENV_OVERRIDES)
        inline_config = [
            ("core.longpaths", "true"),
            ("core.hooksPath", os.devnull),
            ("diff.external", ""),
            ("filter.lfs.clean", ""),
            ("filter.lfs.smudge", ""),
            ("filter.lfs.process", ""),
            ("filter.lfs.required", "false"),
            ("safe.directory", str(self._root)),
        ]
        environment["GIT_CONFIG_COUNT"] = str(len(inline_config))
        for index, (key, value) in enumerate(inline_config):
            environment[f"GIT_CONFIG_KEY_{index}"] = key
            environment[f"GIT_CONFIG_VALUE_{index}"] = value

        limit = self._limits.max_diff_bytes if max_output_bytes is None else max_output_bytes
        chunk_size = 65_536
        stderr_cap = 1_048_576

        try:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=environment,
                shell=False,
            )
        except OSError as exc:
            raise GitCommandError(
                "Git executable could not be started",
                details={"command": "git " + " ".join(args), "reason": str(exc)},
            ) from exc

        timed_out = threading.Event()

        def _on_timeout() -> None:
            timed_out.set()
            proc.kill()

        timer = threading.Timer(self._limits.git_timeout_seconds, _on_timeout)
        timer.daemon = True

        stderr_chunks: list[bytes] = []

        def _drain_stderr() -> None:
            pipe = proc.stderr
            if pipe is None:
                return
            total_err = 0
            try:
                while True:
                    chunk = pipe.read(chunk_size)
                    if not chunk:
                        break
                    if total_err < stderr_cap:
                        remaining_err = stderr_cap - total_err
                        stderr_chunks.append(chunk[:remaining_err])
                        total_err += min(len(chunk), remaining_err)
            except OSError:
                pass

        stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
        stdout_chunks: list[bytes] = []
        total_stdout = 0
        deadline = time.monotonic() + self._limits.git_timeout_seconds

        timer.start()
        stderr_thread.start()
        try:
            stdout_pipe = proc.stdout
            if stdout_pipe is not None:
                while True:
                    chunk = stdout_pipe.read(chunk_size)
                    if not chunk:
                        break
                    total_stdout += len(chunk)
                    if total_stdout > limit:
                        timer.cancel()
                        proc.kill()
                        with contextlib.suppress(subprocess.TimeoutExpired):
                            proc.wait(timeout=5)
                        raise ResourceLimitError(
                            "git output exceeds the configured size limit",
                            details={"label": "git output", "size": total_stdout, "limit": limit},
                        )
                    stdout_chunks.append(chunk)

            remaining = max(0.05, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=5)
                raise GitCommandError(
                    "Git command exceeded the configured timeout",
                    details={
                        "command": "git " + " ".join(args),
                        "timeout_seconds": self._limits.git_timeout_seconds,
                    },
                ) from exc
        finally:
            timer.cancel()
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    with contextlib.suppress(OSError):
                        pipe.close()
            stderr_thread.join(timeout=1.0)

        if timed_out.is_set():
            raise GitCommandError(
                "Git command exceeded the configured timeout",
                details={
                    "command": "git " + " ".join(args),
                    "timeout_seconds": self._limits.git_timeout_seconds,
                },
            )

        stdout_text = b"".join(stdout_chunks).decode("utf-8", errors="replace")
        stderr_text = b"".join(stderr_chunks).decode("utf-8", errors="replace")
        returncode = int(proc.returncode or 0)

        if check and returncode != 0:
            raise GitCommandError(
                "Git command failed",
                details={
                    "command": "git " + " ".join(args),
                    "returncode": returncode,
                    "stderr": stderr_text.strip()[:500],
                },
            )

        return GitResult(
            stdout=stdout_text,
            stderr=stderr_text,
            returncode=returncode,
        )

    def diff(self, *revisions: str) -> str:
        """Return a rename-aware unified diff for the given revision arguments."""
        return self.run("diff", *_DIFF_SAFETY_FLAGS, *revisions, "--").stdout


def clone_public_repository(
    clone_url: str,
    destination: Path,
    limits: ResourceLimits,
    *,
    depth: int | None = 50,
    timeout_seconds: int = 120,
) -> None:
    """Clone a public HTTP(S) repository non-interactively without credentials."""
    command = [
        "git",
        "clone",
        "--config",
        f"core.hooksPath={os.devnull}",
    ]
    if depth is not None:
        command.extend(["--depth", str(depth)])
    command.extend(["--end-of-options", clone_url, str(destination)])

    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
        and key.upper() not in {"SSH_ASKPASS", "SSH_AUTH_SOCK", "GIT_ASKPASS"}
    }
    environment.update(_GIT_ENV_OVERRIDES)

    effective_timeout = max(limits.git_timeout_seconds, timeout_seconds)
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            shell=False,
            timeout=effective_timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitCommandError(
            "Git clone exceeded the configured timeout",
            details={"url": clone_url, "timeout_seconds": effective_timeout},
        ) from exc
    except OSError as exc:
        raise GitCommandError(
            "Git executable could not be started",
            details={"url": clone_url, "reason": str(exc)},
        ) from exc

    if completed.returncode != 0:
        stderr = completed.stderr.strip()[:500]
        lowered = stderr.lower()
        if "could not read username" in lowered or "authentication failed" in lowered:
            message = (
                "Repository requires authentication; "
                "only public Git URLs without login are supported"
            )
        else:
            message = f"Git clone failed: {stderr or 'unknown error'}"
        raise GitCommandError(
            message,
            details={"url": clone_url, "returncode": completed.returncode, "stderr": stderr},
        )
