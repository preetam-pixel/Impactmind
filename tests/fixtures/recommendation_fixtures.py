"""Typed fixtures for test discovery and recommendation tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fixtures.feature_fixtures import feature_set, file_change, symbol
from impactmind.contracts.analysis import AnalysisResult
from impactmind.contracts.common import (
    AnalysisStatus,
    ComparisonKind,
    Confidence,
    EvidenceRef,
    PredictionMode,
    RelationKind,
    RiskCategory,
    SymbolKind,
)
from impactmind.contracts.explanation import AnalysisExplanation, RiskExplanation
from impactmind.contracts.graph import GraphEdge, GraphNode, GraphSnapshot, ImpactItem
from impactmind.contracts.risk import RiskResult
from impactmind.contracts.tests import TestRecommendation

__all__ = [
    "analysis_with_recommendations",
    "file_change",
    "impact_item",
    "known_graph_snapshot",
    "symbol",
    "write_known_repo",
    "write_repo_without_tests",
]


def write_known_repo(root: Path) -> None:
    """Create a small repository with three known test mappings."""
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "src" / "app.py").write_text(
        "class Service:\n"
        "    def run(self):\n"
        "        return helper()\n"
        "\n"
        "def app_entry():\n"
        "    return Service()\n",
        encoding="utf-8",
    )
    (root / "src" / "core.py").write_text(
        "def helper():\n    return 1\n", encoding="utf-8"
    )
    (root / "src" / "api.py").write_text(
        "def endpoint():\n    return 2\n", encoding="utf-8"
    )
    (root / "tests" / "test_app.py").write_text(
        "from src.app import Service\n"
        "\n"
        "def test_service_run():\n"
        "    assert Service().run() is not None\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_core.py").write_text(
        "from src.core import helper\n"
        "\n"
        "def test_helper():\n"
        "    assert helper() == 1\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_unrelated.py").write_text(
        "def test_unrelated():\n    assert True\n", encoding="utf-8"
    )
    (root / "README.md").write_text("This is not a test file.\n", encoding="utf-8")


def write_repo_without_tests(root: Path) -> None:
    """Create a repository with source files but no discoverable tests."""
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "app.py").write_text("def run(): return 1\n", encoding="utf-8")
    (root / "src" / "core.py").write_text("def helper(): return 2\n", encoding="utf-8")
    (root / "README.md").write_text("No tests here.\n", encoding="utf-8")


def impact_item(
    component_id: str,
    label: str,
    path: str,
    *,
    depth: int = 1,
) -> ImpactItem:
    """Build an impacted component with one concrete dependency edge."""
    return ImpactItem(
        component_id=component_id,
        component_label=label,
        file_path=path,
        kind=SymbolKind.FUNCTION,
        depth=depth,
        relation_path=(
            EvidenceRef(
                source="src/app.py",
                target=component_id,
                relation=RelationKind.CALLS,
                confidence=Confidence.INFERRED,
                provenance="fixture:impact",
            ),
        ),
        confidence=Confidence.INFERRED,
        reason="fixture dependency edge",
    )


def known_graph_snapshot() -> GraphSnapshot:
    """app -> core -> api, so api is two hops from app."""
    nodes = (
        GraphNode(
            node_id="src:app",
            kind=SymbolKind.MODULE,
            label="app",
            file_path="src/app.py",
        ),
        GraphNode(
            node_id="src:core",
            kind=SymbolKind.MODULE,
            label="core",
            file_path="src/core.py",
        ),
        GraphNode(
            node_id="src:api",
            kind=SymbolKind.MODULE,
            label="api",
            file_path="src/api.py",
        ),
    )
    edges = (
        GraphEdge(
            source="src:app",
            target="src:core",
            relation=RelationKind.IMPORTS,
            confidence=Confidence.CONFIRMED,
            provenance="fixture:graph",
        ),
        GraphEdge(
            source="src:core",
            target="src:api",
            relation=RelationKind.CALLS,
            confidence=Confidence.INFERRED,
            provenance="fixture:graph",
        ),
    )
    return GraphSnapshot(nodes=nodes, edges=edges)


def analysis_with_recommendations(
    recommendations: tuple[TestRecommendation, ...],
) -> AnalysisResult:
    """Build a valid unified result carrying Phase 7 recommendations."""
    now = datetime.now(UTC)
    return AnalysisResult(
        analysis_id=uuid4(),
        repository_id=uuid4(),
        comparison_kind=ComparisonKind.WORKING_TREE,
        features=feature_set(),
        risk=RiskResult(
            prediction_mode=PredictionMode.HEURISTIC,
            score=0.0,
            category=RiskCategory.LOW,
            threshold_config="default-v1",
            rationale="fixture analysis for recommendation integration",
        ),
        prediction_mode=PredictionMode.HEURISTIC,
        execution_status=AnalysisStatus.SUCCEEDED,
        started_at=now,
        finished_at=now,
        explanation=AnalysisExplanation(
            risk=RiskExplanation(category_reason="fixture score below low threshold"),
        ),
        test_recommendations=recommendations,
    )
