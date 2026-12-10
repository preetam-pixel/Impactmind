"""In-memory typed directed graph with deterministic, evidence-aware traversal."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from impactmind.contracts.common import Confidence, RelationKind
from impactmind.contracts.graph import GraphEdge, GraphNode, GraphSnapshot
from impactmind.contracts.symbols import UnresolvedSymbol
from impactmind.core.errors import GraphError, ResourceLimitError

CONFIDENCE_RANK: dict[Confidence, int] = {
    Confidence.CONFIRMED: 3,
    Confidence.INFERRED: 2,
    Confidence.UNKNOWN: 1,
}


def _confidence_rank(confidence: Confidence) -> int:
    return CONFIDENCE_RANK[confidence]


def _best_edge(edges: Iterable[GraphEdge]) -> GraphEdge:
    """Pick the strongest, then lexicographically first edge for a neighbour."""
    return sorted(
        edges,
        key=lambda edge: (
            -_confidence_rank(edge.confidence),
            edge.relation.value,
            edge.provenance,
        ),
    )[0]


class DiGraph:
    """Directed multigraph whose edges carry confidence and provenance.

    Edges run from a dependent to its dependency: ``A imports B`` is an edge
    ``A -> B``. Consequently successors are *dependencies* (upstream) and
    predecessors are *dependents* (downstream). All orderings are deterministic
    so impact results can be reproduced exactly.
    """

    def __init__(self, max_nodes: int | None = None) -> None:
        self._max_nodes = max_nodes
        self._nodes: dict[str, GraphNode] = {}
        self._successors: dict[str, dict[str, list[GraphEdge]]] = {}
        self._predecessors: dict[str, dict[str, list[GraphEdge]]] = {}
        self._unresolved: tuple[UnresolvedSymbol, ...] = ()

    def add_node(self, node: GraphNode) -> None:
        """Add a node, enforcing uniqueness and the configured node cap."""
        if node.node_id in self._nodes:
            raise GraphError("Duplicate graph node", details={"node_id": node.node_id})
        if self._max_nodes is not None and len(self._nodes) >= self._max_nodes:
            raise ResourceLimitError(
                "Graph node limit exceeded",
                details={"count": len(self._nodes) + 1, "limit": self._max_nodes},
            )
        self._nodes[node.node_id] = node
        self._successors[node.node_id] = {}
        self._predecessors[node.node_id] = {}

    def add_edge(self, edge: GraphEdge) -> None:
        """Add an edge; both endpoints must already exist."""
        for endpoint in (edge.source, edge.target):
            if endpoint not in self._nodes:
                raise GraphError(
                    "Graph edge references an unknown node", details={"node_id": endpoint}
                )
        self._successors[edge.source].setdefault(edge.target, []).append(edge)
        self._predecessors[edge.target].setdefault(edge.source, []).append(edge)

    def set_unresolved(self, items: Iterable[UnresolvedSymbol]) -> None:
        """Store explicitly unresolved references collected while building."""
        self._unresolved = tuple(
            sorted(items, key=lambda item: (item.referencing_file, item.line or 0, item.name))
        )

    @property
    def unresolved(self) -> tuple[UnresolvedSymbol, ...]:
        """References that could not be resolved and were never fabricated."""
        return self._unresolved

    def has_node(self, node_id: str) -> bool:
        return node_id in self._nodes

    def node(self, node_id: str) -> GraphNode | None:
        return self._nodes.get(node_id)

    def nodes(self) -> tuple[GraphNode, ...]:
        return tuple(self._nodes[node_id] for node_id in sorted(self._nodes))

    def edges(self) -> tuple[GraphEdge, ...]:
        """All edges, deduplicated by (source, target, relation) keeping the strongest."""
        best: dict[tuple[str, str, RelationKind], GraphEdge] = {}
        for targets in self._successors.values():
            for edges in targets.values():
                for edge in edges:
                    key = (edge.source, edge.target, edge.relation)
                    current = best.get(key)
                    if current is None or _confidence_rank(edge.confidence) > _confidence_rank(
                        current.confidence
                    ):
                        best[key] = edge
        return tuple(best[key] for key in sorted(best))

    def __len__(self) -> int:
        return len(self._nodes)

    def dependencies(self, node_id: str) -> tuple[str, ...]:
        """Direct outgoing dependencies (successors)."""
        self._require_node(node_id)
        return tuple(sorted(self._successors[node_id]))

    def dependents(self, node_id: str) -> tuple[str, ...]:
        """Direct incoming dependents (predecessors)."""
        self._require_node(node_id)
        return tuple(sorted(self._predecessors[node_id]))

    def best_edge(self, source: str, target: str) -> GraphEdge | None:
        """Strongest evidence edge between two nodes, if one exists."""
        edges = self._successors.get(source, {}).get(target, [])
        return _best_edge(edges) if edges else None

    def dependency_paths(
        self, node_id: str, max_depth: int | None = None
    ) -> dict[str, tuple[int, tuple[GraphEdge, ...]]]:
        """BFS from ``node_id`` along dependencies to (depth, ordered edge path)."""
        return self._paths(node_id, self._successors, max_depth)

    def dependent_paths(
        self, node_id: str, max_depth: int | None = None
    ) -> dict[str, tuple[int, tuple[GraphEdge, ...]]]:
        """BFS from ``node_id`` along dependents to (depth, ordered edge path).

        Edges are returned in propagation order (changed node -> impacted node),
        i.e. reversed relative to their stored dependent -> dependency direction.
        """
        return self._paths(node_id, self._predecessors, max_depth, reverse=True)

    def _paths(
        self,
        start: str,
        adjacency: dict[str, dict[str, list[GraphEdge]]],
        max_depth: int | None,
        *,
        reverse: bool = False,
    ) -> dict[str, tuple[int, tuple[GraphEdge, ...]]]:
        self._require_node(start)
        result: dict[str, tuple[int, tuple[GraphEdge, ...]]] = {start: (0, ())}
        frontier = [start]
        depth = 0
        while frontier and (max_depth is None or depth < max_depth):
            next_frontier: list[str] = []
            for node in frontier:
                parent_depth, parent_path = result[node]
                for neighbour in sorted(adjacency[node]):
                    if neighbour in result:
                        continue
                    edge = _best_edge(adjacency[node][neighbour])
                    if reverse:
                        edge = edge.model_copy(
                            update={"source": edge.target, "target": edge.source}
                        )
                    result[neighbour] = (parent_depth + 1, (*parent_path, edge))
                    next_frontier.append(neighbour)
            frontier = next_frontier
            depth += 1
        return result

    def defined_by(self, node_id: str, max_depth: int | None = None) -> dict[str, int]:
        """Nodes reachable from ``node_id`` exclusively through DEFINES edges."""
        self._require_node(node_id)
        result: dict[str, int] = {}
        frontier = [node_id]
        depth = 0
        while frontier and (max_depth is None or depth < max_depth):
            next_frontier: list[str] = []
            for node in frontier:
                for neighbour, edges in self._successors[node].items():
                    if neighbour in result or neighbour == node_id:
                        continue
                    if not any(edge.relation is RelationKind.DEFINES for edge in edges):
                        continue
                    result[neighbour] = depth + 1
                    next_frontier.append(neighbour)
            frontier = next_frontier
            depth += 1
        return result

    def upstream(self, node_id: str, max_depth: int | None = None) -> dict[str, int]:
        """Transitive dependencies with their minimum distance."""
        return {
            target: depth
            for target, (depth, _) in self.dependency_paths(node_id, max_depth).items()
            if target != node_id
        }

    def downstream(self, node_id: str, max_depth: int | None = None) -> dict[str, int]:
        """Transitive dependents with their minimum distance."""
        return {
            target: depth
            for target, (depth, _) in self.dependent_paths(node_id, max_depth).items()
            if target != node_id
        }

    def distance(self, source: str, target: str) -> int | None:
        """Shortest dependency distance from source to target, or None."""
        paths = self.dependency_paths(source)
        return paths[target][0] if target in paths else None

    def edge_path(self, source: str, target: str) -> tuple[GraphEdge, ...] | None:
        """Ordered evidence edges on the shortest dependency path, if any."""
        paths = self.dependency_paths(source)
        return paths[target][1] if target in paths else None

    def cycles(self) -> tuple[tuple[str, ...], ...]:
        """Circular dependency groups as canonicalised strongly connected components."""
        found: list[tuple[str, ...]] = []
        for component in self._strongly_connected_components():
            has_self_loop = len(component) == 1 and component[0] in self._successors[component[0]]
            if len(component) > 1 or has_self_loop:
                ordered = sorted(component)
                found.append(tuple(ordered[1:] + ordered[:1]))
        return tuple(sorted(found))

    def snapshot(self) -> GraphSnapshot:
        """Serialisable graph view matching the ``AnalysisResult`` contract."""
        return GraphSnapshot(nodes=self.nodes(), edges=self.edges(), cycles=self.cycles())

    def _require_node(self, node_id: str) -> None:
        if node_id not in self._nodes:
            raise GraphError("Unknown graph node", details={"node_id": node_id})

    def _strongly_connected_components(self) -> list[list[str]]:
        """Iterative Tarjan SCC (avoids recursion limits on large graphs)."""
        index = 0
        indices: dict[str, int] = {}
        low: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        components: list[list[str]] = []

        for root in sorted(self._nodes):
            if root in indices:
                continue
            indices[root] = low[root] = index
            index += 1
            stack.append(root)
            on_stack.add(root)
            work: list[tuple[str, Iterator[str]]] = [
                (root, iter(sorted(self._successors[root])))
            ]
            while work:
                node, children = work[-1]
                descended = False
                for child in children:
                    if child not in indices:
                        indices[child] = low[child] = index
                        index += 1
                        stack.append(child)
                        on_stack.add(child)
                        work.append((child, iter(sorted(self._successors[child]))))
                        descended = True
                        break
                    if child in on_stack:
                        low[node] = min(low[node], indices[child])
                if descended:
                    continue
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == indices[node]:
                    component: list[str] = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    components.append(component)
        return components
