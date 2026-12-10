"""Parsing and symbol-extraction contracts."""

from __future__ import annotations

from impactmind.contracts.common import (
    Confidence,
    EvidenceRef,
    FrozenModel,
    LineRange,
    SymbolKind,
    Warning,
)


class SymbolRef(FrozenModel):
    """A function, class, method, module or file declaration."""

    symbol_id: str
    kind: SymbolKind
    name: str
    qualified_name: str
    file_path: str
    line_span: LineRange
    parent_id: str | None = None


class ImportRef(FrozenModel):
    """An import statement found in a source file."""

    module: str
    imported: str | None = None
    alias: str | None = None
    line: int
    confidence: Confidence
    provenance: str


class CallRef(FrozenModel):
    """A call site; unresolved calls are retained with ``resolved_callee_id=None``."""

    caller_id: str
    callee_name: str
    resolved_callee_id: str | None = None
    line: int
    confidence: Confidence
    provenance: str


class UnresolvedSymbol(FrozenModel):
    """An explicitly unresolved reference (never silently dropped)."""

    referencing_file: str
    name: str
    reason: str
    line: int | None = None


class ParseResult(FrozenModel):
    """Output of one language adapter for one file."""

    file_path: str
    language: str
    parser_version: str
    module_name: str | None = None
    symbols: tuple[SymbolRef, ...] = ()
    imports: tuple[ImportRef, ...] = ()
    calls: tuple[CallRef, ...] = ()
    unresolved: tuple[UnresolvedSymbol, ...] = ()
    inheritance: tuple[EvidenceRef, ...] = ()
    errors: tuple[Warning, ...] = ()
