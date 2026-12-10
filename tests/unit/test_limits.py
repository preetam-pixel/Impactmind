"""Resource limit helper tests."""

from __future__ import annotations

import pytest

from impactmind.core.config import Settings
from impactmind.core.errors import ResourceLimitError
from impactmind.core.limits import ResourceLimits, enforce_count, enforce_size


def test_limits_are_derived_from_settings(settings: Settings) -> None:
    limits = ResourceLimits.from_settings(settings)
    assert limits.git_timeout_seconds == settings.git_timeout_seconds
    assert limits.max_diff_bytes == settings.max_diff_bytes
    assert limits.max_graph_nodes == settings.max_graph_nodes


def test_enforce_size_allows_payload_under_limit() -> None:
    enforce_size(b"abc", 10, "diff")


def test_enforce_size_rejects_payload_over_limit() -> None:
    with pytest.raises(ResourceLimitError) as exc:
        enforce_size(b"abcdefghijk", 10, "diff")
    assert exc.value.details["size"] == 11
    assert exc.value.http_status == 413


def test_enforce_count_allows_and_rejects() -> None:
    enforce_count(5, 5, "nodes")
    with pytest.raises(ResourceLimitError):
        enforce_count(6, 5, "nodes")
