"""Parsing domain entry point used by orchestration."""

from __future__ import annotations

from collections.abc import Mapping

from impactmind.contracts.symbols import ParseResult
from impactmind.domain.parsing.base import AdapterCapability, ParseContext
from impactmind.domain.parsing.registry import ParserRegistry


class ParsingService:
    """Parse source files into typed, evidence-carrying symbol results."""

    def __init__(self, registry: ParserRegistry | None = None) -> None:
        self._registry = registry if registry is not None else ParserRegistry()

    def supports(self, file_path: str) -> bool:
        """Whether an adapter exists for ``file_path``."""
        return self._registry.supports(file_path)

    def capabilities(self) -> tuple[AdapterCapability, ...]:
        """Runtime capability of every registered adapter."""
        return self._registry.capabilities()

    def parse_file(
        self, file_path: str, source: str, *, module_name: str | None = None
    ) -> ParseResult:
        """Parse a single source file."""
        return self._registry.parse(
            source, ParseContext(file_path=file_path, module_name=module_name)
        )

    def parse_files(self, sources: Mapping[str, str]) -> tuple[ParseResult, ...]:
        """Parse several files in deterministic path order.

        Callers that want to ignore unsupported or unavailable files should filter
        with :meth:`supports` first; unsupported input raises a typed ``ParsingError``
        rather than being silently dropped.
        """
        return tuple(
            self.parse_file(path, sources[path], module_name=None) for path in sorted(sources)
        )
