"""Risk-result contracts (heuristic and ML modes share this shape)."""

from __future__ import annotations

from pydantic import Field, model_validator

from impactmind.contracts.common import FrozenModel, PredictionMode, RiskCategory


class FactorContribution(FrozenModel):
    """How one factor contributed to the final score."""

    factor: str
    raw_value: float
    normalised_value: float = Field(ge=0.0, le=1.0)
    weight: float = Field(ge=0.0, le=1.0)
    contribution: float = Field(ge=-1.0, le=1.0)
    explanation: str


class RiskResult(FrozenModel):
    """Risk assessment with mode, version and explainability data."""

    prediction_mode: PredictionMode
    score: float = Field(ge=0.0, le=1.0)
    category: RiskCategory
    threshold_config: str
    contributions: tuple[FactorContribution, ...] = ()
    uncertain_factors: tuple[str, ...] = ()
    model_version: str | None = None
    feature_schema_version: str | None = None
    rationale: str

    @model_validator(mode="after")
    def _validate_mode_metadata(self) -> RiskResult:
        if self.prediction_mode == PredictionMode.ML and not self.model_version:
            raise ValueError("model_version is required when prediction_mode is 'ml'")
        return self
