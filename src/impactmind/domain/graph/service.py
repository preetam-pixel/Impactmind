"""Dependency graph domain entry point used by orchestration."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from impactmind.contracts.common import Confidence
from impactmind.contracts.graph import GraphAnalysis, GraphMetrics, GraphSnapshot, ImpactItem
from impactmind.contracts.symbols import ParseResult
from impactmind.domain.graph.builder import GraphBuilder, file_node_id
from impactmind.domain.graph.graph import DiGraph
from impactmind.domain.graph.impact import all_evidence, compute_impact, compute_metrics


class GraphService:
    """Build graphs, answer traversal queries and propagate change impact."""

    def __init__(self, max_nodes: int | None = None) -> None:
        self._builder = GraphBuilder(max_nodes=max_nodes)

    def build(self, results: Sequence[ParseResult]) -> DiGraph:
        """Build a graph from parse-result contracts."""
        return self._builder.build(results)

    @staticmethod
    def snapshot(graph: DiGraph) -> GraphSnapshot:
        """Serialisable graph view for the unified analysis result."""
        return graph.snapshot()

    def impact(
        self,
        graph: DiGraph,
        *,
        changed_symbol_ids: Iterable[str] = (),
        changed_file_paths: Iterable[str] = (),
        max_depth: int | None = None,
        min_confidence: Confidence = Confidence.UNKNOWN,
    ) -> tuple[ImpactItem, ...]:
        """Impact from changed symbols and/or changed files.

        File changes are mapped to their file node plus every symbol that file
        defines (so a whole-file edit propagates from its contents); symbol-level
        changes are used directly. The caller decides which of the two applies.
        """
        sources = set(changed_symbol_ids)
        for path in changed_file_paths:
            node_id = file_node_id(path)
            if not graph.has_node(node_id):
                continue
            sources.add(node_id)
            sources.update(graph.defined_by(node_id))
        return compute_impact(
            graph,
            sources,
            max_depth=max_depth,
            min_confidence=min_confidence,
        )

    @staticmethod
    def metrics(graph: DiGraph, node_id: str) -> GraphMetrics:
        """Per-node dependency metrics for feature engineering."""
        return compute_metrics(graph, node_id)

    def analyze(
        self,
        results: Sequence[ParseResult],
        *,
        changed_symbol_ids: Iterable[str] = (),
        changed_file_paths: Iterable[str] = (),
        max_depth: int | None = None,
        min_confidence: Confidence = Confidence.UNKNOWN,
    ) -> GraphAnalysis:
        """Run the whole graph stage and return a typed ``AnalysisResult`` fragment."""
        graph = self.build(results)
        return GraphAnalysis(
            graph_snapshot=self.snapshot(graph),
            dependency_evidence=all_evidence(graph),
            impacted_components=self.impact(
                graph,
                changed_symbol_ids=changed_symbol_ids,
                changed_file_paths=changed_file_paths,
                max_depth=max_depth,
                min_confidence=min_confidence,
            ),
            unresolved=graph.unresolved,
        )
