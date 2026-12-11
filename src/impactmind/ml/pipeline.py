"""Lightweight scikit-learn training, evaluation and inference over FeatureSet vectors."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import joblib  # type: ignore[import-untyped]
import numpy as np
from sklearn.ensemble import RandomForestClassifier  # type: ignore[import-untyped]
from sklearn.linear_model import LogisticRegression  # type: ignore[import-untyped]
from sklearn.metrics import (  # type: ignore[import-untyped]
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score  # type: ignore[import-untyped]
from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]
from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped]

from impactmind.contracts.common import PredictionMode, RiskCategory
from impactmind.contracts.explanation import RiskAssessment, RiskExplanation
from impactmind.contracts.features import FeatureSet
from impactmind.contracts.ml import MLModelMetadata, MLModelMetrics, MLModelStatusResponse
from impactmind.contracts.risk import FactorContribution, RiskResult
from impactmind.core.errors import InsufficientTrainingDataError, ModelArtifactError

ML_FEATURE_NAMES: tuple[str, ...] = (
    "changed_files",
    "insertions",
    "deletions",
    "change_lines",
    "changed_functions",
    "changed_classes",
    "modified_files",
    "dependency_count",
    "dependency_depth",
    "downstream_dependents",
    "function_complexity",
    "class_complexity",
    "change_frequency",
    "code_ownership",
)

_ARTIFACT_NAME = "current.joblib"
_META_NAME = "current.meta.json"
_MIN_ROWS = 16
_ARTIFACT_LOCK = threading.Lock()


def _classify(score: float, thresholds: tuple[float, float]) -> RiskCategory:
    low, high = thresholds
    if score < low:
        return RiskCategory.LOW
    if score < high:
        return RiskCategory.MEDIUM
    return RiskCategory.HIGH


def _build_estimator(name: Literal["logistic", "random_forest"], seed: int = 42) -> Any:
    if name == "logistic":
        return Pipeline(
            [
                ("scale", StandardScaler()),
                (
                    "clf",
                    LogisticRegression(
                        max_iter=1000,
                        class_weight="balanced",
                        random_state=seed,
                    ),
                ),
            ]
        )
    return RandomForestClassifier(
        n_estimators=80,
        max_depth=8,
        class_weight="balanced",
        random_state=seed,
        n_jobs=1,
    )


def _positive_probabilities(estimator: Any, matrix: np.ndarray) -> np.ndarray:
    probs = np.asarray(estimator.predict_proba(matrix), dtype=float)
    classes = list(getattr(estimator, "classes_", [0, 1]))
    if 1 in classes:
        return probs[:, classes.index(1)]
    return np.zeros(len(matrix), dtype=float)


def _select_algorithm(
    x_train: np.ndarray,
    y_train: np.ndarray,
    requested: Literal["auto", "logistic", "random_forest"],
    seed: int,
) -> Literal["logistic", "random_forest"]:
    if requested != "auto":
        return requested

    counts = Counter(int(label) for label in y_train)
    min_count = min(counts.values())
    if min_count < 2:
        return "logistic"

    folds = min(3, min_count)
    cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
    best_name: Literal["logistic", "random_forest"] = "logistic"
    best_score = -1.0
    for candidate in ("logistic", "random_forest"):
        est = _build_estimator(candidate, seed=seed)
        scores = cross_val_score(est, x_train, y_train, cv=cv, scoring="f1")
        mean_score = float(np.mean(scores))
        if mean_score > best_score:
            best_score = mean_score
            best_name = candidate
    return best_name


def train_and_save_model(
    *,
    rows: Sequence[Sequence[float]],
    labels: Sequence[int],
    model_dir: Path,
    repository_id: UUID,
    repository_name: str,
    commit_count_scanned: int,
    label_strategy: str,
    repository_ids: Sequence[UUID] | None = None,
    repository_names: Sequence[str] | None = None,
    repository_urls: Sequence[str] | None = None,
    algorithm: Literal["auto", "logistic", "random_forest"] = "auto",
    seed: int = 42,
) -> MLModelMetadata:
    """Train a binary risk classifier chronologically and persist it to ``model_dir``."""
    if len(rows) != len(labels):
        raise InsufficientTrainingDataError("Feature rows and labels length mismatch")
    if len(rows) < _MIN_ROWS:
        raise InsufficientTrainingDataError(
            f"Need at least {_MIN_ROWS} labeled commit transitions to train (found {len(rows)})."
        )

    counts = Counter(int(item) for item in labels)
    if counts.get(0, 0) < 3 or counts.get(1, 0) < 3:
        raise InsufficientTrainingDataError(
            "Need at least 3 positive and 3 negative commits to train a reliable classifier "
            f"(found {counts.get(1, 0)} positive, {counts.get(0, 0)} negative)."
        )

    x_all = np.asarray(rows, dtype=float)
    y_all = np.asarray(labels, dtype=int)

    split_idx = max(10, min(len(rows) - 4, int(len(rows) * 0.75)))
    x_train, y_train = x_all[:split_idx], y_all[:split_idx]
    x_test, y_test = x_all[split_idx:], y_all[split_idx:]

    # If the chronological prefix has only one class, fall back to a stratified split index shift.
    if len(set(y_train.tolist())) < 2:
        raise InsufficientTrainingDataError(
            "Chronological training split contains only one label class; "
            "increase max_commits or train on a repository with more commit history."
        )

    chosen = _select_algorithm(x_train, y_train, algorithm, seed=seed)
    eval_estimator = _build_estimator(chosen, seed=seed)
    eval_estimator.fit(x_train, y_train)

    y_pred = eval_estimator.predict(x_test)
    y_prob = _positive_probabilities(eval_estimator, x_test)
    roc_auc: float | None = None
    if len(set(y_test.tolist())) >= 2:
        roc_auc = round(float(roc_auc_score(y_test, y_prob)), 4)

    metrics = MLModelMetrics(
        accuracy=round(float(accuracy_score(y_test, y_pred)), 4),
        precision=round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
        recall=round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
        f1=round(float(f1_score(y_test, y_pred, zero_division=0)), 4),
        roc_auc=roc_auc,
        positive_rate=round(float(np.mean(y_all)), 4),
        train_samples=len(x_train),
        test_samples=len(x_test),
    )

    final_estimator = _build_estimator(chosen, seed=seed)
    final_estimator.fit(x_all, y_all)

    trained_at = datetime.now(UTC)
    digest_seed = f"{repository_id}:{chosen}:{len(rows)}:{trained_at.isoformat()}".encode()
    model_version = hashlib.sha256(digest_seed).hexdigest()[:12]

    metadata = MLModelMetadata(
        model_version=model_version,
        algorithm=chosen,
        trained_at=trained_at,
        repository_id=repository_id,
        repository_name=repository_name,
        repository_ids=tuple(repository_ids) if repository_ids else (),
        repository_names=tuple(repository_names) if repository_names else (repository_name,),
        repository_urls=tuple(repository_urls) if repository_urls else (),
        feature_names=ML_FEATURE_NAMES,
        metrics=metrics,
        label_strategy=label_strategy,
        commit_count_scanned=commit_count_scanned,
    )

    model_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = model_dir / _ARTIFACT_NAME
    meta_path = model_dir / _META_NAME
    meta_payload = metadata.model_dump_json(indent=2)

    tmp_artifact: Path | None = None
    tmp_meta: Path | None = None
    with _ARTIFACT_LOCK:
        try:
            with tempfile.NamedTemporaryFile(
                dir=model_dir, prefix=".tmp-model-", suffix=".joblib", delete=False
            ) as handle:
                tmp_artifact = Path(handle.name)
            joblib.dump(final_estimator, tmp_artifact)

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=model_dir,
                prefix=".tmp-meta-",
                suffix=".json",
                delete=False,
            ) as meta_handle:
                tmp_meta = Path(meta_handle.name)
                meta_handle.write(meta_payload)
                meta_handle.flush()
                os.fsync(meta_handle.fileno())

            os.replace(tmp_artifact, artifact_path)
            tmp_artifact = None
            os.replace(tmp_meta, meta_path)
            tmp_meta = None
        finally:
            for leftover in (tmp_artifact, tmp_meta):
                if leftover is not None:
                    leftover.unlink(missing_ok=True)
    return metadata


class MLPredictor:
    """Load a persisted scikit-learn artifact and score FeatureSet inputs."""

    def __init__(self, model_dir: Path) -> None:
        self._model_dir = model_dir

    @property
    def _artifact_path(self) -> Path:
        return self._model_dir / _ARTIFACT_NAME

    @property
    def _meta_path(self) -> Path:
        return self._model_dir / _META_NAME

    def status(self) -> MLModelStatusResponse:
        """Return whether a trained model exists and its stored metadata."""
        with _ARTIFACT_LOCK:
            if not self._artifact_path.is_file() or not self._meta_path.is_file():
                return MLModelStatusResponse(available=False, model=None)
            try:
                meta = MLModelMetadata.model_validate_json(
                    self._meta_path.read_text(encoding="utf-8")
                )
                return MLModelStatusResponse(available=True, model=meta)
            except Exception as exc:
                raise ModelArtifactError(f"Stored ML metadata is invalid: {exc}") from exc

    def predict(
        self,
        features: FeatureSet,
        thresholds: tuple[float, float],
    ) -> tuple[RiskAssessment, str] | None:
        """Score a FeatureSet when a trained model exists, or return None."""
        with _ARTIFACT_LOCK:
            if not self._artifact_path.is_file() or not self._meta_path.is_file():
                return None
            try:
                meta = MLModelMetadata.model_validate_json(
                    self._meta_path.read_text(encoding="utf-8")
                )
            except Exception as exc:
                raise ModelArtifactError(f"Stored ML metadata is invalid: {exc}") from exc

            if tuple(meta.feature_names) != ML_FEATURE_NAMES:
                raise ModelArtifactError(
                    "Stored ML model feature schema does not match the current feature set "
                    f"(expected {len(ML_FEATURE_NAMES)} features, got {len(meta.feature_names)})"
                )

            try:
                estimator = joblib.load(self._artifact_path)
            except Exception as exc:
                raise ModelArtifactError(f"Could not load ML artifact: {exc}") from exc

        expected_features = getattr(estimator, "n_features_in_", None)
        if expected_features is not None and int(expected_features) != len(ML_FEATURE_NAMES):
            raise ModelArtifactError(
                "Loaded ML estimator expects a different feature count "
                f"({expected_features} != {len(ML_FEATURE_NAMES)})"
            )

        try:
            vector = features.vector(meta.feature_names)
            matrix = np.asarray([vector], dtype=float)
            prob = float(_positive_probabilities(estimator, matrix)[0])
        except (KeyError, ValueError, TypeError) as exc:
            raise ModelArtifactError(f"ML inference failed due to feature mismatch: {exc}") from exc

        score = max(0.0, min(1.0, prob))
        category = _classify(score, thresholds)

        contributions = _explain_prediction(estimator, meta.feature_names, vector, score)
        uncertain = [
            f"{name}: missing (defaulted to 0)"
            for name in meta.feature_names
            if (fv := features.values.get(name)) is None or not fv.available
        ]
        low, high = thresholds
        band_reason = (
            f"ML predicted risk probability {score:.3f} (< {low:.2f})"
            if category is RiskCategory.LOW
            else (
                f"ML predicted risk probability {score:.3f} (between {low:.2f} and {high:.2f})"
                if category is RiskCategory.MEDIUM
                else f"ML predicted risk probability {score:.3f} (>= {high:.2f})"
            )
        )
        result = RiskResult(
            prediction_mode=PredictionMode.ML,
            score=score,
            category=category,
            threshold_config=f"ml-{meta.algorithm}-{meta.model_version}",
            contributions=contributions,
            uncertain_factors=tuple(uncertain),
            model_version=meta.model_version,
            feature_schema_version=features.schema_version,
            rationale=f"{meta.algorithm} classifier trained on {meta.repository_name}",
        )
        explanation = RiskExplanation(
            factors=contributions,
            category_reason=band_reason,
            uncertain_or_unavailable=tuple(uncertain),
        )
        return RiskAssessment(result=result, explanation=explanation), meta.model_version


def _explain_prediction(
    estimator: Any,
    feature_names: tuple[str, ...],
    vector: list[float],
    score: float,
) -> tuple[FactorContribution, ...]:
    """Produce per-feature driver attributions for LogisticRegression or RandomForest."""
    weights: list[float]
    raw_impacts: list[float]
    if isinstance(estimator, Pipeline) and "clf" in estimator.named_steps:
        scaler = estimator.named_steps.get("scale")
        clf = estimator.named_steps["clf"]
        coefs = np.asarray(getattr(clf, "coef_", [[0.0] * len(feature_names)])[0], dtype=float)
        scaled = (
            np.asarray(scaler.transform([vector])[0], dtype=float)
            if scaler is not None
            else np.asarray(vector, dtype=float)
        )
        abs_sum = float(np.sum(np.abs(coefs))) or 1.0
        weights = [float(abs(c) / abs_sum) for c in coefs]
        raw_impacts = [float(c * x) for c, x in zip(coefs, scaled, strict=True)]
    else:
        importances = np.asarray(
            getattr(estimator, "feature_importances_", [0.0] * len(feature_names)),
            dtype=float,
        )
        total = float(np.sum(importances)) or 1.0
        weights = [float(val / total) for val in importances]
        raw_impacts = [float(w * score) for w in weights]

    pairs = sorted(
        zip(feature_names, vector, weights, raw_impacts, strict=True),
        key=lambda item: abs(item[3]),
        reverse=True,
    )[:5]
    max_val = max((abs(item[1]) for item in pairs), default=1.0) or 1.0
    contributions: list[FactorContribution] = []
    for name, raw_val, weight, impact in pairs:
        norm = min(1.0, max(0.0, abs(raw_val) / max_val))
        direction = ""
        sign = 1.0
        if isinstance(estimator, Pipeline):
            if impact >= 0:
                direction = " · increases risk"
            else:
                direction = " · lowers risk"
                sign = -1.0
        raw_contribution = round(sign * weight * score, 4)
        signed_contribution = (
            0.0 if raw_contribution == 0.0 else max(-1.0, min(1.0, raw_contribution))
        )
        contributions.append(
            FactorContribution(
                factor=name,
                raw_value=float(raw_val),
                normalised_value=round(norm, 4),
                weight=round(weight, 4),
                contribution=signed_contribution,
                explanation=(
                    f"feature value {raw_val:g} (model importance weight {weight:.2f}{direction})"
                ),
            )
        )
    return tuple(contributions)


def load_json_safe(text: str) -> dict[str, Any]:
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ModelArtifactError("Unexpected metadata format")
    return data
