"""Evidence-backed test-to-code mapping tests."""

from __future__ import annotations

from pathlib import Path

from fixtures.feature_fixtures import file_change, symbol
from fixtures.recommendation_fixtures import (
    impact_item,
    known_graph_snapshot,
    write_known_repo,
)
from impactmind.contracts.common import (
    Confidence,
    EvidenceRef,
    RecommendationTier,
    RelationKind,
    SymbolKind,
)
from impactmind.domain.tests.discovery import discover_tests
from impactmind.domain.tests.mapper import map_tests_to_changes


def test_changed_file_import_creates_a_direct_recommendation(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    discovered = discover_tests(tmp_path)

    outcome = map_tests_to_changes(discovered, changed_files=(file_change("src/app.py"),))

    assert len(outcome.recommendations) == 1
    recommendation = outcome.recommendations[0]
    assert recommendation.test_id == "tests/test_app.py"
    assert recommendation.tier == RecommendationTier.DIRECT
    assert recommendation.confidence == Confidence.CONFIRMED
    assert "file:src/app.py" in outcome.covered_targets
    assert any(
        item.relation == RelationKind.IMPORTS
        and item.provenance == "test:import"
        and item.target == "src/app.py"
        for item in recommendation.evidence
    )


def test_changed_symbol_reference_creates_a_direct_recommendation(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    discovered = discover_tests(tmp_path)

    outcome = map_tests_to_changes(
        discovered,
        changed_symbols=(symbol("Service", SymbolKind.CLASS, path="src/app.py"),),
    )

    app = next(item for item in outcome.recommendations if item.path == "tests/test_app.py")
    assert app.tier == RecommendationTier.DIRECT
    assert any(item.provenance == "test:symbol" for item in app.evidence)
    assert "symbol:src/app.py:Service" in outcome.covered_targets


def test_naming_convention_alone_creates_a_direct_recommendation(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "app.py").write_text("def run(): pass\n", encoding="utf-8")
    (tmp_path / "tests" / "test_app.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    discovered = discover_tests(tmp_path)

    outcome = map_tests_to_changes(discovered, changed_files=(file_change("src/app.py"),))

    assert len(outcome.recommendations) == 1
    assert outcome.recommendations[0].tier == RecommendationTier.DIRECT
    assert any(item.provenance == "test:naming" for item in outcome.recommendations[0].evidence)
    assert outcome.recommendations[0].confidence == Confidence.INFERRED


def test_impacted_component_reference_creates_a_potential_recommendation(
    tmp_path: Path,
) -> None:
    write_known_repo(tmp_path)
    discovered = discover_tests(tmp_path)

    outcome = map_tests_to_changes(
        discovered,
        changed_files=(file_change("src/app.py"),),
        impacted=(impact_item("core:helper", "helper", "src/core.py"),),
    )

    by_path = {item.path: item for item in outcome.recommendations}
    assert by_path["tests/test_app.py"].tier == RecommendationTier.DIRECT
    assert by_path["tests/test_core.py"].tier == RecommendationTier.POTENTIAL
    assert "impact:core:helper" in outcome.covered_targets
    assert any(
        item.provenance == "test:impact" for item in by_path["tests/test_core.py"].evidence
    )


def test_graph_distance_creates_a_potential_recommendation(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    (tmp_path / "tests" / "test_api.py").write_text(
        "import src.api\n\ndef test_endpoint():\n    assert src.api.endpoint()\n",
        encoding="utf-8",
    )
    discovered = discover_tests(tmp_path)

    outcome = map_tests_to_changes(
        discovered,
        changed_files=(file_change("src/app.py"),),
        graph_snapshot=known_graph_snapshot(),
    )

    api = next(item for item in outcome.recommendations if item.path == "tests/test_api.py")
    assert api.tier == RecommendationTier.POTENTIAL
    assert "2 graph hop" in api.reason
    assert any(item.provenance == "graph:distance" for item in api.evidence)


def test_no_graph_snapshot_skips_the_distance_rule(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    (tmp_path / "tests" / "test_api.py").write_text(
        "import src.api\n\ndef test_endpoint():\n    assert src.api.endpoint()\n",
        encoding="utf-8",
    )
    discovered = discover_tests(tmp_path)

    outcome = map_tests_to_changes(discovered, changed_files=(file_change("src/app.py"),))

    assert {item.path for item in outcome.recommendations} == {"tests/test_app.py"}


def test_uncovered_changed_file_produces_no_discovered_test_recommendation(
    tmp_path: Path,
) -> None:
    write_known_repo(tmp_path)
    discovered = discover_tests(tmp_path)

    outcome = map_tests_to_changes(
        discovered, changed_files=(file_change("src/missing.py"),)
    )

    assert outcome.recommendations == ()
    assert outcome.covered_targets == frozenset()


def test_mapping_is_deterministic_and_never_claims_execution(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    discovered = discover_tests(tmp_path)
    kwargs = {
        "changed_files": (file_change("src/app.py"),),
        "changed_symbols": (symbol("Service", SymbolKind.CLASS, path="src/app.py"),),
        "impacted": (impact_item("core:helper", "helper", "src/core.py"),),
        "graph_snapshot": known_graph_snapshot(),
    }

    first = map_tests_to_changes(discovered, **kwargs)
    second = map_tests_to_changes(discovered, **kwargs)

    assert first == second
    assert first.recommendations
    for recommendation in first.recommendations:
        assert recommendation.reason
        assert recommendation.executed is False
        assert recommendation.execution_result is None
        assert all(isinstance(item, EvidenceRef) for item in recommendation.evidence)


def test_package_token_does_not_cause_false_direct_matches(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "pkg" / "alpha.py").write_text("def alpha_fn():\n    return 1\n", encoding="utf-8")
    (tmp_path / "pkg" / "beta.py").write_text("def beta_fn():\n    return 2\n", encoding="utf-8")
    (tmp_path / "pkg" / "utils.py").write_text("def util_fn():\n    return 3\n", encoding="utf-8")
    (tmp_path / "other" / "utils.py").write_text(
        "def other_util():\n    return 4\n", encoding="utf-8"
    )

    (tmp_path / "tests" / "test_alpha.py").write_text(
        "from pkg.alpha import alpha_fn\n\ndef test_alpha():\n    assert alpha_fn() == 1\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_beta.py").write_text(
        "from pkg.beta import beta_fn\n\ndef test_beta():\n    assert beta_fn() == 2\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_pkg_init.py").write_text(
        "from pkg import beta\n\ndef test_pkg_init():\n    assert beta is not None\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_other_utils.py").write_text(
        "from other.utils import other_util\n\n"
        "def test_other_utils():\n    assert other_util() == 4\n",
        encoding="utf-8",
    )

    discovered = discover_tests(tmp_path)

    outcome_alpha = map_tests_to_changes(discovered, changed_files=(file_change("pkg/alpha.py"),))
    assert [item.path for item in outcome_alpha.recommendations] == ["tests/test_alpha.py"]
    assert outcome_alpha.recommendations[0].tier == RecommendationTier.DIRECT
    assert outcome_alpha.recommendations[0].confidence == Confidence.CONFIRMED

    outcome_utils = map_tests_to_changes(discovered, changed_files=(file_change("pkg/utils.py"),))
    assert outcome_utils.recommendations == ()
