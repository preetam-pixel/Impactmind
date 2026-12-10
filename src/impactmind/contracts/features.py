"""Versioned feature-set contracts."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from impactmind.contracts.changes import FileChange
from impactmind.contracts.common import FrozenModel
from impactmind.contracts.graph import GraphMetrics
from impactmind.contracts.symbols import SymbolRef

FEATURE_NAMES: tuple[str, ...] = (
    "changed_files",
    "insertions",
    "deletions",
    "change_lines",
    "changed_functions",
    "changed_classes",
    "modified_files",
    "dependency_count",
    "dependency_depth",
    "downstream_dependents",
    "function_complexity",
    "class_complexity",
    "change_frequency",
    "historical_defects",
    "test_coverage",
    "code_ownership",
)


class FeatureContext(FrozenModel):
    """Typed inputs available to feature extractors for one analysis.

    Historical and ownership signals are optional: when they are not supplied,
    extractors emit ``available=False`` with a reason instead of a silent zero.
    """

    changed_files: tuple[FileChange, ...] = ()
    changed_symbols: tuple[SymbolRef, ...] = ()
    metrics: tuple[GraphMetrics, ...] = ()
    impacted_count: int | None = None
    complexity_by_symbol: dict[str, float] = Field(default_factory=dict)
    function_complexity: float | None = None
    class_complexity: float | None = None
    change_frequency: float | None = None
    historical_defects: float | None = None
    test_coverage: float | None = None
    code_ownership: float | None = None
    historical_commits: tuple[tuple[str, tuple[str, ...]], ...] | None = None


class FeatureValue(FrozenModel):
    """A single feature with explicit availability metadata."""

    name: str
    value: float | None
    available: bool
    reason_if_missing: str | None = None
    source: str


class FeatureSet(FrozenModel):
    """Named, versioned collection of features for one analysis."""

    schema_version: str
    values: dict[str, FeatureValue] = Field(default_factory=dict)
    extracted_at: datetime

    def vector(self, names: tuple[str, ...] | list[str]) -> list[float]:
        """Return values in a fixed order.

        Unavailable features map to ``0.0`` as an explicitly approved default; callers must
        also pass the availability flags to the ML layer when missingness matters.
        """
        result: list[float] = []
        for name in names:
            feature = self.values.get(name)
            if feature is None:
                raise KeyError(f"Feature '{name}' is not present in this FeatureSet")
            result.append(0.0 if feature.value is None else float(feature.value))
        return result
