"""Impact propagation, evidence paths, filtering and graph metrics tests."""

from __future__ import annotations

import pytest

from fixtures.graph_fixtures import edge, known_parse_results, node
from impactmind.contracts.common import Confidence, RelationKind
from impactmind.core.errors import GraphError
from impactmind.domain.graph.builder import GraphBuilder
from impactmind.domain.graph.graph import DiGraph
from impactmind.domain.graph.impact import all_evidence, compute_impact, compute_metrics


def _graph() -> DiGraph:
    return GraphBuilder().build(known_parse_results())


def test_direct_and_transitive_impact_with_depths() -> None:
    impact = compute_impact(_graph(), ["core:handler"])
    depths = {item.component_id: item.depth for item in impact}
    assert depths["app"] == 1
    assert depths["app:Service.run"] == 1
    assert depths["core"] == 1
    assert depths["app:Service"] == 2
    assert depths["cli"] == 2
    assert depths["cli:start"] == 3
    assert "core:handler" not in depths
    assert [(item.depth, item.component_id) for item in impact] == sorted(
        (item.depth, item.component_id) for item in impact
    )


def test_relation_path_is_ordered_evidence() -> None:
    impact = compute_impact(_graph(), ["core:handler"])
    item = next(entry for entry in impact if entry.component_id == "app:main")
    assert [step.relation for step in item.relation_path] == [
        RelationKind.CALLS,
        RelationKind.CALLS,
    ]
    assert [(step.source, step.target) for step in item.relation_path] == [
        ("core:handler", "app:Service.run"),
        ("app:Service.run", "app:main"),
    ]
    assert all(step.provenance == "fixture:call" for step in item.relation_path)
    assert item.component_label == "app.main"
    assert item.file_path == "app.py"
    assert "calls" in item.reason


def test_impact_confidence_is_weakest_link_on_path() -> None:
    impact = {item.component_id: item for item in compute_impact(_graph(), ["core:handler"])}
    assert impact["app:Service.run"].confidence is Confidence.INFERRED
    assert impact["app:main"].confidence is Confidence.INFERRED
    assert impact["cli"].confidence is Confidence.CONFIRMED
    assert impact["app"].confidence is Confidence.CONFIRMED


def test_min_confidence_filters_weak_paths() -> None:
    impact = compute_impact(
        _graph(), ["core:handler"], min_confidence=Confidence.CONFIRMED
    )
    ids = {item.component_id for item in impact}
    assert "app" in ids
    assert "cli" in ids
    assert "file:cli.py" in ids
    assert "app:Service.run" not in ids
    assert "app:main" not in ids
    assert all(item.confidence is Confidence.CONFIRMED for item in impact)


def test_max_depth_bounds_impact() -> None:
    impact = compute_impact(_graph(), ["core:handler"], max_depth=1)
    assert {item.component_id for item in impact} == {"app", "app:Service.run", "core"}
    assert all(item.depth == 1 for item in impact)


def test_cyclic_graph_impact_is_bounded() -> None:
    graph = DiGraph()
    for name in ("A", "B", "C"):
        graph.add_node(node(name))
    graph.add_edge(edge("A", "B"))
    graph.add_edge(edge("B", "C"))
    graph.add_edge(edge("C", "A"))

    impact = compute_impact(graph, ["A"])
    assert {item.component_id: item.depth for item in impact} == {"C": 1, "B": 2}
    assert compute_metrics(graph, "A").cycle_member is True


def test_multiple_sources_are_order_independent() -> None:
    graph = _graph()
    first = compute_impact(graph, ["core:Base", "core:handler"])
    second = compute_impact(graph, ["core:handler", "core:Base"])
    assert first == second


def test_unknown_source_and_empty_sources() -> None:
    graph = _graph()
    assert compute_impact(graph, []) == ()
    with pytest.raises(GraphError) as exc:
        compute_impact(graph, ["does:not:exist"])
    assert exc.value.details["node_ids"] == ["does:not:exist"]


def test_metrics_for_known_node() -> None:
    metrics = compute_metrics(_graph(), "core:handler")
    assert metrics.node_id == "core:handler"
    assert metrics.dependency_count == 1
    assert metrics.dependency_depth == 1
    assert metrics.downstream_dependents == 10
    assert metrics.cycle_member is False


def test_all_evidence_uses_contract_and_matches_edge_count() -> None:
    graph = _graph()
    evidence = all_evidence(graph)
    assert len(evidence) == len(graph.edges())
    assert all(item.provenance for item in evidence)
    assert evidence[0].model_dump(mode="json")["confidence"] in {
        "confirmed",
        "inferred",
        "unknown",
    }
