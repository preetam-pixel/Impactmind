"""Shared contracts and helpers for all language adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from impactmind.contracts.common import Confidence, FrozenModel, SymbolKind
from impactmind.contracts.symbols import ParseResult, SymbolRef


class ParseContext(FrozenModel):
    """Inputs a language adapter needs beyond the raw source text."""

    file_path: str
    module_name: str | None = None


class AdapterCapability(FrozenModel):
    """Runtime capability of one adapter, including grammar-pack availability."""

    language: str
    parser_version: str
    available: bool
    extensions: tuple[str, ...]
    reason: str | None = None


class LanguageAdapter(Protocol):
    """Contract every language adapter must satisfy."""

    @property
    def language(self) -> str: ...

    @property
    def parser_version(self) -> str: ...

    @property
    def extensions(self) -> tuple[str, ...]: ...

    def supports(self, path: str) -> bool: ...

    def is_available(self) -> bool: ...

    def capability(self) -> AdapterCapability: ...

    def parse(self, source: str, context: ParseContext) -> ParseResult: ...


def file_suffix(path: str) -> str:
    """Lower-cased suffix of a repository-relative path."""
    return Path(path).suffix.lower()


def infer_module_name(file_path: str, language: str) -> str:
    """Best-effort dotted module name derived from a repository-relative path."""
    clean = file_path.replace("\\", "/").strip("/")
    parts = [part for part in clean.split("/") if part]
    if language == "python" and parts:
        parts[-1] = parts[-1].rsplit(".", 1)[0]
        if parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts) or clean.rsplit(".", 1)[0]
    return clean.rsplit("/", 1)[-1].rsplit(".", 1)[0]


def symbol_id(module_name: str, qual_path: str) -> str:
    """Stable identifier using the ``module:Class.method`` convention."""
    return f"{module_name}:{qual_path}" if qual_path else module_name


def qualified_name(module_name: str, qual_path: str) -> str:
    """Human-readable dotted qualified name."""
    return f"{module_name}.{qual_path}" if qual_path else module_name


def _callable_kinds() -> frozenset[SymbolKind]:
    return frozenset({SymbolKind.FUNCTION, SymbolKind.METHOD})


def resolve_call_target(
    name: str, module_name: str, symbols: tuple[SymbolRef, ...]
) -> tuple[str | None, Confidence]:
    """Resolve a call name against locally declared symbols.

    Resolution is deliberately conservative: an exact qualified match is confirmed,
    a unique simple-name match is inferred, and anything else stays unresolved so the
    caller can emit an explicit ``UnresolvedSymbol`` rather than dropping it.
    """
    if name == "<dynamic>":
        return None, Confidence.UNKNOWN

    callables = tuple(symbol for symbol in symbols if symbol.kind in _callable_kinds())
    by_qualified = {symbol.qualified_name: symbol.symbol_id for symbol in callables}
    by_class = {
        symbol.qualified_name: symbol.symbol_id
        for symbol in symbols
        if symbol.kind is SymbolKind.CLASS
    }
    for candidate in (name, f"{module_name}.{name}"):
        if candidate in by_qualified:
            return by_qualified[candidate], Confidence.CONFIRMED
        if candidate in by_class:
            return by_class[candidate], Confidence.CONFIRMED

    if "." in name:
        owner, member = name.rsplit(".", 1)
        for symbol in symbols:
            if symbol.kind is SymbolKind.CLASS and symbol.name == owner:
                target = by_qualified.get(f"{symbol.qualified_name}.{member}")
                if target is not None:
                    return target, Confidence.CONFIRMED

    simple = name.rsplit(".", 1)[-1]
    matches = tuple(symbol for symbol in callables if symbol.name == simple)
    if len(matches) == 1:
        return matches[0].symbol_id, Confidence.INFERRED
    return None, Confidence.UNKNOWN
