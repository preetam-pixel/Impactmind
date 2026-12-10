"""Tests for anonymous Git URL cloning, URL validation and fast-forward pull."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fixtures.git_helpers import commit_file, init_repo
from impactmind.core.config import Settings
from impactmind.core.errors import GitCommandError, InvalidReferenceError
from impactmind.core.limits import ResourceLimits
from impactmind.core.security import derive_clone_dirname, validate_git_clone_url
from impactmind.domain.repository import git as git_module
from impactmind.domain.repository import service as repo_service_module
from impactmind.domain.repository.git import GitResult, GitRunner, clone_public_repository


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "file:///etc/passwd",
        "ssh://git@github.com/org/repo.git",
        "https://user:secret@github.com/org/repo.git",
        "-uext::sh",
        "https://github.com/org/repo.git?token=1",
        "https://github.com/",
        "https://github.com/org/repo with spaces.git",
    ],
)
def test_validate_git_clone_url_rejects_unsafe_inputs(bad_url: str) -> None:
    with pytest.raises(InvalidReferenceError):
        validate_git_clone_url(bad_url)


def test_validate_and_derive_clone_dirname() -> None:
    url = validate_git_clone_url("https://github.com/encode/httpx.git/")
    assert url == "https://github.com/encode/httpx.git"
    assert derive_clone_dirname(url) == "encode--httpx"


def test_clone_public_repository_uses_non_interactive_flags_and_handles_auth_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: dict[str, Any] = {}

    def fake_run(
        command: list[str],
        **kwargs: Any,
    ) -> subprocess.CompletedProcess[str]:
        recorded["command"] = command
        recorded["env"] = kwargs["env"]
        assert kwargs["shell"] is False
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(git_module.subprocess, "run", fake_run)
    limits = ResourceLimits(
        git_timeout_seconds=30,
        max_diff_bytes=1_000_000,
        max_file_bytes=100_000,
        max_graph_nodes=1000,
        max_snippet_chars=500,
    )

    clone_public_repository(
        "https://github.com/encode/httpx.git",
        tmp_path / "httpx",
        limits,
        depth=25,
    )
    assert "--depth" in recorded["command"]
    assert "25" in recorded["command"]
    assert "--end-of-options" in recorded["command"]
    assert recorded["env"]["GIT_TERMINAL_PROMPT"] == "0"

    def auth_failed(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            command,
            128,
            stdout="",
            stderr=(
                "fatal: could not read Username for 'https://github.com': "
                "terminal prompts disabled"
            ),
        )

    monkeypatch.setattr(git_module.subprocess, "run", auth_failed)
    with pytest.raises(GitCommandError, match="without login"):
        clone_public_repository("https://github.com/private/repo.git", tmp_path / "priv", limits)


def test_clone_and_pull_endpoints_work_without_login(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_clone(
        clone_url: str,
        destination: Path,
        limits: object,
        *,
        depth: int | None = 50,
        timeout_seconds: int = 120,
    ) -> None:
        del clone_url, limits, depth, timeout_seconds
        init_repo(destination, branch="main")
        commit_file(destination, "app.py", "def run():\n    return 1\n", "initial")

    monkeypatch.setattr(repo_service_module, "clone_public_repository", fake_clone)

    cloned = client.post(
        "/api/v1/repositories/clone",
        json={"url": "https://github.com/example/sample.git", "depth": 20},
    )
    assert cloned.status_code == 201, cloned.text
    repo = cloned.json()
    assert repo["display_name"] == "example/sample"
    repo_root = Path(repo["root_path"])
    assert repo_root.is_dir()

    orig_run = GitRunner.run

    def fake_run(
        self: GitRunner,
        *args: str,
        check: bool = True,
        max_output_bytes: int | None = None,
    ) -> GitResult:
        if args[:2] == ("pull", "--ff-only"):
            commit_file(self.root, "app.py", "def run():\n    return 2\n", "second commit")
            return GitResult(stdout="Fast-forward\n", stderr="", returncode=0)
        return orig_run(self, *args, check=check, max_output_bytes=max_output_bytes)

    monkeypatch.setattr(GitRunner, "run", fake_run)

    pulled = client.post(f"/api/v1/repositories/{repo['repository_id']}/pull")
    assert pulled.status_code == 200, pulled.text

    history = client.get(f"/api/v1/repositories/{repo['repository_id']}/history")
    assert history.status_code == 200
    assert history.json()[0]["message_summary"] == "second commit"
