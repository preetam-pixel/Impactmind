"""Explainability contracts."""

from __future__ import annotations

from impactmind.contracts.common import EvidenceRef, FrozenModel
from impactmind.contracts.risk import FactorContribution, RiskResult


class ImpactExplanation(FrozenModel):
    """Why one component was marked as impacted."""

    component_id: str
    why_affected: str
    causing_edges: tuple[EvidenceRef, ...] = ()
    dependency_depth: int
    uncertainties: tuple[str, ...] = ()


class RiskExplanation(FrozenModel):
    """Why the risk category was assigned."""

    factors: tuple[FactorContribution, ...] = ()
    category_reason: str
    uncertain_or_unavailable: tuple[str, ...] = ()


class AnalysisExplanation(FrozenModel):
    """All explanations attached to one analysis."""

    impacted: tuple[ImpactExplanation, ...] = ()
    risk: RiskExplanation
    limitations: tuple[str, ...] = ()


class RiskAssessment(FrozenModel):
    """Risk result paired with its structured explanation."""

    result: RiskResult
    explanation: RiskExplanation
