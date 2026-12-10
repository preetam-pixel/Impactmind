"""Adapter registry with Python parser support."""

from __future__ import annotations

from collections.abc import Sequence

from impactmind.contracts.symbols import ParseResult
from impactmind.core.errors import ParsingError
from impactmind.domain.parsing.base import (
    AdapterCapability,
    LanguageAdapter,
    ParseContext,
    file_suffix,
)
from impactmind.domain.parsing.python_adapter import PythonAdapter


def default_adapters() -> tuple[LanguageAdapter, ...]:
    """Construct the built-in adapters in deterministic order."""
    return (PythonAdapter(),)


class ParserRegistry:
    """Select an adapter by file extension and report what is actually available."""

    def __init__(self, adapters: Sequence[LanguageAdapter] | None = None) -> None:
        self._adapters: tuple[LanguageAdapter, ...] = (
            tuple(adapters) if adapters is not None else default_adapters()
        )

    def adapter_for(self, path: str) -> LanguageAdapter | None:
        """Return the first adapter supporting ``path``, or None."""
        return next((adapter for adapter in self._adapters if adapter.supports(path)), None)

    def supports(self, path: str) -> bool:
        """True when an adapter exists for the file's extension."""
        return self.adapter_for(path) is not None

    def languages(self) -> tuple[str, ...]:
        """Languages with a registered adapter, in registration order."""
        return tuple(dict.fromkeys(adapter.language for adapter in self._adapters))

    def capabilities(self) -> tuple[AdapterCapability, ...]:
        """Per-adapter availability, including grammar load failures."""
        return tuple(adapter.capability() for adapter in self._adapters)

    def parse(self, source: str, context: ParseContext) -> ParseResult:
        """Parse one file with its adapter, raising typed errors for unsupported input."""
        adapter = self.adapter_for(context.file_path)
        if adapter is None:
            raise ParsingError(
                "No parsing adapter supports this file",
                details={"file_path": context.file_path, "suffix": file_suffix(context.file_path)},
            )
        if not adapter.is_available():
            raise ParsingError(
                "Parsing adapter is not available",
                details={"file_path": context.file_path, "language": adapter.language},
            )
        return adapter.parse(source, context)
