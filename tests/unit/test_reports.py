"""Report builders must be faithful projections of one AnalysisResult."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from uuid import uuid4

from fixtures.feature_fixtures import file_change
from fixtures.recommendation_fixtures import (
    analysis_with_recommendations,
    impact_item,
    known_graph_snapshot,
)
from impactmind.contracts.analysis import AnalysisResult
from impactmind.contracts.common import (
    ComparisonKind,
    Confidence,
    EvidenceRef,
    RecommendationTier,
)
from impactmind.contracts.repository import CommitRef
from impactmind.contracts.tests import TestRecommendation as Recommendation
from impactmind.reports.builder import build_csv, build_json


def _result() -> AnalysisResult:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    base = CommitRef(
        sha="a" * 40,
        short_sha="aaaaaaa",
        message_summary="base commit",
        authored_at=now,
    )
    target = CommitRef(
        sha="b" * 40,
        short_sha="bbbbbbb",
        message_summary="target commit",
        authored_at=now,
        parents=(base.sha,),
    )
    snapshot = known_graph_snapshot()
    evidence = tuple(
        EvidenceRef(
            source=edge.source,
            target=edge.target,
            relation=edge.relation,
            confidence=edge.confidence,
            provenance=edge.provenance,
        )
        for edge in snapshot.edges
    )
    recommendation = Recommendation(
        test_id="test:src/core.py",
        path="tests/test_core.py",
        tier=RecommendationTier.DIRECT,
        reason="observed import of src/core.py",
        evidence=(evidence[0],),
        confidence=Confidence.CONFIRMED,
    )
    seed = analysis_with_recommendations((recommendation,))
    return seed.model_copy(
        update={
            "analysis_id": uuid4(),
            "repository_id": uuid4(),
            "base_commit": base,
            "target_commit": target,
            "comparison_kind": ComparisonKind.COMMITS,
            "changed_files": (file_change("src/core.py", insertions=4, deletions=1),),
            "dependency_evidence": evidence,
            "impacted_components": (impact_item("src:core", "core", "src/core.py"),),
            "graph_snapshot": snapshot,
            "model_version": None,
            "warnings": (),
            "limitations": ("historical data unavailable",),
            "started_at": now,
            "finished_at": now,
        }
    )


def test_json_report_is_full_fidelity() -> None:
    result = _result()
    payload = build_json(result)
    assert result == AnalysisResult.model_validate_json(payload)


def test_csv_report_contains_every_required_section() -> None:
    text = build_csv(_result())
    rows = list(csv.reader(io.StringIO(text)))
    sections = {row[0] for row in rows[1:]}
    assert {
        "analysis",
        "risk",
        "changed_file",
        "dependency_evidence",
        "impacted_component",
        "test_recommendation",
        "limitation",
    } <= sections
    assert ["risk", "prediction_mode", "heuristic"] in rows
    assert ["analysis", "base_commit", "a" * 40] in rows
    assert ["analysis", "target_commit", "b" * 40] in rows
    assert any(row[1] == "src/core.py" for row in rows if row[0] == "changed_file")
    assert any(
        "path=tests/test_core.py" in row[2] for row in rows if row[0] == "test_recommendation"
    )
    recommendation_rows = [
        row for row in rows if row[0] == "test_recommendation" and row[1] != "count"
    ]
    assert recommendation_rows
    assert all("executed=false" in row[2] for row in recommendation_rows)
