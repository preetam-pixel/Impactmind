"""Unit and API tests for Git-history ML training, status and inference."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from fixtures.git_helpers import commit_file, init_repo
from impactmind.core.config import Settings
from impactmind.core.errors import InsufficientTrainingDataError
from impactmind.ml.pipeline import ML_FEATURE_NAMES, MLPredictor, train_and_save_model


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


def test_stale_12_feature_model_triggers_ml_fallback(
    client: TestClient,
    settings: Settings,
) -> None:
    import json

    import joblib
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    model_dir = settings.model_dir
    model_dir.mkdir(parents=True, exist_ok=True)
    stale_features = list(ML_FEATURE_NAMES[:12])
    rng = np.random.default_rng(7)
    x_stale = rng.normal(size=(20, 12))
    y_stale = np.array([0, 1] * 10)
    est = Pipeline([("scale", StandardScaler()), ("clf", LogisticRegression(random_state=7))])
    est.fit(x_stale, y_stale)
    joblib.dump(est, model_dir / "current.joblib")

    stale_meta = {
        "model_version": "legacy12feat",
        "algorithm": "logistic",
        "trained_at": "2026-01-01T00:00:00Z",
        "repository_id": str(uuid4()),
        "repository_name": "legacy-repo",
        "repository_ids": [],
        "repository_names": ["legacy-repo"],
        "repository_urls": [],
        "feature_names": stale_features,
        "metrics": {
            "accuracy": 0.8,
            "precision": 0.7,
            "recall": 0.7,
            "f1": 0.7,
            "roc_auc": 0.8,
            "positive_rate": 0.5,
            "train_samples": 15,
            "test_samples": 5,
        },
        "label_strategy": "szz_lookahead_5_fix_commits",
        "commit_count_scanned": 20,
    }
    (model_dir / "current.meta.json").write_text(json.dumps(stale_meta), encoding="utf-8")

    repo_dir = settings.allowed_repo_root_paths[0] / "stale-fallback-repo"
    init_repo(repo_dir)
    base_sha = commit_file(repo_dir, "app.py", "def run(x):\n    return x\n", "init")
    target_sha = commit_file(repo_dir, "app.py", "def run(x):\n    return x + 1\n", "update")
    repo_id = client.post(
        "/api/v1/repositories",
        json={"display_name": "Fallback Repo", "path": str(repo_dir)},
    ).json()["repository_id"]

    created = client.post(
        "/api/v1/analyses",
        json={
            "repository_id": repo_id,
            "base_ref": base_sha,
            "target_ref": target_sha,
            "allow_ml": True,
        },
    )
    assert created.status_code == 202
    analysis_id = created.json()["analysis_id"]
    result = client.get(f"/api/v1/analyses/{analysis_id}/result")
    assert result.status_code == 200
    payload = result.json()
    assert payload["prediction_mode"] == "heuristic"
    assert payload["ml_risk"] is None
    assert any(w["code"] == "ML_FALLBACK" for w in payload["warnings"])


def test_ml_signed_contributions_preserve_negative_drivers(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from impactmind.contracts.features import FEATURE_NAMES, FeatureSet, FeatureValue

    rows: list[list[float]] = []
    labels: list[int] = []
    for idx in range(24):
        is_pos = idx % 2 == 1
        val = 100.0 + idx if is_pos else 1.0
        rows.append([val] + [1.0] * (len(ML_FEATURE_NAMES) - 1))
        labels.append(1 if is_pos else 0)

    train_and_save_model(
        rows=rows,
        labels=labels,
        model_dir=tmp_path,
        repository_id=uuid4(),
        repository_name="signed-test",
        commit_count_scanned=24,
        label_strategy="test",
        algorithm="logistic",
    )
    predictor = MLPredictor(tmp_path)
    low_risk_features = FeatureSet(
        schema_version="features-1.0",
        values={
            name: FeatureValue(
                name=name,
                value=0.0 if name == "changed_files" else 1.0,
                available=True,
                source="test",
            )
            for name in FEATURE_NAMES
        },
        extracted_at=datetime.now(UTC),
    )
    prediction = predictor.predict(low_risk_features, (0.34, 0.67))
    assert prediction is not None
    assessment, _ = prediction
    lowers = [c for c in assessment.result.contributions if "lowers risk" in c.explanation]
    assert lowers
    assert all(c.contribution <= 0.0 for c in lowers)
    if assessment.result.score > 0.0:
        assert any(c.contribution < 0.0 for c in lowers)


def test_ml_training_uses_historical_snapshots_without_head_leakage(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from impactmind.domain.orchestration import ml as ml_orch_module

    captured_fn_counts: list[float] = []
    orig_extract = ml_orch_module.FeatureService.extract

    def spy_extract(self: object, context: object) -> object:
        features = orig_extract(self, context)  # type: ignore[arg-type]
        val = features.values["changed_functions"].value
        if val is not None:
            captured_fn_counts.append(val)
        return features

    monkeypatch.setattr(ml_orch_module.FeatureService, "extract", spy_extract)

    repo_dir = settings.allowed_repo_root_paths[0] / "ml-no-leak"
    init_repo(repo_dir)
    commit_file(repo_dir, "legacy.py", "def old_fn(x):\n    return x + 1\n", "init")
    for idx in range(1, 24):
        if idx % 5 == 0:
            commit_file(
                repo_dir,
                "legacy.py",
                f"def old_fn(x):\n    if x > {idx}:\n        return x\n    return x + {idx}\n",
                f"fix bug step {idx}",
            )
        elif idx % 2 == 0:
            commit_file(
                repo_dir,
                "legacy.py",
                f"def old_fn(x):\n    return x + {idx}\n",
                f"feat step {idx}",
            )
        else:
            commit_file(
                repo_dir,
                "other.py",
                f"def other_fn():\n    return {idx}\n",
                f"chore update other {idx}",
            )
    # Remove old_fn at HEAD; historical commits must still mine old_fn from their snapshots.
    commit_file(repo_dir, "legacy.py", "# cleaned out at HEAD\n", "refactor remove legacy function")

    repo_id = client.post(
        "/api/v1/repositories",
        json={"display_name": "No Leak", "path": str(repo_dir)},
    ).json()["repository_id"]
    trained = client.post(
        "/api/v1/ml/train",
        json={"repository_id": repo_id, "max_commits": 50, "lookahead_commits": 2},
    )
    assert trained.status_code == 200, trained.text
    # Historical commits touching legacy.py must still see changed_functions > 0.
    assert any(count >= 1.0 for count in captured_fn_counts)
