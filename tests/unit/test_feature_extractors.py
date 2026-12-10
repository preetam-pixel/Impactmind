"""Unit tests for every feature extractor, including explicit missing-value semantics."""

from __future__ import annotations

import pytest

from fixtures.feature_fixtures import file_change, full_context, metrics, symbol
from impactmind.contracts.common import ChangeType, SymbolKind
from impactmind.contracts.features import FEATURE_NAMES, FeatureContext, FeatureValue
from impactmind.domain.features.extractors import EXTRACTORS


def _value(name: str, context: FeatureContext) -> FeatureValue:
    return EXTRACTORS[name](context)


# --- one test per extractor -------------------------------------------------

def test_changed_files() -> None:
    value = _value("changed_files", full_context())
    assert value.available is True
    assert value.value == 2.0
    assert value.source == "changes"


def test_insertions() -> None:
    assert _value("insertions", full_context()).value == 13.0


def test_deletions() -> None:
    assert _value("deletions", full_context()).value == 3.0


def test_change_lines() -> None:
    assert _value("change_lines", full_context()).value == 16.0


def test_changed_functions() -> None:
    # FUNCTION + METHOD counted, CLASS not (a.run, a.Service.go).
    assert _value("changed_functions", full_context()).value == 2.0


def test_changed_classes() -> None:
    assert _value("changed_classes", full_context()).value == 1.0


def test_modified_files() -> None:
    # Only a.py is MODIFIED; b.py is ADDED.
    assert _value("modified_files", full_context()).value == 1.0


def test_dependency_count() -> None:
    context = full_context(
        metrics=(metrics("a", dependency_count=4), metrics("b", dependency_count=3))
    )
    assert _value("dependency_count", context).value == 7.0


def test_dependency_depth() -> None:
    context = full_context(
        metrics=(metrics("a", dependency_depth=2), metrics("b", dependency_depth=5))
    )
    assert _value("dependency_depth", context).value == 5.0


def test_dependency_depth_prefers_max_not_sum() -> None:
    context = full_context(
        metrics=(metrics("a", dependency_depth=2), metrics("b", dependency_depth=3))
    )
    assert _value("dependency_depth", context).value == 3.0


def test_downstream_dependents_from_impacted_count() -> None:
    context = full_context(impacted_count=9, metrics=(metrics("a", downstream_dependents=6),))
    assert _value("downstream_dependents", context).value == 9.0
    assert _value("downstream_dependents", context).source == "graph"


def test_downstream_dependents_from_metrics_when_no_impact_count() -> None:
    context = full_context(
        impacted_count=None,
        metrics=(metrics("a", downstream_dependents=6), metrics("b", downstream_dependents=2)),
    )
    assert _value("downstream_dependents", context).value == 8.0


def test_function_complexity() -> None:
    assert _value("function_complexity", full_context()).value == 3.5


def test_class_complexity() -> None:
    assert _value("class_complexity", full_context()).value == 2.0


def test_change_frequency() -> None:
    assert _value("change_frequency", full_context()).value == 7.0


def test_historical_defects() -> None:
    assert _value("historical_defects", full_context()).value == 1.0


def test_test_coverage() -> None:
    assert _value("test_coverage", full_context()).value == 0.8


def test_code_ownership() -> None:
    assert _value("code_ownership", full_context()).value == 0.6


# --- missing-value semantics ------------------------------------------------

@pytest.mark.parametrize(
    "name",
    [
        "dependency_count",
        "dependency_depth",
        "downstream_dependents",
        "function_complexity",
        "class_complexity",
        "change_frequency",
        "historical_defects",
        "test_coverage",
        "code_ownership",
    ],
)
def test_unavailable_features_emit_reason_and_no_zero(name: str) -> None:
    empty = FeatureContext()
    value = _value(name, empty)
    assert value.available is False
    assert value.value is None
    assert value.reason_if_missing
    assert value.name == name


def test_downstream_unavailable_when_both_sources_absent() -> None:
    value = _value("downstream_dependents", FeatureContext())
    assert value.value is None
    assert "impact count" in (value.reason_if_missing or "")


def test_change_derived_features_are_always_available_even_when_empty() -> None:
    empty = FeatureContext()
    for name in ("changed_files", "insertions", "deletions", "change_lines", "modified_files"):
        value = _value(name, empty)
        assert value.available is True
        assert value.value == 0.0


def test_symbol_count_features_always_available_when_no_symbols() -> None:
    empty = FeatureContext()
    assert _value("changed_functions", empty).value == 0.0
    assert _value("changed_classes", empty).value == 0.0


def test_extractor_registry_covers_every_feature_name() -> None:
    assert set(EXTRACTORS) == set(FEATURE_NAMES)
    assert len(EXTRACTORS) == 16


def test_changed_features_with_explicit_symbols_of_each_kind() -> None:
    context = FeatureContext(
        changed_symbols=(
            symbol("f", SymbolKind.FUNCTION),
            symbol("m", SymbolKind.METHOD),
            symbol("C", SymbolKind.CLASS),
            symbol("mod", SymbolKind.MODULE),
        )
    )
    assert _value("changed_functions", context).value == 2.0
    assert _value("changed_classes", context).value == 1.0


def test_modified_files_counts_only_modified_change_type() -> None:
    context = FeatureContext(
        changed_files=(
            file_change("a.py", change_type=ChangeType.MODIFIED),
            file_change("b.py", change_type=ChangeType.ADDED),
            file_change("c.py", change_type=ChangeType.DELETED),
            file_change("d.py", change_type=ChangeType.RENAMED),
        )
    )
    assert _value("modified_files", context).value == 1.0


def test_git_history_computes_change_frequency_and_code_ownership() -> None:
    context = FeatureContext(
        changed_files=(file_change("app/core.py", change_type=ChangeType.MODIFIED),),
        historical_commits=(
            ("alice@example.com", ("app/core.py", "README.md")),
            ("bob@example.com", ("app/core.py",)),
            ("alice@example.com", ("app/core.py", "app/other.py")),
            ("alice@example.com", ("app/core.py",)),
            ("bob@example.com", ("app/core.py",)),
            ("charlie@example.com", ("unrelated.py",)),
        ),
    )
    freq = _value("change_frequency", context)
    ownership = _value("code_ownership", context)
    assert freq.available is True
    assert freq.value == 5.0
    assert ownership.available is True
    assert ownership.value == 0.6


def test_git_history_falls_back_cleanly_for_new_or_shallow_files() -> None:
    context = FeatureContext(
        changed_files=(file_change("brand_new.py", change_type=ChangeType.ADDED),),
        historical_commits=(("alice@example.com", ("other.py",)),),
    )
    freq = _value("change_frequency", context)
    ownership = _value("code_ownership", context)
    assert freq.available is False
    assert freq.value is None
    assert ownership.available is False
    assert ownership.value is None
