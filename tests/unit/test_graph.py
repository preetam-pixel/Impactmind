"""Typed DiGraph traversal, validation, cycle detection and snapshot tests."""

from __future__ import annotations

import pytest

from fixtures.graph_fixtures import edge, node, small_graph
from impactmind.contracts.common import Confidence, RelationKind, SymbolKind
from impactmind.contracts.symbols import UnresolvedSymbol
from impactmind.core.errors import GraphError, ResourceLimitError
from impactmind.domain.graph.graph import DiGraph


def test_duplicate_node_and_unknown_edge_endpoint_are_rejected() -> None:
    graph = small_graph()
    with pytest.raises(GraphError) as duplicate:
        graph.add_node(node("A"))
    assert duplicate.value.details["node_id"] == "A"

    with pytest.raises(GraphError) as missing:
        graph.add_edge(edge("A", "missing"))
    assert missing.value.details["node_id"] == "missing"


def test_node_cap_is_enforced() -> None:
    graph = DiGraph(max_nodes=1)
    graph.add_node(node("only"))
    with pytest.raises(ResourceLimitError) as exc:
        graph.add_node(node("second"))
    assert exc.value.details["limit"] == 1
    assert len(graph) == 1


def test_direct_dependencies_and_dependents() -> None:
    graph = small_graph()
    assert graph.dependencies("A") == ("B",)
    assert graph.dependents("B") == ("A",)
    assert graph.dependencies("C") == ()
    assert graph.dependents("A") == ()
    assert graph.dependents("D") == ("D",)


def test_upstream_downstream_and_distance() -> None:
    graph = small_graph()
    assert graph.upstream("A") == {"B": 1, "C": 2}
    assert graph.downstream("C") == {"B": 1, "A": 2}
    assert graph.distance("A", "C") == 2
    assert graph.distance("C", "A") is None
    assert graph.downstream("D") == {}


def test_max_depth_bounds_traversal() -> None:
    graph = small_graph()
    assert graph.upstream("A", max_depth=1) == {"B": 1}
    assert graph.downstream("C", max_depth=1) == {"B": 1}
    assert graph.dependent_paths("C", max_depth=0) == {"C": (0, ())}


def test_edge_path_carries_ordered_evidence() -> None:
    graph = small_graph()
    path = graph.edge_path("A", "C")
    assert path is not None
    assert [(item.source, item.target) for item in path] == [("A", "B"), ("B", "C")]
    assert all(item.relation is RelationKind.CALLS for item in path)
    assert graph.edge_path("C", "A") is None
    assert graph.best_edge("A", "B") == path[0]


def test_parallel_edges_are_deduplicated_to_strongest() -> None:
    graph = DiGraph()
    graph.add_node(node("A"))
    graph.add_node(node("B"))
    graph.add_edge(edge("A", "B", confidence=Confidence.UNKNOWN, provenance="weak"))
    graph.add_edge(edge("A", "B", confidence=Confidence.CONFIRMED, provenance="strong"))
    strongest = graph.best_edge("A", "B")
    assert strongest is not None and strongest.provenance == "strong"
    assert len(graph.edges()) == 1
    assert graph.edges()[0].confidence is Confidence.CONFIRMED


def test_cycle_detection_finds_scc_and_self_loop() -> None:
    graph = small_graph()
    graph.add_edge(edge("C", "A"))
    assert set(graph.cycles()) == {("B", "C", "A"), ("D",)}


def test_dag_has_no_cycles() -> None:
    graph = DiGraph()
    for name in ("A", "B", "C"):
        graph.add_node(node(name))
    graph.add_edge(edge("A", "B"))
    graph.add_edge(edge("B", "C"))
    assert graph.cycles() == ()


def test_snapshot_is_sorted_deterministic_and_contract_typed() -> None:
    first = small_graph().snapshot()
    second = small_graph().snapshot()
    assert first == second
    assert [item.node_id for item in first.nodes] == ["A", "B", "C", "D"]
    assert [(item.source, item.target) for item in first.edges] == [
        ("A", "B"),
        ("B", "C"),
        ("D", "D"),
    ]
    assert first.cycles == (("D",),)
    assert first.nodes[0].kind is SymbolKind.FUNCTION
    assert "confidence" in first.edges[0].model_dump(mode="json")


def test_dependent_paths_edges_run_in_propagation_order() -> None:
    graph = small_graph()
    paths = graph.dependent_paths("C")
    depth, path = paths["A"]
    assert depth == 2
    assert [(item.source, item.target) for item in path] == [("C", "B"), ("B", "A")]


def test_defined_by_follows_only_defines_edges() -> None:
    graph = DiGraph()
    graph.add_node(node("file:x.py", kind=SymbolKind.FILE, path="x.py"))
    graph.add_node(node("mod", kind=SymbolKind.MODULE))
    graph.add_node(node("fn"))
    graph.add_node(node("dep"))
    graph.add_edge(edge("file:x.py", "mod", relation=RelationKind.DEFINES))
    graph.add_edge(edge("mod", "fn", relation=RelationKind.DEFINES))
    graph.add_edge(edge("fn", "dep", relation=RelationKind.CALLS))
    assert graph.defined_by("file:x.py") == {"mod": 1, "fn": 2}


def test_unresolved_references_are_stored_sorted() -> None:
    graph = DiGraph()
    graph.set_unresolved(
        [
            UnresolvedSymbol(referencing_file="b.py", name="zeta", reason="r"),
            UnresolvedSymbol(referencing_file="a.py", name="beta", reason="r", line=2),
            UnresolvedSymbol(referencing_file="a.py", name="alpha", reason="r", line=1),
        ]
    )
    assert [(item.referencing_file, item.name) for item in graph.unresolved] == [
        ("a.py", "alpha"),
        ("a.py", "beta"),
        ("b.py", "zeta"),
    ]


def test_unknown_node_queries_raise_typed_error() -> None:
    graph = small_graph()
    with pytest.raises(GraphError):
        graph.dependencies("unknown")
    with pytest.raises(GraphError):
        graph.dependent_paths("unknown")
