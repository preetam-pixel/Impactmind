"""Tests for the explainable heuristic risk engine: boundaries, invariants, determinism."""

from __future__ import annotations

import pytest

from fixtures.feature_fixtures import feature_set
from impactmind.contracts.common import PredictionMode, RiskCategory
from impactmind.core.constants import FEATURE_SCHEMA_VERSION
from impactmind.core.errors import RiskError
from impactmind.domain.risk.heuristic import (
    CHANGE_SIZE_CAP,
    DEPENDENCY_CAP,
    IMPACT_CAP,
    HeuristicRiskEngine,
    classify,
    normalise,
)

WEIGHTS = {"change_size": 0.30, "impact": 0.45, "dependency_degree": 0.25}
THRESHOLDS = (0.34, 0.67)


def _engine(**overrides: object) -> HeuristicRiskEngine:
    kwargs: dict[str, object] = {"weights": WEIGHTS, "thresholds": THRESHOLDS}
    kwargs.update(overrides)
    return HeuristicRiskEngine(**kwargs)  # type: ignore[arg-type]


# --- normalise / classify helpers ------------------------------------------

def test_normalise_maps_range_and_clamps() -> None:
    assert normalise(0, 10) == 0.0
    assert normalise(5, 10) == 0.5
    assert normalise(10, 10) == 1.0
    assert normalise(50, 10) == 1.0
    assert normalise(-3, 10) == 0.0


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (0.0, RiskCategory.LOW),
        (0.339, RiskCategory.LOW),
        (0.34, RiskCategory.MEDIUM),  # exactly low -> higher band
        (0.5, RiskCategory.MEDIUM),
        (0.669, RiskCategory.MEDIUM),
        (0.67, RiskCategory.HIGH),  # exactly high -> higher band
        (0.9, RiskCategory.HIGH),
        (1.0, RiskCategory.HIGH),
    ],
)
def test_classify_boundaries(score: float, expected: RiskCategory) -> None:
    assert classify(score, THRESHOLDS) is expected


# --- engine construction validation ----------------------------------------

def test_engine_rejects_invalid_weights_and_thresholds() -> None:
    with pytest.raises(RiskError, match="empty"):
        HeuristicRiskEngine({}, THRESHOLDS)
    with pytest.raises(RiskError, match="sum to 1"):
        HeuristicRiskEngine({"change_size": 0.5}, THRESHOLDS)
    with pytest.raises(RiskError, match="between 0 and 1"):
        HeuristicRiskEngine({"change_size": 1.5, "impact": -0.5}, THRESHOLDS)
    with pytest.raises(RiskError, match="thresholds"):
        HeuristicRiskEngine(WEIGHTS, (0.7, 0.3))


# --- contribution-sum invariant & explanation consistency ------------------

def test_contributions_sum_to_score() -> None:
    assessment = _engine().assess(
        feature_set(change_lines=120, downstream_dependents=8, dependency_count=5)
    )
    total = sum(item.contribution for item in assessment.result.contributions)
    assert abs(assessment.result.score - total) < 1e-6
    assert 0.0 <= assessment.result.score <= 1.0


def test_explanation_factors_match_result_contributions() -> None:
    assessment = _engine().assess(
        feature_set(change_lines=40, downstream_dependents=3, dependency_count=2)
    )
    assert assessment.explanation.factors == assessment.result.contributions
    assert (
        assessment.explanation.uncertain_or_unavailable
        == assessment.result.uncertain_factors
    )
    assert assessment.result.threshold_config == "default-v1"
    assert assessment.result.feature_schema_version == FEATURE_SCHEMA_VERSION
    assert assessment.result.prediction_mode is PredictionMode.HEURISTIC


