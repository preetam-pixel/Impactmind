"""Risk prediction domain entry point used by orchestration.

Phase 5 exposes only the explainable heuristic mode. Trained ML inference and
the documented heuristic fallback belong to Phase 6; this facade never claims
to run a model.
"""

from __future__ import annotations

from impactmind.contracts.explanation import RiskAssessment
from impactmind.contracts.features import FeatureSet
from impactmind.core.config import Settings
from impactmind.domain.risk.heuristic import HeuristicRiskEngine


class RiskService:
    """Assess risk from a FeatureSet using settings-driven heuristic weights."""

    def __init__(self, settings: Settings) -> None:
        self._engine = HeuristicRiskEngine(
            weights=settings.risk_weights,
            thresholds=settings.risk_thresholds,
            config_name="default-v1",
        )

    @property
    def thresholds(self) -> tuple[float, float]:
        return self._engine.thresholds

    def assess(self, features: FeatureSet) -> RiskAssessment:
        """Return the heuristic risk result and its structured explanation."""
        return self._engine.assess(features)
