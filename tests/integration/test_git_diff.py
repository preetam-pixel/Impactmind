"""Git engine to diff engine integration on real repositories."""

from __future__ import annotations

from pathlib import Path

import pytest

from fixtures.git_helpers import (
    commit_file,
    commit_removal,
    git,
    init_repo,
    stage_file,
    write_file,
)
from impactmind.contracts.changes import DiffPayload
from impactmind.contracts.common import ChangeType
from impactmind.core.config import Settings
from impactmind.core.errors import ResourceLimitError
from impactmind.domain.changes.service import ChangeService
from impactmind.domain.repository.service import RepositoryService

pytestmark = pytest.mark.integration


def _services(settings: Settings) -> tuple[RepositoryService, ChangeService]:
    return RepositoryService(settings), ChangeService(settings)


def _allowed_root(settings: Settings) -> Path:
    return settings.allowed_repo_root_paths[0]


def test_commit_pair_diff_produces_typed_changes(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "pair")
    commit_file(root, "app.py", "x = 1\nprint('one')\n", "initial")
    second = commit_file(root, "app.py", "x = 2\nprint('one')\nprint('two')\n", "update")

    repos, changes = _services(settings)
    payload = repos.diff_commits(root, "HEAD~1", "HEAD")
    assert isinstance(payload, DiffPayload)
    assert payload.source == "commits"
    assert payload.target_commit == second
    assert payload.byte_size == len(payload.text.encode("utf-8"))
    assert "diff --git" in payload.text

    parsed = changes.from_diff(payload)
    assert len(parsed) == 1
    change = parsed[0]
    assert change.path == "app.py"
    assert change.change_type is ChangeType.MODIFIED
    assert change.language == "python"
    assert change.unsupported_language is False
    assert (change.insertions, change.deletions) == (2, 1)
    assert [line.kind for line in change.hunks] == ["deleted", "added", "context", "added"]


def test_arbitrary_base_target_diff(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "range")
    first = commit_file(root, "a.py", "a = 1\n", "first")
    commit_file(root, "b.py", "b = 1\n", "second")
    commit_file(root, "c.py", "c = 1\n", "third")

    repos, changes = _services(settings)
    payload = repos.diff_commits(root, first, "HEAD")
    assert {change.path for change in changes.from_diff(payload)} == {"b.py", "c.py"}


def test_added_and_deleted_files(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "add-delete")
    first = commit_file(root, "removed.py", "def old():\n    pass\n", "add file")
    second = commit_file(root, "added.py", "def new():\n    pass\n", "add new file")
    third = commit_removal(root, "removed.py", "remove file")

    repos, changes = _services(settings)
    payload = repos.diff_commits(root, first, third)
    by_path = {change.path: change for change in changes.from_diff(payload)}
    assert by_path["added.py"].change_type is ChangeType.ADDED
    assert by_path["added.py"].insertions == 2
    assert by_path["removed.py"].change_type is ChangeType.DELETED
    assert by_path["removed.py"].deletions == 2
    assert by_path["removed.py"].old_path == "removed.py"
    assert second != third


def test_rename_is_detected_by_similarity(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "rename")
    original = "".join(f"value_{index} = {index}\n" for index in range(30))
    first = commit_file(root, "old_name.py", original, "add file")
    git(root, "mv", "old_name.py", "new_name.py")
    write_file(root, "new_name.py", original.replace("value_0 = 0", "value_0 = 99"))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "rename and tweak")
    second = git(root, "rev-parse", "HEAD")

    repos, changes = _services(settings)
    payload = repos.diff_commits(root, first, second)
    parsed = changes.from_diff(payload)
    assert len(parsed) == 1
    assert parsed[0].change_type is ChangeType.RENAMED
    assert parsed[0].old_path == "old_name.py"
    assert parsed[0].path == "new_name.py"


def test_working_tree_diff_includes_staged_and_unstaged_changes(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "working")
    commit_file(root, "unstaged.py", "x = 1\n", "initial")
    commit_file(root, "staged.py", "y = 1\n", "second")

    write_file(root, "unstaged.py", "x = 2\n")
    stage_file(root, "staged.py", "y = 2\n")

    repos, changes = _services(settings)
    payload = repos.diff_working_tree(root)
    assert payload.source == "working_tree"
    assert payload.target_commit is None
    assert payload.base_commit is not None
    assert {change.path for change in changes.from_diff(payload)} == {"unstaged.py", "staged.py"}


def test_working_tree_diff_excludes_untracked_files(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "untracked")
    commit_file(root, "tracked.py", "x = 1\n", "initial")
    write_file(root, "untracked.py", "y = 1\n")

    repos, changes = _services(settings)
    assert changes.from_diff(repos.diff_working_tree(root)) == ()


def test_binary_file_is_flagged_without_hunks(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "binary")
    commit_file(root, "data.bin", b"\x00\x01\x02original", "add binary")
    commit_file(root, "data.bin", b"\x00\x01\x02modified", "change binary")

    repos, changes = _services(settings)
    parsed = changes.from_diff(repos.diff_commits(root, "HEAD~1", "HEAD"))
    assert len(parsed) == 1
    assert parsed[0].binary is True
    assert parsed[0].hunks == ()
    assert parsed[0].language is None


def test_language_flags_and_ignored_directory(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "languages")
    commit_file(root, "Main.java", "class Main {}\n", "initial")
    commit_file(root, "main.go", "package main\n", "initial go")
    commit_file(root, "Main.java", "class Main { int x; }\n", "java change")
    commit_file(root, "main.go", "package main\nvar x = 1\n", "go change")
    commit_file(root, "node_modules/pkg/index.js", "x = 1;\n", "dep baseline")
    commit_file(root, "node_modules/pkg/index.js", "x = 2;\n", "dep change")

    repos, changes = _services(settings)
    parsed = changes.from_diff(repos.diff_commits(root, "HEAD~5", "HEAD"))
    by_path = {change.path: change for change in parsed}
    assert set(by_path) == {"Main.java", "main.go"}
    assert by_path["Main.java"].unsupported_language is True
    assert by_path["main.go"].unsupported_language is True


def test_identical_commits_produce_no_changes(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "identical")
    commit_file(root, "app.py", "x = 1\n", "initial")
    repos, changes = _services(settings)
    payload = repos.diff_commits(root, "HEAD", "HEAD")
    assert payload.text == ""
    assert changes.from_diff(payload) == ()


def test_oversized_diff_is_rejected(settings: Settings) -> None:
    root = init_repo(_allowed_root(settings) / "large")
    commit_file(root, "big.py", "x = 1\n", "initial")
    commit_file(root, "big.py", "".join(f"line{i} = {i}\n" for i in range(200)), "large change")

    small = settings.model_copy(update={"max_diff_bytes": 64})
    repos, _ = _services(small)
    with pytest.raises(ResourceLimitError):
        repos.diff_commits(root, "HEAD~1", "HEAD")
