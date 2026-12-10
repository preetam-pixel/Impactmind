"""Security tests for Git execution, refs and resource limits."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

import impactmind.domain.repository.git as git_module
from fixtures.git_helpers import commit_file, init_repo
from impactmind.core.config import Settings
from impactmind.core.errors import GitCommandError, InvalidReferenceError, ResourceLimitError
from impactmind.core.limits import ResourceLimits
from impactmind.core.security import validate_ref_string
from impactmind.domain.repository.git import GitRunner
from impactmind.domain.repository.service import RepositoryService

pytestmark = pytest.mark.security


def _runner(settings: Settings, root: Path | None = None) -> GitRunner:
    return GitRunner(root or Path("."), ResourceLimits.from_settings(settings))


def _fake_completion(command: list[str], stdout: str = "", stderr: str = "", code: int = 0) -> Any:
    return subprocess.CompletedProcess(command, code, stdout=stdout, stderr=stderr)


def test_git_uses_argument_array_without_shell(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    def fake_run(command: list[str], **kwargs: Any) -> Any:
        captured["command"] = command
        captured["kwargs"] = kwargs
        return _fake_completion(command)

    monkeypatch.setattr(git_module.subprocess, "run", fake_run)
    root = settings.allowed_repo_root_paths[0]
    GitRunner(root, ResourceLimits.from_settings(settings)).run("status", "--porcelain")

    command = captured["command"]
    assert isinstance(command, list)
    assert command[:2] == ["git", "-C"]
    assert command[2:] == [str(root), "status", "--porcelain"]
    assert captured["kwargs"]["shell"] is False
    assert captured["kwargs"]["timeout"] == settings.git_timeout_seconds
    assert captured["kwargs"]["check"] is False


def test_diff_disables_external_drivers(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    def fake_run(command: list[str], **kwargs: Any) -> Any:
        captured["command"] = command
        return _fake_completion(command)

    monkeypatch.setattr(git_module.subprocess, "run", fake_run)
    _runner(settings).diff("HEAD")

    command = captured["command"]
    assert "--no-ext-diff" in command
    assert "--no-textconv" in command
    assert "--no-color" in command
    assert "--find-renames" in command
    assert command[-2:] == ["HEAD", "--"]


def test_timeout_raises_typed_error(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(command: list[str], **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(git_module.subprocess, "run", fake_run)
    with pytest.raises(GitCommandError) as exc:
        _runner(settings).run("status")
    assert exc.value.code == "GIT_COMMAND_FAILED"
    assert exc.value.details["timeout_seconds"] == settings.git_timeout_seconds


def test_spawn_failure_raises_typed_error(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(command: list[str], **kwargs: Any) -> Any:
        raise OSError("git missing")

    monkeypatch.setattr(git_module.subprocess, "run", fake_run)
    with pytest.raises(GitCommandError):
        _runner(settings).run("status")


def test_output_limit_raises_typed_error(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(command: list[str], **kwargs: Any) -> Any:
        return _fake_completion(command, stdout="x" * 50)

    monkeypatch.setattr(git_module.subprocess, "run", fake_run)
    with pytest.raises(ResourceLimitError):
        _runner(settings).run("status", max_output_bytes=10)


@pytest.mark.parametrize(
    "bad_ref",
    [
        "main; rm -rf /",
        "$(id)",
        "`whoami`",
        "../secret",
        "HEAD..OTHER",
        "--upload-pack=evil",
        "-d",
        "a|b",
        "branch with spaces",
    ],
)
def test_unsafe_references_rejected(bad_ref: str) -> None:
    with pytest.raises(InvalidReferenceError):
        validate_ref_string(bad_ref)


def test_git_failure_details_are_typed(settings: Settings) -> None:
    root = init_repo(settings.allowed_repo_root_paths[0] / "failure")
    commit_file(root, "app.py", "x = 1\n", "initial")
    service = RepositoryService(settings)
    with pytest.raises(GitCommandError) as exc:
        service.resolve_ref(root, "HEAD~99")
    assert exc.value.code == "GIT_COMMAND_FAILED"
    assert "ref" in exc.value.details
