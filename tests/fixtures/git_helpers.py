"""Helpers that materialise deterministic, real Git repositories for tests."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_FIXED_DATE = "2026-01-01T00:00:00+00:00"
_IDENTITY = {
    "GIT_AUTHOR_DATE": _FIXED_DATE,
    "GIT_COMMITTER_DATE": _FIXED_DATE,
    "GIT_AUTHOR_NAME": "IMPACTMIND Test",
    "GIT_AUTHOR_EMAIL": "test@impactmind.local",
    "GIT_COMMITTER_NAME": "IMPACTMIND Test",
    "GIT_COMMITTER_EMAIL": "test@impactmind.local",
}


def git(root: Path, *args: str) -> str:
    """Run a git command in ``root`` with a deterministic identity."""
    environment = os.environ.copy()
    environment.update(_IDENTITY)
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
        shell=False,
    )
    return completed.stdout.strip()


def init_repo(root: Path, *, bare: bool = False, branch: str = "main") -> Path:
    """Initialise a repository (or a bare one) at ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    if bare:
        git(root, "init", "-q", "--bare")
    else:
        git(root, "init", "-q", "-b", branch)
        git(root, "config", "user.name", "IMPACTMIND Test")
        git(root, "config", "user.email", "test@impactmind.local")
        git(root, "config", "commit.gpgsign", "false")
    return root


def write_file(root: Path, relative: str, content: str | bytes) -> Path:
    """Write a file inside the repository, creating parent directories."""
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding="utf-8", newline="\n")
    return target


def commit_file(root: Path, relative: str, content: str | bytes, message: str) -> str:
    """Write a file, stage it, commit it and return the resulting SHA."""
    write_file(root, relative, content)
    git(root, "add", "--", relative)
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def commit_removal(root: Path, relative: str, message: str) -> str:
    """Delete a file, stage the deletion, commit and return the SHA."""
    (root / relative).unlink()
    git(root, "add", "-A", "--", relative)
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def commit_rename(root: Path, old: str, new: str, message: str) -> str:
    """Rename a file with Git's similarity detection and commit it."""
    git(root, "mv", old, new)
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def stage_file(root: Path, relative: str, content: str) -> None:
    """Write a file and stage it without committing."""
    write_file(root, relative, content)
    git(root, "add", "--", relative)
