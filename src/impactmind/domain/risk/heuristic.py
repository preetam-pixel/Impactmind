"""Transparent weighted-factor risk assessment (heuristic prediction mode)."""

from __future__ import annotations

from collections.abc import Mapping

from impactmind.contracts.common import PredictionMode, RiskCategory
from impactmind.contracts.explanation import RiskAssessment, RiskExplanation
from impactmind.contracts.features import FeatureSet
from impactmind.contracts.risk import FactorContribution, RiskResult
from impactmind.core.errors import RiskError

CHANGE_SIZE_CAP = 200.0
IMPACT_CAP = 20.0
DEPENDENCY_CAP = 15.0

FACTOR_FEATURES: dict[str, str] = {
    "change_size": "change_lines",
    "impact": "downstream_dependents",
    "dependency_degree": "dependency_count",
}
FACTOR_CAPS: dict[str, float] = {
    "change_size": CHANGE_SIZE_CAP,
    "impact": IMPACT_CAP,
    "dependency_degree": DEPENDENCY_CAP,
}
FACTOR_DESCRIPTIONS: dict[str, str] = {
    "change_size": "size of the change in lines",
    "impact": "number of downstream dependents",
    "dependency_degree": "number of dependencies of changed components",
}


def normalise(value: float, cap: float) -> float:
    """Map a non-negative raw value onto 0..1 with a documented saturation cap."""
    return max(0.0, min(float(value) / cap, 1.0))


def classify(score: float, thresholds: tuple[float, float]) -> RiskCategory:
    """Classify a score; a value exactly on a threshold takes the higher band."""
    low, high = thresholds
    if score < low:
        return RiskCategory.LOW
    if score < high:
        return RiskCategory.MEDIUM
    return RiskCategory.HIGH


class HeuristicRiskEngine:
    """Weighted sum of normalised factors with explicit uncertainty reporting."""

    def __init__(
        self,
        weights: Mapping[str, float],
        thresholds: tuple[float, float],
        *,
        config_name: str = "default-v1",
    ) -> None:
        if not weights:
            raise RiskError("Risk weights must not be empty")
        if any(not 0.0 <= float(weight) <= 1.0 for weight in weights.values()):
            raise RiskError("Risk weights must be between 0 and 1")
        if abs(sum(float(weight) for weight in weights.values()) - 1.0) > 1e-6:
            raise RiskError("Risk weights must sum to 1.0")
        low, high = thresholds
        if not (0.0 <= low < high <= 1.0):
            raise RiskError("Risk thresholds must satisfy 0 <= low < high <= 1")
        self._weights = {name: float(weight) for name, weight in weights.items()}
        self._thresholds = (float(low), float(high))
        self._config_name = config_name

    @property
    def thresholds(self) -> tuple[float, float]:
        return self._thresholds

    def assess(self, features: FeatureSet) -> RiskAssessment:
        """Produce a RiskResult and its structured explanation from a FeatureSet."""
        contributions: list[FactorContribution] = []
        uncertain: list[str] = []

        for factor, feature_name in FACTOR_FEATURES.items():
            weight = self._weights.get(factor)
            if weight is None:
                uncertain.append(f"{factor}: no configured weight")
                continue
            feature = features.values.get(feature_name)
            if feature is None or not feature.available or feature.value is None:
                reason = (
                    feature.reason_if_missing
                    if feature is not None and feature.reason_if_missing
                    else f"feature '{feature_name}' is unavailable"
                )
                contributions.append(
                    FactorContribution(
                        factor=factor,
                        raw_value=0.0,
                        normalised_value=0.0,
                        weight=weight,
                        contribution=0.0,
                        explanation=f"unavailable ({reason}); treated as zero with uncertainty",
                    )
                )
                uncertain.append(f"{factor}: {reason}")
                continue

            raw = float(feature.value)
            normalised = normalise(raw, FACTOR_CAPS[factor])
            contributions.append(
                FactorContribution(
                    factor=factor,
                    raw_value=raw,
                    normalised_value=normalised,
                    weight=weight,
                    contribution=normalised * weight,
                    explanation=(
                        f"{FACTOR_DESCRIPTIONS[factor]} {raw:g} "
                        f"normalised to {normalised:.3f} (cap {FACTOR_CAPS[factor]:g})"
                    ),
                )
            )

        score = sum(item.contribution for item in contributions)
        score = min(1.0, score)  # guard against float drift at the upper bound
        category = classify(score, self._thresholds)
        low, high = self._thresholds
        band_reason = (
            f"score {score:.3f} is below the low threshold {low:.2f}"
            if category is RiskCategory.LOW
            else (
                f"score {score:.3f} is between thresholds {low:.2f} and {high:.2f}"
                if category is RiskCategory.MEDIUM
                else f"score {score:.3f} is at or above the high threshold {high:.2f}"
            )
        )
        uncertainty_suffix = (
            f"; uncertain factors: {', '.join(uncertain)}" if uncertain else ""
        )

        result = RiskResult(
            prediction_mode=PredictionMode.HEURISTIC,
            score=score,
            category=category,
            threshold_config=self._config_name,
            contributions=tuple(contributions),
            uncertain_factors=tuple(uncertain),
            feature_schema_version=features.schema_version,
            rationale=f"weighted heuristic factor sum{uncertainty_suffix}",
        )
        explanation = RiskExplanation(
            factors=tuple(contributions),
            category_reason=band_reason + uncertainty_suffix,
            uncertain_or_unavailable=tuple(uncertain),
        )
        return RiskAssessment(result=result, explanation=explanation)
