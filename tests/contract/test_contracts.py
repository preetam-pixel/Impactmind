"""Contract validation and backward-compatibility tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from impactmind.contracts.analysis import AnalysisResult
from impactmind.contracts.common import (
    AnalysisStatus,
    ComparisonKind,
    Confidence,
    PredictionMode,
    RelationKind,
    RiskCategory,
    Severity,
    Warning,
)
from impactmind.contracts.explanation import AnalysisExplanation, RiskExplanation
from impactmind.contracts.features import FEATURE_NAMES, FeatureSet, FeatureValue
from impactmind.contracts.graph import GraphEdge, GraphNode, GraphSnapshot
from impactmind.contracts.risk import FactorContribution, RiskResult


def _risk(
    mode: PredictionMode = PredictionMode.HEURISTIC,
    version: str | None = None,
) -> RiskResult:
    return RiskResult(
        prediction_mode=mode,
        score=0.2,
        category=RiskCategory.LOW,
        threshold_config="default-v1",
        contributions=(
            FactorContribution(
                factor="change_size",
                raw_value=10.0,
                normalised_value=0.1,
                weight=0.3,
                contribution=0.03,
                explanation="small diff",
            ),
        ),
        model_version=version,
        rationale="small change with no discovered dependents",
    )


def _features() -> FeatureSet:
    now = datetime.now(UTC)
    return FeatureSet(
        schema_version="features-1.0",
        values={
            name: FeatureValue(name=name, value=0.0, available=True, source="test")
            for name in FEATURE_NAMES
        },
        extracted_at=now,
    )


def _result() -> AnalysisResult:
    now = datetime.now(UTC)
    return AnalysisResult(
        analysis_id=uuid4(),
        repository_id=uuid4(),
        comparison_kind=ComparisonKind.WORKING_TREE,
        features=_features(),
        risk=_risk(),
        prediction_mode=PredictionMode.HEURISTIC,
        execution_status=AnalysisStatus.SUCCEEDED,
        started_at=now,
        finished_at=now,
        explanation=AnalysisExplanation(
            risk=RiskExplanation(category_reason="score below low threshold"),
        ),
    )


def test_analysis_result_contains_every_integration_field() -> None:
    result = _result()
    payload = result.model_dump(mode="json")
    required = {
        "schema_version",
        "analysis_id",
        "repository_id",
        "changed_files",
        "changed_symbols",
        "dependency_evidence",
        "impacted_components",
        "features",
        "risk",
        "prediction_mode",
        "model_version",
        "test_recommendations",
        "execution_status",
        "warnings",
        "limitations",
        "explanation",
    }
    assert required.issubset(payload.keys())
    assert payload["schema_version"] == "analysis-1.0"


def test_feature_vector_uses_requested_order() -> None:
    features = _features()
    vector = features.vector(["insertions", "deletions"])
    assert vector == [0.0, 0.0]
    with pytest.raises(KeyError):
        features.vector(["not_a_feature"])


def test_risk_result_rejects_invalid_category() -> None:
    with pytest.raises(ValidationError):
        RiskResult(
            prediction_mode=PredictionMode.HEURISTIC,
            score=0.5,
            category="Critical",  # type: ignore[arg-type]
            threshold_config="default-v1",
            rationale="invalid",
        )


def test_ml_risk_requires_model_version() -> None:
    with pytest.raises(ValidationError):
        _risk(mode=PredictionMode.ML)


def test_analysis_result_rejects_mode_mismatch() -> None:
    base = _result().model_dump()
    base["prediction_mode"] = PredictionMode.ML.value
    with pytest.raises(ValidationError):
        AnalysisResult.model_validate(base)


def test_commit_comparison_requires_base_commit() -> None:
    base = _result().model_dump()
    base["comparison_kind"] = ComparisonKind.COMMITS.value
    with pytest.raises(ValidationError):
        AnalysisResult.model_validate(base)


def test_graph_contracts_accept_confidence_and_provenance() -> None:
    node = GraphNode(node_id="f:main", kind="function", label="main", file_path="app.py")
    edge = GraphEdge(
        source="f:main",
        target="f:helper",
        relation=RelationKind.CALLS,
        confidence=Confidence.CONFIRMED,
        provenance="python_ast:Call",
    )
    snapshot = GraphSnapshot(nodes=(node,), edges=(edge,))
    assert snapshot.edges[0].confidence == Confidence.CONFIRMED


def test_warning_severity_is_strict() -> None:
    warning = Warning(code="X", severity=Severity.WARNING, message="careful")
    assert warning.severity.value == "warning"
    with pytest.raises(ValidationError):
        Warning(code="X", severity="critical", message="invalid")  # type: ignore[arg-type]
