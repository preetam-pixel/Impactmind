"""Dependency graph contracts."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from impactmind.contracts.common import (
    Confidence,
    EvidenceRef,
    FrozenModel,
    RelationKind,
    SymbolKind,
)
from impactmind.contracts.symbols import UnresolvedSymbol


class GraphNode(FrozenModel):
    """A typed graph node."""

    node_id: str
    kind: SymbolKind
    label: str
    file_path: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(FrozenModel):
    """A typed, evidence-carrying graph edge."""

    source: str
    target: str
    relation: RelationKind
    confidence: Confidence
    provenance: str
    weight: float = 1.0


class GraphSnapshot(FrozenModel):
    """Serializable graph representation for API and reports."""

    nodes: tuple[GraphNode, ...] = ()
    edges: tuple[GraphEdge, ...] = ()
    cycles: tuple[tuple[str, ...], ...] = ()


class ImpactItem(FrozenModel):
    """One impacted component with the dependency path that caused the impact."""

    component_id: str
    component_label: str
    file_path: str
    kind: SymbolKind
    depth: int
    relation_path: tuple[EvidenceRef, ...]
    confidence: Confidence
    reason: str


class GraphMetrics(FrozenModel):
    """Per-node metrics consumed by feature engineering (Phase 5)."""

    node_id: str
    dependency_count: int
    dependency_depth: int
    downstream_dependents: int
    cycle_member: bool


class GraphAnalysis(FrozenModel):
    """Complete typed output of the graph stage, slotting into ``AnalysisResult``."""

    graph_snapshot: GraphSnapshot
    dependency_evidence: tuple[EvidenceRef, ...]
    impacted_components: tuple[ImpactItem, ...]
    unresolved: tuple[UnresolvedSymbol, ...]
