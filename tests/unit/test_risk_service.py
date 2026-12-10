"""RiskService settings wiring and unified AnalysisResult integration tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fixtures.feature_fixtures import feature_set, full_context
from impactmind.contracts.analysis import AnalysisResult
from impactmind.contracts.common import AnalysisStatus, ComparisonKind, PredictionMode
from impactmind.contracts.explanation import AnalysisExplanation
from impactmind.core.config import Settings
from impactmind.domain.features.service import FeatureService
from impactmind.domain.risk.service import RiskService


def _settings(**overrides: object) -> Settings:
    return Settings(**overrides)  # type: ignore[arg-type]


def test_service_uses_settings_weights_and_thresholds() -> None:
    settings = _settings(risk_thresholds=(0.2, 0.8))
    service = RiskService(settings)
    assert service.thresholds == (0.2, 0.8)
    assessment = service.assess(FeatureService().extract(full_context()))
    assert assessment.result.threshold_config == "default-v1"
    assert assessment.result.prediction_mode is PredictionMode.HEURISTIC


def test_service_result_slots_into_unified_analysis_result() -> None:
    settings = _settings()
    features = FeatureService().extract(full_context())
    assessment = RiskService(settings).assess(features)
    now = datetime.now(UTC)

    result = AnalysisResult(
        analysis_id=uuid4(),
        repository_id=uuid4(),
        comparison_kind=ComparisonKind.WORKING_TREE,
        features=features,
        risk=assessment.result,
        prediction_mode=assessment.result.prediction_mode,
        execution_status=AnalysisStatus.SUCCEEDED,
        started_at=now,
        finished_at=now,
        explanation=AnalysisExplanation(
            risk=assessment.explanation,
            limitations=["phase-5 heuristic assessment"],
        ),
    )
    payload = result.model_dump(mode="json")
    assert payload["prediction_mode"] == "heuristic"
    assert payload["risk"]["prediction_mode"] == "heuristic"
    assert payload["risk"]["model_version"] is None
    assert len(payload["risk"]["contributions"]) == 3
    assert payload["schema_version"] == "analysis-1.0"


def test_multiple_factors_produce_higher_score_than_single_factor() -> None:
    service = RiskService(_settings())
    low = service.assess(
        feature_set(change_lines=1, downstream_dependents=1, dependency_count=1)
    ).result.score
    high = service.assess(
        feature_set(change_lines=200, downstream_dependents=20, dependency_count=15)
    ).result.score
    assert high > low
    assert abs(high - 1.0) < 1e-9
