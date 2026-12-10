"""The unified analysis result — the integration backbone of IMPACTMIND."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from impactmind.contracts.changes import FileChange
from impactmind.contracts.common import (
    AnalysisStatus,
    ComparisonKind,
    EvidenceRef,
    FrozenModel,
    PredictionMode,
    Warning,
)
from impactmind.contracts.explanation import AnalysisExplanation
from impactmind.contracts.features import FeatureSet
from impactmind.contracts.graph import GraphSnapshot, ImpactItem
from impactmind.contracts.repository import CommitRef
from impactmind.contracts.risk import RiskResult
from impactmind.contracts.symbols import SymbolRef
from impactmind.contracts.tests import TestRecommendation
from impactmind.core.constants import ANALYSIS_SCHEMA_VERSION


class AnalysisResult(FrozenModel):
    """Complete, self-describing result of one code-change analysis."""

    schema_version: str = ANALYSIS_SCHEMA_VERSION
    analysis_id: UUID
    repository_id: UUID
    base_commit: CommitRef | None = None
    target_commit: CommitRef | None = None
    comparison_kind: ComparisonKind

    changed_files: tuple[FileChange, ...] = ()
    changed_symbols: tuple[SymbolRef, ...] = ()
    dependency_evidence: tuple[EvidenceRef, ...] = ()
    impacted_components: tuple[ImpactItem, ...] = ()
    features: FeatureSet
    risk: RiskResult
    heuristic_risk: RiskResult | None = None
    ml_risk: RiskResult | None = None
    prediction_mode: PredictionMode
    model_version: str | None = None
    test_recommendations: tuple[TestRecommendation, ...] = ()

    execution_status: AnalysisStatus
    started_at: datetime
    finished_at: datetime | None = None
    stage_timings_ms: dict[str, int] = Field(default_factory=dict)

    warnings: tuple[Warning, ...] = ()
    limitations: tuple[str, ...] = ()
    explanation: AnalysisExplanation
    graph_snapshot: GraphSnapshot | None = None

    @model_validator(mode="after")
    def _validate_consistency(self) -> AnalysisResult:
        if self.prediction_mode != self.risk.prediction_mode:
            raise ValueError("prediction_mode must match risk.prediction_mode")
        if self.model_version != self.risk.model_version:
            raise ValueError("model_version must match risk.model_version")
        if self.comparison_kind == ComparisonKind.COMMITS and self.base_commit is None:
            raise ValueError("base_commit is required for commit comparisons")
        if self.execution_status == AnalysisStatus.SUCCEEDED and self.finished_at is None:
            raise ValueError("finished_at is required for succeeded analyses")
        return self


class AnalysisSummary(FrozenModel):
    """Lightweight list view of an analysis."""

    analysis_id: UUID
    repository_id: UUID
    status: AnalysisStatus
    risk_category: Literal["Low", "Medium", "High"] | None = None
    prediction_mode: PredictionMode | None = None
    changed_file_count: int
    started_at: datetime
