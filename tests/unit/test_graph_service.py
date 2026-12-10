"""GraphService facade and AnalysisResult integration tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from fixtures.graph_fixtures import known_parse_results
from impactmind.contracts.analysis import AnalysisResult
from impactmind.contracts.common import (
    AnalysisStatus,
    ComparisonKind,
    PredictionMode,
    RiskCategory,
)
from impactmind.contracts.explanation import AnalysisExplanation, RiskExplanation
from impactmind.contracts.features import FEATURE_NAMES, FeatureSet, FeatureValue
from impactmind.contracts.graph import GraphAnalysis
from impactmind.contracts.risk import RiskResult
from impactmind.core.errors import ResourceLimitError
from impactmind.domain.graph.graph import DiGraph
from impactmind.domain.graph.service import GraphService


def _service() -> GraphService:
    return GraphService()


def test_build_returns_typed_graph() -> None:
    graph = _service().build(known_parse_results())
    assert isinstance(graph, DiGraph)
    assert len(graph) == 12
    assert _service().snapshot(graph) == graph.snapshot()


def test_impact_from_changed_symbol() -> None:
    graph = _service().build(known_parse_results())
    impact = _service().impact(graph, changed_symbol_ids=["core:handler"])
    assert {item.component_id for item in impact} >= {"app", "app:Service.run", "cli"}


def test_impact_from_changed_file_propagates_from_defined_symbols() -> None:
    graph = _service().build(known_parse_results())
    impact = _service().impact(graph, changed_file_paths=["core.py"])
    ids = {item.component_id for item in impact}
    assert "app" in ids
    assert "cli" in ids
    assert "core" not in ids
    assert "core:handler" not in ids


def test_analyze_returns_complete_typed_fragment() -> None:
    result = _service().analyze(known_parse_results(), changed_symbol_ids=["core:handler"])
    assert isinstance(result, GraphAnalysis)
    assert len(result.graph_snapshot.nodes) == 12
    assert len(result.dependency_evidence) == 17
    assert len(result.impacted_components) == 10
    assert [(item.referencing_file, item.name) for item in result.unresolved] == [("core.py", "os")]


def test_graph_fragment_slots_into_unified_analysis_result() -> None:
    graph_result = _service().analyze(
        known_parse_results(), changed_symbol_ids=["core:handler"]
    )
    now = datetime.now(UTC)
    result = AnalysisResult(
        analysis_id=uuid4(),
        repository_id=uuid4(),
        comparison_kind=ComparisonKind.WORKING_TREE,
        dependency_evidence=graph_result.dependency_evidence,
        impacted_components=graph_result.impacted_components,
        features=FeatureSet(
            schema_version="features-1.0",
            values={
                name: FeatureValue(name=name, value=None, available=False, source="test")
                for name in FEATURE_NAMES
            },
            extracted_at=now,
        ),
        risk=RiskResult(
            prediction_mode=PredictionMode.HEURISTIC,
            score=0.2,
            category=RiskCategory.LOW,
            threshold_config="default-v1",
            rationale="graph fragment integration test",
        ),
        prediction_mode=PredictionMode.HEURISTIC,
        execution_status=AnalysisStatus.SUCCEEDED,
        started_at=now,
        finished_at=now,
        explanation=AnalysisExplanation(risk=RiskExplanation(category_reason="low")),
        graph_snapshot=graph_result.graph_snapshot,
    )
    payload = result.model_dump(mode="json")
    assert payload["graph_snapshot"]["cycles"] == []
    assert len(payload["impacted_components"]) == 10
    assert payload["dependency_evidence"][0]["relation"] in {
        "defines",
        "imports",
        "calls",
        "inherits",
        "references",
    }


def test_metrics_and_node_cap_delegation() -> None:
    service = _service()
    graph = service.build(known_parse_results())
    assert service.metrics(graph, "core:handler").dependency_count == 1
    with pytest.raises(ResourceLimitError):
        GraphService(max_nodes=2).build(known_parse_results())
