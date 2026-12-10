"""Repository management against real temporary Git repositories."""

from __future__ import annotations

from pathlib import Path

import pytest

from fixtures.git_helpers import commit_file, git, init_repo, write_file
from fixtures.path_helpers import create_directory_link, remove_directory_link
from impactmind.contracts.repository import RepositoryRef
from impactmind.core.config import Settings
from impactmind.core.errors import (
    GitCommandError,
    InvalidReferenceError,
    InvalidRepositoryError,
    PathNotAllowedError,
)
from impactmind.domain.repository.service import RepositoryService

pytestmark = pytest.mark.integration


def _allowed_root(settings: Settings) -> Path:
    return settings.allowed_repo_root_paths[0]


def test_register_and_describe_real_repository(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "demo")
    first = commit_file(root, "app.py", 'x = 1\n', "initial commit")
    second = commit_file(root, "app.py", 'x = 2\n', "update x")
    git(root, "checkout", "-q", "-b", "feature")

    service = RepositoryService(settings)
    registration = service.register("Demo", root)
    assert isinstance(registration, RepositoryRef)
    assert registration.root_path == str(root.resolve())
    assert registration.default_branch == "main"
    assert registration.display_name == "Demo"

    inspection = service.describe(root)
    assert inspection.head is not None
    assert inspection.head.sha == second
    assert inspection.head.short_sha == second[:7]
    assert inspection.head.parents == (first,)
    assert inspection.head.message_summary == "update x"
    assert inspection.head.authored_at.tzinfo is not None
    assert inspection.current_branch == "feature"
    assert {branch.name for branch in inspection.branches} == {"main", "feature"}
    assert next(branch for branch in inspection.branches if branch.name == "feature").is_current
    assert inspection.is_dirty is False


def test_describe_detects_uncommitted_changes(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "dirty")
    commit_file(root, "app.py", "x = 1\n", "initial")
    write_file(root, "app.py", "x = 2\n")

    inspection = RepositoryService(settings).describe(root)
    assert inspection.is_dirty is True


def test_empty_repository_has_no_head(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "empty")
    inspection = RepositoryService(settings).describe(root)
    assert inspection.head is None
    assert inspection.default_branch == "main"


def test_non_repository_directory_is_rejected(settings: Settings) -> None:
    plain = _allowed_root(settings) / "not-a-repo"
    plain.mkdir()
    # On hosts where a parent directory is itself a Git work tree, Git walks up to it;
    # the allowlist re-check then rejects that out-of-scope root. Both outcomes are safe.
    with pytest.raises((InvalidRepositoryError, PathNotAllowedError)):
        RepositoryService(settings).describe(plain)


def test_corrupt_repository_metadata_is_rejected(settings: Settings) -> None:
    broken = _allowed_root(settings) / "corrupt"
    broken.mkdir()
    # An invalid gitdir file makes Git fail immediately instead of walking up
    # to a parent work tree on this host.
    (broken / ".git").write_text("gitdir: /definitely/not/a/real/path\n", encoding="utf-8")
    with pytest.raises(InvalidRepositoryError):
        RepositoryService(settings).describe(broken)


def test_bare_repository_is_rejected(settings: Settings) -> None:
    bare = init_repo(_allowed_root(settings) / "bare.git", bare=True)
    with pytest.raises(InvalidRepositoryError):
        RepositoryService(settings).describe(bare)


def test_path_outside_allowlist_is_rejected(settings: Settings) -> None:
    outside = _allowed_root(settings).parent / "outside-repo"
    init_repo(outside)
    with pytest.raises(PathNotAllowedError):
        RepositoryService(settings).describe(outside)


def test_subdirectory_resolves_to_repository_root(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "nested")
    commit_file(root, "src/app.py", "x = 1\n", "initial")
    inspection = RepositoryService(settings).describe(root / "src")
    assert inspection.root_path == str(root.resolve())


def test_symlink_escape_is_rejected(settings: Settings) -> None:
    outside = init_repo(_allowed_root(settings).parent / "symlink-target")
    commit_file(outside, "app.py", "x\n", "initial")
    link = _allowed_root(settings) / "escape"
    create_directory_link(link, outside)
    try:
        with pytest.raises(PathNotAllowedError):
            RepositoryService(settings).describe(link)
    finally:
        remove_directory_link(link)


def test_resolve_ref_accepts_sha_short_sha_head_branch_and_tag(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "refs")
    first = commit_file(root, "app.py", "x = 1\n", "first commit")
    second = commit_file(root, "app.py", "x = 2\n", "second commit")
    git(root, "tag", "v1.0", first)

    service = RepositoryService(settings)
    assert service.resolve_ref(root, "HEAD").sha == second
    assert service.resolve_ref(root, second).sha == second
    assert service.resolve_ref(root, second[:8]).sha == second
    assert service.resolve_ref(root, "HEAD~1").sha == first
    assert service.resolve_ref(root, "main").sha == second
    assert service.resolve_ref(root, "v1.0").sha == first


@pytest.mark.parametrize(
    "bad_ref", ["missing-branch", "0" * 40, "HEAD; rm -rf /", "--upload-pack=x"]
)
def test_resolve_ref_rejects_invalid_references(settings: Settings, bad_ref: str) -> None:
    root = init_repo(_allowed_root(settings) / "bad-refs")
    commit_file(root, "app.py", "x\n", "initial")
    service = RepositoryService(settings)
    with pytest.raises((InvalidReferenceError, GitCommandError)):
        service.resolve_ref(root, bad_ref)


def test_history_is_newest_first_with_parent_links(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "history")
    shas = [
        commit_file(root, "app.py", f"x = {index}\n", f"commit {index}")
        for index in range(3)
    ]
    history = RepositoryService(settings).history(root, limit=10)
    assert [commit.sha for commit in history] == list(reversed(shas))
    assert history[0].parents == (shas[1],)
    assert history[1].parents == (shas[0],)
    assert history[2].parents == ()
    assert len(RepositoryService(settings).history(root, limit=1)) == 1


def test_empty_display_name_is_rejected(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "no-name")
    commit_file(root, "app.py", "x\n", "initial")
    with pytest.raises(InvalidRepositoryError):
        RepositoryService(settings).register("   ", root)
