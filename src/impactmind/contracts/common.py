"""Shared enumerations and value objects."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _StrictStrEnum(StrEnum):
    """String enum with predictable values."""


class AnalysisStatus(_StrictStrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PredictionMode(_StrictStrEnum):
    HEURISTIC = "heuristic"
    ML = "ml"
    UNAVAILABLE = "unavailable"


class ChangeType(_StrictStrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"


class SymbolKind(_StrictStrEnum):
    FILE = "file"
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"


class RelationKind(_StrictStrEnum):
    IMPORTS = "imports"
    CALLS = "calls"
    INHERITS = "inherits"
    DEFINES = "defines"
    REFERENCES = "references"


class Confidence(_StrictStrEnum):
    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class Severity(_StrictStrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class RiskCategory(_StrictStrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class ComparisonKind(_StrictStrEnum):
    COMMITS = "commits"
    WORKING_TREE = "working_tree"
    PROPOSED_FILES = "proposed_files"


class RecommendationTier(_StrictStrEnum):
    DIRECT = "direct"
    POTENTIAL = "potential"
    SUGGESTED_MISSING = "suggested_missing"


class DatabaseStatus(_StrictStrEnum):
    OK = "ok"
    UNAVAILABLE = "unavailable"


class FrozenModel(BaseModel):
    """Base model that rejects unknown fields and is immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class LineRange(FrozenModel):
    """Inclusive 1-based line span."""

    start: int = Field(ge=1)
    end: int = Field(ge=1)


class Warning(FrozenModel):
    """A non-fatal issue discovered during analysis."""

    code: str
    severity: Severity
    message: str
    component: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class EvidenceRef(FrozenModel):
    """A single dependency relationship used as evidence."""

    source: str
    target: str
    relation: RelationKind
    confidence: Confidence
    provenance: str
    line: int | None = Field(default=None, ge=1)
    snippet: str | None = None
