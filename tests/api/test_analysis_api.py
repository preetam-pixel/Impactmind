"""End-to-end API tests for repository, analysis, status and report endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from fixtures.git_helpers import commit_file, init_repo
from impactmind.core.config import Settings


@pytest.fixture
def sample_repository(settings: Settings) -> tuple[Path, str, str]:
    """Create a real Git repository with a measurable source change."""
    root = settings.allowed_repo_root_paths[0] / "sample"
    init_repo(root)
    base = commit_file(
        root,
        "pkg/core.py",
        "def calculate(value):\n    return value + 1\n",
        "add core function",
    )
    commit_file(
        root,
        "pkg/consumer.py",
        "from pkg.core import calculate\n\ndef run(value):\n    return calculate(value)\n",
        "add consumer",
    )
    commit_file(
        root,
        "tests/test_core.py",
        "from pkg.core import calculate\n\ndef test_calculate():\n    assert calculate(1) == 2\n",
        "add regression test",
    )
    target = commit_file(
        root,
        "pkg/core.py",
        "def calculate(value):\n    if value < 0:\n        return 0\n    return value + 2\n",
        "change core branch",
    )
    return root, base, target


def _register(client: TestClient, root: Path) -> str:
    response = client.post(
        "/api/v1/repositories",
        json={"display_name": "Sample", "path": str(root)},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["repository_id"])


def _analyse(
    client: TestClient, repository_id: str, base: str, target: str
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/analyses",
        json={
            "repository_id": repository_id,
            "base_ref": base,
            "target_ref": target,
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_repository_registration_list_and_real_history(
    client: TestClient, sample_repository: tuple[Path, str, str]
) -> None:
    root, base, target = sample_repository
    repository_id = _register(client, root)

    listed = client.get("/api/v1/repositories")
    assert listed.status_code == 200
    assert [item["repository_id"] for item in listed.json()] == [repository_id]
    assert listed.json()[0]["root_path"] == str(root.resolve())
    assert listed.json()[0]["default_branch"] == "main"

    history = client.get(f"/api/v1/repositories/{repository_id}/history")
    assert history.status_code == 200
    commits = history.json()
    assert len(commits) == 4
    assert commits[0]["sha"] == target
    assert commits[-1]["sha"] == base
    assert all(commit["message_summary"] for commit in commits)


def test_analysis_pipeline_status_result_and_history(
    client: TestClient, sample_repository: tuple[Path, str, str]
) -> None:
    _, base, target = sample_repository
    repository_id = _register(client, sample_repository[0])
    created = _analyse(client, repository_id, base, target)
    analysis_id = str(created["analysis_id"])
    assert created["status"] == "queued"

    status = client.get(f"/api/v1/analyses/{analysis_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "succeeded"
    assert status.json()["prediction_mode"] == "heuristic"
    assert status.json()["risk_category"] in {"Low", "Medium", "High"}
    assert status.json()["changed_file_count"] >= 1
    assert status.json()["finished_at"]

    result = client.get(f"/api/v1/analyses/{analysis_id}/result")
    assert result.status_code == 200
    payload = result.json()
    assert payload["analysis_id"] == analysis_id
    assert payload["schema_version"] == "analysis-1.0"
    assert payload["base_commit"]["sha"] == base
    assert payload["target_commit"]["sha"] == target
    assert any(item["path"] == "pkg/core.py" for item in payload["changed_files"])
    assert payload["prediction_mode"] == "heuristic"
    assert payload["test_recommendations"]
    assert all(item["executed"] is False for item in payload["test_recommendations"])
    assert payload["stage_timings_ms"]

    history = client.get("/api/v1/analyses")
    assert history.status_code == 200
    assert [item["analysis_id"] for item in history.json()] == [analysis_id]
    assert history.json()[0]["status"] == "succeeded"


def test_queued_analysis_has_no_result_yet(
    client: TestClient,
    sample_repository: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, base, target = sample_repository
    repository_id = _register(client, sample_repository[0])
    monkeypatch.setattr(BackgroundTasks, "add_task", lambda *_args, **_kwargs: None)
    created = _analyse(client, repository_id, base, target)
    analysis_id = str(created["analysis_id"])

    status = client.get(f"/api/v1/analyses/{analysis_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "queued"

    result = client.get(f"/api/v1/analyses/{analysis_id}/result")
    assert result.status_code == 409
    assert result.json()["code"] == "ANALYSIS_NOT_READY"


def test_report_endpoints_render_all_formats(
    client: TestClient, sample_repository: tuple[Path, str, str]
) -> None:
    _, base, target = sample_repository
    repository_id = _register(client, sample_repository[0])
    analysis_id = str(_analyse(client, repository_id, base, target)["analysis_id"])

    json_report = client.get(f"/api/v1/analyses/{analysis_id}/report?format=json")
    assert json_report.status_code == 200
    assert json_report.headers["content-type"].startswith("application/json")
    assert "attachment" in json_report.headers["content-disposition"]
    assert json_report.json()["base_commit"]["sha"] == base

    csv_report = client.get(f"/api/v1/analyses/{analysis_id}/report?format=csv")
    assert csv_report.status_code == 200
    assert csv_report.headers["content-type"].startswith("text/csv")
    assert "changed_file,pkg/core.py" in csv_report.text


@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_report_rejects_unknown_analysis(
    client: TestClient, fmt: str, sample_repository: tuple[Path, str, str]
) -> None:
    _register(client, sample_repository[0])
    missing = "00000000-0000-4000-8000-000000000000"
    response = client.get(f"/api/v1/analyses/{missing}/report?format={fmt}")
    assert response.status_code == 404
    assert response.json()["code"] == "ANALYSIS_NOT_FOUND"


def test_repository_errors_are_stable(
    client: TestClient, sample_repository: tuple[Path, str, str], settings: Settings
) -> None:
    root, _, _ = sample_repository
    _register(client, root)

    missing_id = "00000000-0000-4000-8000-000000000001"
    missing = client.get(f"/api/v1/repositories/{missing_id}/history")
    assert missing.status_code == 404
    assert missing.json()["code"] == "REPOSITORY_NOT_FOUND"

    bare_repo = settings.allowed_repo_root_paths[0] / "bare.git"
    init_repo(bare_repo, bare=True)
    invalid = client.post(
        "/api/v1/repositories",
        json={"display_name": "Invalid", "path": str(bare_repo)},
    )
    assert invalid.status_code == 422, invalid.text
    assert invalid.json()["code"] == "INVALID_REPOSITORY"


def test_analysis_validation_errors(
    client: TestClient, sample_repository: tuple[Path, str, str]
) -> None:
    root, base, _ = sample_repository
    repository_id = _register(client, root)

    unknown = client.post(
        "/api/v1/analyses",
        json={"repository_id": "00000000-0000-4000-8000-000000000002", "base_ref": base},
    )
    assert unknown.status_code == 404

    partial_refs = client.post(
        "/api/v1/analyses",
        json={"repository_id": repository_id, "base_ref": base},
    )
    assert partial_refs.status_code == 400
    assert partial_refs.json()["code"] == "INVALID_REFERENCE"

    missing_analysis = client.get("/api/v1/analyses/00000000-0000-4000-8000-000000000003")
    assert missing_analysis.status_code == 404
    assert missing_analysis.json()["code"] == "ANALYSIS_NOT_FOUND"


def test_delete_analysis_and_cascade_delete_repository(
    client: TestClient, sample_repository: tuple[Path, str, str]
) -> None:
    root, base, target = sample_repository
    repository_id = _register(client, root)
    first_id = str(_analyse(client, repository_id, base, target)["analysis_id"])
    second_id = str(_analyse(client, repository_id, base, target)["analysis_id"])

    # Delete a single analysis
    delete_one = client.delete(f"/api/v1/analyses/{first_id}")
    assert delete_one.status_code == 204
    assert client.get(f"/api/v1/analyses/{first_id}").status_code == 404
    assert [item["analysis_id"] for item in client.get("/api/v1/analyses").json()] == [second_id]

    missing_delete = client.delete(f"/api/v1/analyses/{first_id}")
    assert missing_delete.status_code == 404

    # Delete repository cascades remaining analyses without removing local disk files
    delete_repo = client.delete(f"/api/v1/repositories/{repository_id}")
    assert delete_repo.status_code == 204
    assert client.get("/api/v1/repositories").json() == []
    assert client.get("/api/v1/analyses").json() == []
    assert root.is_dir() and (root / "pkg" / "core.py").is_file()

    assert client.delete(f"/api/v1/repositories/{repository_id}").status_code == 404


def test_repository_files_and_pre_commit_analysis_api(
    client: TestClient, sample_repository: tuple[Path, str, str]
) -> None:
    root, base, _ = sample_repository
    repository_id = _register(client, root)

    files_resp = client.get(f"/api/v1/repositories/{repository_id}/files")
    assert files_resp.status_code == 200
    assert "pkg/core.py" in files_resp.json()

    file_resp = client.get(
        f"/api/v1/repositories/{repository_id}/file",
        params={"path": "pkg/core.py"},
    )
    assert file_resp.status_code == 200
    assert file_resp.json()["path"] == "pkg/core.py"
    original_content = file_resp.json()["content"]

    invalid_mix = client.post(
        "/api/v1/analyses",
        json={
            "repository_id": repository_id,
            "base_ref": base,
            "proposed_files": [{"path": "pkg/core.py", "content": original_content}],
        },
    )
    assert invalid_mix.status_code == 400
    assert invalid_mix.json()["code"] == "INVALID_REFERENCE"

    invalid_path = client.post(
        "/api/v1/analyses",
        json={
            "repository_id": repository_id,
            "proposed_files": [{"path": "../escape.py", "content": "x = 1\n"}],
        },
    )
    assert invalid_path.status_code == 400
    assert invalid_path.json()["code"] == "INVALID_REFERENCE"

    created = client.post(
        "/api/v1/analyses",
        json={
            "repository_id": repository_id,
            "proposed_files": [
                {
                    "path": "pkg/precommit_helper.py",
                    "content": "def helper(x):\n    return x * 3\n",
                }
            ],
        },
    )
    assert created.status_code == 202, created.text
    analysis_id = created.json()["analysis_id"]
    result = client.get(f"/api/v1/analyses/{analysis_id}/result")
    assert result.status_code == 200
    payload = result.json()
    assert payload["comparison_kind"] == "proposed_files"
    assert any(item["path"] == "pkg/precommit_helper.py" for item in payload["changed_files"])


def test_fresh_app_import_and_report_downloads(
    settings: Settings, sample_repository: tuple[Path, str, str]
) -> None:
    from impactmind.api.main import create_app
    from impactmind.reports.builder import build_csv, build_json

    assert callable(build_csv) and callable(build_json)
    root, base, target = sample_repository
    fresh_app = create_app(settings)
    with TestClient(fresh_app) as fresh_client:
        repo_id = _register(fresh_client, root)
        created = _analyse(fresh_client, repo_id, base, target)
        analysis_id = str(created["analysis_id"])

        json_resp = fresh_client.get(f"/api/v1/analyses/{analysis_id}/report?format=json")
        assert json_resp.status_code == 200
        assert json_resp.headers["content-type"].startswith("application/json")
        assert f'filename="analysis-{analysis_id}.json"' in json_resp.headers["content-disposition"]
        assert json_resp.json()["analysis_id"] == analysis_id

        csv_resp = fresh_client.get(f"/api/v1/analyses/{analysis_id}/report?format=csv")
        assert csv_resp.status_code == 200
        assert csv_resp.headers["content-type"].startswith("text/csv")
        assert f'filename="analysis-{analysis_id}.csv"' in csv_resp.headers["content-disposition"]
        assert "section,key,value" in csv_resp.text
        assert analysis_id in csv_resp.text
