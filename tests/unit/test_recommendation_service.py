"""Tiered test recommendation service and execution-honesty tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from fixtures.feature_fixtures import file_change, symbol
from fixtures.recommendation_fixtures import (
    analysis_with_recommendations,
    impact_item,
    known_graph_snapshot,
    write_known_repo,
    write_repo_without_tests,
)
from impactmind.contracts.common import Confidence, RecommendationTier, SymbolKind
from impactmind.contracts.tests import TestRecommendation as RecommendationContract
from impactmind.core.errors import PathNotAllowedError
from impactmind.domain.tests.service import TestRecommendationService as RecommendationService


def test_known_repository_produces_all_three_tiers(tmp_path: Path) -> None:
    write_known_repo(tmp_path)

    recommendations = RecommendationService().recommend(
        tmp_path,
        changed_files=(file_change("src/app.py"), file_change("src/new.py")),
        changed_symbols=(symbol("Service", SymbolKind.CLASS, path="src/app.py"),),
        impacted=(impact_item("core:helper", "helper", "src/core.py"),),
        graph_snapshot=known_graph_snapshot(),
    )

    assert {item.tier for item in recommendations} == {
        RecommendationTier.DIRECT,
        RecommendationTier.POTENTIAL,
        RecommendationTier.SUGGESTED_MISSING,
    }
    assert all(item.reason for item in recommendations)


def test_repository_without_tests_yields_only_suggested_missing(tmp_path: Path) -> None:
    write_repo_without_tests(tmp_path)

    recommendations = RecommendationService().recommend(
        tmp_path,
        changed_files=(file_change("src/app.py"), file_change("src/core.py")),
    )

    assert len(recommendations) == 2
    assert all(item.tier is RecommendationTier.SUGGESTED_MISSING for item in recommendations)
    assert [item.path for item in recommendations] == [
        "tests/test_app.py",
        "tests/test_core.py",
    ]


def test_suggested_tests_are_never_labelled_executed(tmp_path: Path) -> None:
    write_repo_without_tests(tmp_path)

    recommendations = RecommendationService().recommend(
        tmp_path, changed_files=(file_change("src/app.py"),)
    )

    assert recommendations
    for item in recommendations:
        assert item.tier is RecommendationTier.SUGGESTED_MISSING
        assert item.executed is False
        assert item.execution_result is None
        assert "suggestion" in item.reason


def test_empty_changes_produce_no_recommendations(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    recommendations = RecommendationService().recommend(tmp_path)
    assert recommendations == ()


def test_recommendations_are_deterministic(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    service = RecommendationService()
    kwargs = {
        "changed_files": (file_change("src/app.py"), file_change("src/new.py")),
        "impacted": (impact_item("core:helper", "helper", "src/core.py"),),
    }

    first = service.recommend(tmp_path, **kwargs)
    second = service.recommend(tmp_path, **kwargs)
    assert first == second


def test_duplicate_suggested_stems_are_disambiguated(tmp_path: Path) -> None:
    write_repo_without_tests(tmp_path)

    recommendations = RecommendationService().recommend(
        tmp_path,
        changed_files=(file_change("src/app.py"), file_change("lib/app.py")),
    )

    paths = [item.path for item in recommendations]
    assert len(set(paths)) == 2
    assert all(path.startswith("tests/") and path.endswith(".py") for path in paths)


def test_service_enforces_allowed_roots(tmp_path: Path) -> None:
    write_known_repo(tmp_path)

    with pytest.raises(PathNotAllowedError, match="outside the allowed roots"):
        RecommendationService().recommend(
            tmp_path,
            changed_files=(file_change("src/app.py"),),
            allowed_roots=(tmp_path / "elsewhere",),
        )


def _recommendation(**overrides: object) -> RecommendationContract:
    values: dict[str, object] = {
        "test_id": "tests/test_app.py",
        "path": "tests/test_app.py",
        "tier": RecommendationTier.DIRECT,
        "reason": "observed import",
        "confidence": Confidence.CONFIRMED,
    }
    values.update(overrides)
    return RecommendationContract(**values)  # type: ignore[arg-type]


def test_contract_rejects_execution_result_without_execution() -> None:
    with pytest.raises(ValidationError, match="executed=True"):
        _recommendation(execution_result="passed")


def test_contract_rejects_execution_claim_without_a_result() -> None:
    with pytest.raises(ValidationError, match="execution_result"):
        _recommendation(executed=True)


def test_contract_accepts_a_real_execution_result() -> None:
    recommendation = _recommendation(executed=True, execution_result="3 passed")
    assert recommendation.executed is True
    assert recommendation.execution_result == "3 passed"


def test_recommendations_slot_into_analysis_result_without_execution(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    recommendations = RecommendationService().recommend(
        tmp_path,
        changed_files=(file_change("src/app.py"), file_change("src/new.py")),
    )

    analysis = analysis_with_recommendations(recommendations)
    payload = analysis.model_dump(mode="json")

    assert len(payload["test_recommendations"]) == len(recommendations)
    assert {item["tier"] for item in payload["test_recommendations"]} == {
        "direct",
        "suggested_missing",
    }
    assert all(
        item["executed"] is False and item["execution_result"] is None
        for item in payload["test_recommendations"]
    )
