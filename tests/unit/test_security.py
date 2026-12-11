"""Path allowlist and Git reference security tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from impactmind.core.errors import InvalidReferenceError, PathNotAllowedError
from impactmind.core.security import (
    ensure_within,
    validate_ref_string,
    validate_relative_repo_path,
    validate_repository_path,
)


def test_path_inside_allowlist_accepted(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    resolved = validate_repository_path(repo, [tmp_path.resolve()])
    assert resolved == repo.resolve()


def test_path_outside_allowlist_rejected(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-repo"
    with pytest.raises(PathNotAllowedError):
        validate_repository_path(outside, [tmp_path.resolve()], must_exist=False)


def test_traversal_outside_allowlist_rejected(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    with pytest.raises(PathNotAllowedError):
        validate_repository_path(
            allowed / ".." / ".." / "secret", [allowed.resolve()], must_exist=False
        )


def test_empty_allowlist_denies_everything(tmp_path: Path) -> None:
    with pytest.raises(PathNotAllowedError):
        validate_repository_path(tmp_path, [], must_exist=False)


@pytest.mark.parametrize("bad", ["", "   ", "\x00", "a" * 5000])
def test_malformed_paths_rejected(bad: str, tmp_path: Path) -> None:
    with pytest.raises(PathNotAllowedError):
        validate_repository_path(bad, [tmp_path.resolve()], must_exist=False, max_path_length=100)


def test_missing_path_rejected_when_required(tmp_path: Path) -> None:
    with pytest.raises(PathNotAllowedError):
        validate_repository_path(tmp_path / "missing", [tmp_path.resolve()], must_exist=True)


@pytest.mark.parametrize(
    "ref",
    ["abc1234", "HEAD", "HEAD~2", "feature/my-branch", "v1.2.3", "a" * 40],
)
def test_safe_references_accepted(ref: str) -> None:
    assert validate_ref_string(ref) == ref


@pytest.mark.parametrize(
    "ref",
    [
        "main; rm -rf /",
        "$(id)",
        "`whoami`",
        "../secret",
        "HEAD..OTHER",
        "feature with spaces",
        "branch\nname",
        "a|b",
    ],
)
def test_unsafe_references_rejected(ref: str) -> None:
    with pytest.raises(InvalidReferenceError):
        validate_ref_string(ref)


def test_working_tree_sentinel_supported() -> None:
    assert validate_ref_string("worktree", allow_working_tree=True) == "WORKING_TREE"


def test_ensure_within_accepts_child_and_rejects_outside(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    child = root / "a" / "b.txt"
    child.parent.mkdir()
    child.touch()
    assert ensure_within(root, child) == child.resolve()
    with pytest.raises(PathNotAllowedError):
        ensure_within(root, tmp_path / "other.txt")


def test_validate_relative_repo_path() -> None:
    assert validate_relative_repo_path("./src\\pkg/app.py") == "src/pkg/app.py"
    bad_paths = (
        "",
        "../secret.py",
        "/etc/passwd",
        "C:/foo.py",
        ".git/config",
        "-flag.py",
        "a\x00b",
    )
    for bad in bad_paths:
        with pytest.raises(InvalidReferenceError):
            validate_relative_repo_path(bad)
