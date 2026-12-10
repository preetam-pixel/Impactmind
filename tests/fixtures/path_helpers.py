"""Cross-platform filesystem-link helpers for security tests.

Windows does not permit ordinary directory symlinks without elevated privileges, but
directory junctions provide the same resolution behaviour for allowlist tests and do
not require elevation. Every test that creates a link must remove it with
:func:`remove_directory_link` so pytest cleanup cannot follow it into the target.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest


def create_directory_link(link: Path, target: Path) -> str:
    """Create a directory symlink, falling back to a Windows junction.

    Returns the mechanism actually used (``symlink`` or ``junction``). Skips the test
    only when neither mechanism is available on the host.
    """
    if link.exists() or link.is_symlink():
        raise FileExistsError(f"link path already exists: {link}")
    link.parent.mkdir(parents=True, exist_ok=True)

    try:
        link.symlink_to(target, target_is_directory=True)
        return "symlink"
    except OSError as symlink_error:
        if os.name == "nt":
            completed = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode == 0 and link.exists():
                return "junction"
        pytest.skip(f"directory links are not permitted in this environment: {symlink_error}")


def remove_directory_link(link: Path) -> None:
    """Remove a link created by :func:`create_directory_link` without following it."""
    if link.is_symlink() or link.exists():
        link.rmdir()