def test_contribution_is_normalised_times_weight() -> None:
    features = feature_set(change_lines=100, downstream_dependents=10, dependency_count=15)
    assessment = _engine().assess(features)
    by_factor = {item.factor: item for item in assessment.result.contributions}
    change = by_factor["change_size"]
    assert change.raw_value == 100.0
    assert change.normalised_value == pytest.approx(100 / CHANGE_SIZE_CAP)
    assert change.weight == 0.30
    assert change.contribution == pytest.approx(change.normalised_value * change.weight)
    assert by_factor["impact"].normalised_value == pytest.approx(10 / IMPACT_CAP)
    assert by_factor["dependency_degree"].normalised_value == pytest.approx(15 / DEPENDENCY_CAP)


# --- unavailable factors ----------------------------------------------------

def test_unavailable_factor_is_zero_with_uncertainty_but_invariant_holds() -> None:
    assessment = _engine().assess(feature_set(available_risk_features=False))
    by_factor = {item.factor: item for item in assessment.result.contributions}
    assert by_factor["dependency_degree"].contribution == 0.0
    assert assessment.result.score == 0.0
    assert len(assessment.result.uncertain_factors) == 3
    assert any("dependency_degree" in text for text in assessment.result.uncertain_factors)
    total = sum(item.contribution for item in assessment.result.contributions)
    assert abs(assessment.result.score - total) < 1e-6


def test_missing_feature_uses_reason_from_feature_value() -> None:
    assessment = _engine().assess(feature_set(available_risk_features=False))
    assert len(assessment.result.uncertain_factors) == 3
    assert all("not provided" in text for text in assessment.result.uncertain_factors)
    assert all(
        "unavailable (not provided)" in item.explanation
        for item in assessment.result.contributions
    )


def test_factor_without_configured_weight_is_uncertain() -> None:
    engine = HeuristicRiskEngine({"change_size": 1.0}, THRESHOLDS)
    assessment = engine.assess(feature_set(change_lines=50))
    assert any("no configured weight" in text for text in assessment.result.uncertain_factors)
    assert len(assessment.result.contributions) == 1


# --- score boundaries end-to-end -------------------------------------------

def _single_factor_engine() -> HeuristicRiskEngine:
    # All weight on change_size -> score is exactly normalise(change_lines, cap).
    return HeuristicRiskEngine(
        {"change_size": 1.0, "impact": 0.0, "dependency_degree": 0.0},
        THRESHOLDS,
    )


def test_engine_score_zero_is_low() -> None:
    result = _single_factor_engine().assess(feature_set(change_lines=0)).result
    assert result.score == 0.0
    assert result.category is RiskCategory.LOW


def test_engine_score_at_low_threshold_is_medium() -> None:
    result = _single_factor_engine().assess(
        feature_set(change_lines=THRESHOLDS[0] * CHANGE_SIZE_CAP)
    ).result
    assert result.score == pytest.approx(THRESHOLDS[0], abs=1e-9)
    assert result.category is RiskCategory.MEDIUM


def test_engine_score_at_high_threshold_is_high() -> None:
    result = _single_factor_engine().assess(
        feature_set(change_lines=THRESHOLDS[1] * CHANGE_SIZE_CAP)
    ).result
    assert result.score == pytest.approx(THRESHOLDS[1], abs=1e-9)
    assert result.category is RiskCategory.HIGH


def test_engine_score_one_is_high_and_caps_saturate() -> None:
    result = _engine().assess(
        feature_set(
            change_lines=CHANGE_SIZE_CAP * 2,
            downstream_dependents=IMPACT_CAP * 2,
            dependency_count=DEPENDENCY_CAP * 2,
        )
    ).result
    assert result.score == pytest.approx(1.0, abs=1e-9)
    assert result.category is RiskCategory.HIGH
    assert all(item.normalised_value <= 1.0 for item in result.contributions)


# --- repeatability ----------------------------------------------------------

def test_assessment_is_repeatable_for_same_features() -> None:
    features = feature_set(change_lines=75, downstream_dependents=6, dependency_count=4)
    engine = _engine()
    first = engine.assess(features)
    second = engine.assess(features)
    assert first.result == second.result
    assert first.explanation == second.explanation
