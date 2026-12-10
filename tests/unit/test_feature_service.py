"""Tests for the versioned FeatureService and its typed error handling."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from fixtures.feature_fixtures import full_context
from impactmind.contracts.features import FEATURE_NAMES, FeatureContext
from impactmind.core.constants import FEATURE_SCHEMA_VERSION
from impactmind.core.errors import FeatureError
from impactmind.domain.features import service as service_module
from impactmind.domain.features.service import FeatureService


def test_extract_produces_all_features_with_version_and_timestamp() -> None:
    fixed = datetime(2026, 1, 1, tzinfo=UTC)
    feature_set = FeatureService().extract(full_context(), extracted_at=fixed)
    assert feature_set.schema_version == FEATURE_SCHEMA_VERSION
    assert set(feature_set.values) == set(FEATURE_NAMES)
    assert len(feature_set.values) == 16
    assert feature_set.extracted_at == fixed


def test_extract_defaults_to_utc_now() -> None:
    before = datetime.now(UTC)
    feature_set = FeatureService().extract(full_context())
    assert feature_set.extracted_at >= before
    assert feature_set.extracted_at.tzinfo is not None


def test_extract_from_empty_context_marks_only_unknowns_unavailable() -> None:
    feature_set = FeatureService().extract(FeatureContext())
    available = {name for name, value in feature_set.values.items() if value.available}
    assert available == {
        "changed_files",
        "insertions",
        "deletions",
        "change_lines",
        "changed_functions",
        "changed_classes",
        "modified_files",
    }
    for name, value in feature_set.values.items():
        if name not in available:
            assert value.value is None
            assert value.reason_if_missing


def test_incomplete_extractor_registry_raises_typed_error(monkeypatch: pytest.MonkeyPatch) -> None:
    reduced = dict(list(service_module.EXTRACTORS.items())[:-1])
    monkeypatch.setattr(service_module, "EXTRACTORS", reduced)
    with pytest.raises(FeatureError) as exc:
        FeatureService().extract(full_context())
    assert "incomplete" in str(exc.value)
    assert exc.value.details["missing"]


def test_feature_set_vector_maps_unavailable_to_zero_and_preserves_order() -> None:
    feature_set = FeatureService().extract(full_context())
    vector = feature_set.vector(["change_lines", "function_complexity"])
    assert vector == [16.0, 3.5]
    unknown_free = feature_set.vector(["change_lines", "test_coverage"])
    assert unknown_free == [16.0, 0.8]


def test_feature_set_vector_raises_for_unknown_feature() -> None:
    feature_set = FeatureService().extract(full_context())
    with pytest.raises(KeyError):
        feature_set.vector(["not_a_feature"])
