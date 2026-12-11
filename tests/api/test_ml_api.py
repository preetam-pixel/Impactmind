"""Unit and API tests for Git-history ML training, status and inference."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from fixtures.git_helpers import commit_file, init_repo
from impactmind.core.config import Settings
from impactmind.core.errors import InsufficientTrainingDataError
from impactmind.ml.pipeline import ML_FEATURE_NAMES, train_and_save_model


def _build_history_repo(root: Path, count: int = 24) -> tuple[str, str]:
    init_repo(root)
    base_sha = commit_file(
        root,
        "core.py",
        "def calc(x):\n    return x + 1\n",
        "initial core module",
    )
    commit_file(
        root,
        "consumer.py",
        "from core import calc\n\ndef run(x):\n    return calc(x)\n",
        "initial consumer",
    )
    target_sha = base_sha
    for idx in range(1, count):
        if idx % 3 == 0:
            code = (
                f"def calc(x):\n    if x < {idx + 10}:\n"
                f"        return 0\n    return x + {idx + 10}\n"
            )
            target_sha = commit_file(
                root,
                "core.py",
                code,
                f"fix bug in calc step {idx}",
            )
        else:
            target_sha = commit_file(
                root,
                "core.py",
                f"def calc(x):\n    return x + {idx + 10}\n",
                f"feature update step {idx}",
            )
    return base_sha, target_sha


def test_train_and_save_model_requires_sufficient_balanced_rows(tmp_path: Path) -> None:
    with pytest.raises(InsufficientTrainingDataError):
        train_and_save_model(
            rows=[[1.0] * len(ML_FEATURE_NAMES)] * 5,
            labels=[0, 1, 0, 1, 0],
            model_dir=tmp_path / "models",
            repository_id=uuid4(),
            repository_name="tiny",
            commit_count_scanned=6,
            label_strategy="test",
        )


def test_ml_status_train_and_inference_end_to_end(
    client: TestClient,
    settings: Settings,
) -> None:
    initial = client.get("/api/v1/ml/status")
    assert initial.status_code == 200
    assert initial.json() == {"available": False, "model": None}

    repo_dir = settings.allowed_repo_root_paths[0] / "ml-history"
    base_sha, target_sha = _build_history_repo(repo_dir, count=24)

    reg = client.post(
        "/api/v1/repositories",
        json={"display_name": "ML History", "path": str(repo_dir)},
    )
    assert reg.status_code == 201
    repo_id = reg.json()["repository_id"]

    trained = client.post(
        "/api/v1/ml/train",
        json={"repository_id": repo_id, "max_commits": 50, "lookahead_commits": 4},
    )
    assert trained.status_code == 200, trained.text
    meta = trained.json()
    assert meta["algorithm"] in {"logistic", "random_forest"}
    assert meta["metrics"]["train_samples"] >= 10
    assert meta["metrics"]["test_samples"] >= 4
    assert meta["repository_name"] == "ML History"

    status_after = client.get("/api/v1/ml/status")
    assert status_after.status_code == 200
    assert status_after.json()["available"] is True
    assert status_after.json()["model"]["model_version"] == meta["model_version"]

    analysis = client.post(
        "/api/v1/analyses",
        json={
            "repository_id": repo_id,
            "base_ref": base_sha,
            "target_ref": target_sha,
            "allow_ml": True,
        },
    )
    assert analysis.status_code == 202
    analysis_id = analysis.json()["analysis_id"]

    result = client.get(f"/api/v1/analyses/{analysis_id}/result")
    assert result.status_code == 200
    payload = result.json()
    assert payload["prediction_mode"] == "ml"
    assert payload["model_version"] == meta["model_version"]
    assert payload["risk"]["prediction_mode"] == "ml"
    assert payload["heuristic_risk"]["prediction_mode"] == "heuristic"
    assert payload["ml_risk"]["prediction_mode"] == "ml"
    assert payload["ml_risk"]["score"] == payload["risk"]["score"]
    assert "change_frequency" in meta["feature_names"]
    assert "code_ownership" in meta["feature_names"]
    assert payload["features"]["values"]["function_complexity"]["available"] is True


def test_ml_multi_repo_training_combines_datasets(
    client: TestClient,
    settings: Settings,
) -> None:
    repo_a = settings.allowed_repo_root_paths[0] / "ml-multi-a"
    repo_b = settings.allowed_repo_root_paths[0] / "ml-multi-b"
    _build_history_repo(repo_a, count=14)
    _build_history_repo(repo_b, count=14)

    id_a = client.post(
        "/api/v1/repositories", json={"display_name": "Repo A", "path": str(repo_a)}
    ).json()["repository_id"]
    id_b = client.post(
        "/api/v1/repositories", json={"display_name": "Repo B", "path": str(repo_b)}
    ).json()["repository_id"]

    trained = client.post(
        "/api/v1/ml/train",
        json={"repository_ids": [id_a, id_b], "max_commits": 40, "lookahead_commits": 4},
    )
    assert trained.status_code == 200, trained.text
    meta = trained.json()
    assert meta["repository_ids"] == [id_a, id_b]
    assert meta["repository_names"] == ["Repo A", "Repo B"]
    assert meta["metrics"]["train_samples"] + meta["metrics"]["test_samples"] >= 20


def test_ml_link_based_training_clones_temporarily_without_adding_project_repos(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import subprocess
    from impactmind.domain.repository import service as repo_service_module

    source_repo = tmp_path / "upstream-lib"
    _build_history_repo(source_repo, count=24)

    def fake_clone_public_repository(
        clone_url: str,
        destination: Path,
        limits: object,
        *,
        depth: int | None = 50,
        timeout_seconds: int = 120,
    ) -> None:
        del limits, depth, timeout_seconds
        subprocess.run(
            ["git", "clone", str(source_repo), str(destination)],
            check=True,
            capture_output=True,
        )

    monkeypatch.setattr(
        repo_service_module, "clone_public_repository", fake_clone_public_repository
    )

    bad = client.post(
        "/api/v1/ml/train",
        json={"repository_urls": ["file:///etc/passwd"]},
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "INVALID_REFERENCE"

    trained = client.post(
        "/api/v1/ml/train",
        json={
            "repository_urls": ["https://github.com/example/sample-lib.git"],
            "max_commits": 50,
            "lookahead_commits": 4,
        },
    )
    assert trained.status_code == 200, trained.text
    meta = trained.json()
    assert meta["repository_ids"] == []
    assert meta["repository_names"] == ["example/sample-lib"]
    assert meta["repository_urls"] == ["https://github.com/example/sample-lib.git"]
    assert meta["metrics"]["train_samples"] + meta["metrics"]["test_samples"] >= 16

    # Verify nothing was registered into project repositories and transient clones are deleted
    assert client.get("/api/v1/repositories").json() == []
    assert not (settings.allowed_repo_root_paths[0] / "_ml_tmp").exists()
