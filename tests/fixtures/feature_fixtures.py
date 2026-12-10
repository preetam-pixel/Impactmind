"""Typed builders for feature and risk test data."""

from __future__ import annotations

from datetime import UTC, datetime

from impactmind.contracts.changes import FileChange
from impactmind.contracts.common import ChangeType, LineRange, SymbolKind
from impactmind.contracts.features import FEATURE_NAMES, FeatureContext, FeatureSet, FeatureValue
from impactmind.contracts.graph import GraphMetrics
from impactmind.contracts.symbols import SymbolRef
from impactmind.core.constants import FEATURE_SCHEMA_VERSION


def file_change(
    path: str,
    *,
    insertions: int = 0,
    deletions: int = 0,
    change_type: ChangeType = ChangeType.MODIFIED,
) -> FileChange:
    return FileChange(
        path=path,
        change_type=change_type,
        insertions=insertions,
        deletions=deletions,
    )


def symbol(qualified_name: str, kind: SymbolKind, *, path: str = "x.py") -> SymbolRef:
    return SymbolRef(
        symbol_id=f"{path}:{qualified_name}",
        kind=kind,
        name=qualified_name.rsplit(".", 1)[-1],
        qualified_name=qualified_name,
        file_path=path,
        line_span=LineRange(start=1, end=2),
    )


def metrics(
    node_id: str,
    *,
    dependency_count: int = 0,
    dependency_depth: int = 0,
    downstream_dependents: int = 0,
    cycle_member: bool = False,
) -> GraphMetrics:
    return GraphMetrics(
        node_id=node_id,
        dependency_count=dependency_count,
        dependency_depth=dependency_depth,
        downstream_dependents=downstream_dependents,
        cycle_member=cycle_member,
    )


def full_context(**overrides: object) -> FeatureContext:
    """A context where every optional input is populated (no missing features)."""
    base: dict[str, object] = {
        "changed_files": (
            file_change("a.py", insertions=10, deletions=2),
            file_change("b.py", insertions=3, deletions=1, change_type=ChangeType.ADDED),
        ),
        "changed_symbols": (
            symbol("a.run", SymbolKind.FUNCTION),
            symbol("a.Service", SymbolKind.CLASS),
            symbol("a.Service.go", SymbolKind.METHOD),
        ),
        "metrics": (metrics("a", dependency_count=4, dependency_depth=2, downstream_dependents=6),),
        "impacted_count": 6,
        "function_complexity": 3.5,
        "class_complexity": 2.0,
        "change_frequency": 7.0,
        "historical_defects": 1.0,
        "test_coverage": 0.8,
        "code_ownership": 0.6,
    }
    base.update(overrides)
    return FeatureContext(**base)  # type: ignore[arg-type]


def feature_set(
    *,
    change_lines: float = 0.0,
    downstream_dependents: float = 0.0,
    dependency_count: float = 0.0,
    schema_version: str = FEATURE_SCHEMA_VERSION,
    available_risk_features: bool = True,
) -> FeatureSet:
    """Build a FeatureSet with the three heuristic drivers set to explicit raw values."""
    values: dict[str, FeatureValue] = {}
    for name in FEATURE_NAMES:
        if name in {"change_lines", "downstream_dependents", "dependency_count"}:
            raw = {
                "change_lines": change_lines,
                "downstream_dependents": downstream_dependents,
                "dependency_count": dependency_count,
            }[name]
            values[name] = FeatureValue(
                name=name,
                value=raw,
                available=available_risk_features,
                source="test",
                reason_if_missing=None if available_risk_features else "not provided",
            )
        else:
            values[name] = FeatureValue(name=name, value=None, available=False, source="test")
    return FeatureSet(
        schema_version=schema_version,
        values=values,
        extracted_at=datetime.now(UTC),
    )
