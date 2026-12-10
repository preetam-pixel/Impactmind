"""Impact propagation with explicit, ordered edge-path evidence."""

from __future__ import annotations

from collections.abc import Iterable

from impactmind.contracts.common import Confidence, EvidenceRef
from impactmind.contracts.graph import GraphEdge, GraphMetrics, ImpactItem
from impactmind.core.errors import GraphError
from impactmind.domain.graph.graph import CONFIDENCE_RANK, DiGraph


def edge_evidence(edge: GraphEdge) -> EvidenceRef:
    """Convert a graph edge into the ``AnalysisResult`` evidence contract."""
    return EvidenceRef(
        source=edge.source,
        target=edge.target,
        relation=edge.relation,
        confidence=edge.confidence,
        provenance=edge.provenance,
    )


def all_evidence(graph: DiGraph) -> tuple[EvidenceRef, ...]:
    """Every graph edge as ordered evidence for ``AnalysisResult``."""
    return tuple(edge_evidence(edge) for edge in graph.edges())


def _path_key(path: tuple[GraphEdge, ...]) -> tuple[tuple[str, str, str, str], ...]:
    return tuple(
        (edge.source, edge.target, edge.relation.value, edge.provenance) for edge in path
    )


def compute_impact(
    graph: DiGraph,
    changed_node_ids: Iterable[str],
    *,
    max_depth: int | None = None,
    min_confidence: Confidence = Confidence.UNKNOWN,
) -> tuple[ImpactItem, ...]:
    """Propagate impact from changed nodes to all transitive dependents.

    Each item records the shortest causing edge path, its depth, and the weakest
    confidence on that path (a conservative estimate). Cycles are safe because
    traversal keeps a visited set, and ordering is deterministic across sources.
    """
    sources = sorted(set(changed_node_ids))
    unknown = [node_id for node_id in sources if not graph.has_node(node_id)]
    if unknown:
        raise GraphError("Impact source is not a graph node", details={"node_ids": unknown})
    source_set = set(sources)
    threshold = CONFIDENCE_RANK[min_confidence]
    best: dict[str, tuple[int, Confidence, tuple[GraphEdge, ...], str]] = {}

    for source in sources:
        paths = graph.dependent_paths(source, max_depth)
        source_node = graph.node(source)
        source_label = source_node.label if source_node is not None else source
        for target, (depth, path) in paths.items():
            if target in source_set or not path:
                continue
            weakest = min(path, key=lambda edge: CONFIDENCE_RANK[edge.confidence]).confidence
            if CONFIDENCE_RANK[weakest] < threshold:
                continue
            candidate = (depth, weakest, path, source_label)
            current = best.get(target)
            if current is None or _better_candidate(candidate, current):
                best[target] = candidate

    items: list[ImpactItem] = []
    for target, (depth, weakest, path, source_label) in best.items():
        node = graph.node(target)
        if node is None:
            continue
        relations = " -> ".join(edge.relation.value for edge in path)
        items.append(
            ImpactItem(
                component_id=target,
                component_label=node.label,
                file_path=node.file_path,
                kind=node.kind,
                depth=depth,
                relation_path=tuple(edge_evidence(edge) for edge in path),
                confidence=weakest,
                reason=(
                    f"Dependent of {source_label} via {len(path)} edge(s): {relations}"
                ),
            )
        )
    return tuple(sorted(items, key=lambda item: (item.depth, item.component_id)))


def _better_candidate(
    candidate: tuple[int, Confidence, tuple[GraphEdge, ...], str],
    current: tuple[int, Confidence, tuple[GraphEdge, ...], str],
) -> bool:
    """Prefer lower depth, then stronger confidence, then a stable path tie-break."""
    if candidate[0] != current[0]:
        return candidate[0] < current[0]
    if candidate[1] != current[1]:
        return CONFIDENCE_RANK[candidate[1]] > CONFIDENCE_RANK[current[1]]
    if candidate[2] != current[2]:
        return _path_key(candidate[2]) < _path_key(current[2])
    return candidate[3] < current[3]


def compute_metrics(graph: DiGraph, node_id: str) -> GraphMetrics:
    """Graph-derived metrics used as features in the next phase."""
    if not graph.has_node(node_id):
        raise GraphError("Metrics node is not a graph node", details={"node_id": node_id})
    dependencies = graph.upstream(node_id)
    downstream = graph.downstream(node_id)
    return GraphMetrics(
        node_id=node_id,
        dependency_count=len(dependencies),
        dependency_depth=max(dependencies.values(), default=0),
        downstream_dependents=len(downstream),
        cycle_member=any(node_id in cycle for cycle in graph.cycles()),
    )
