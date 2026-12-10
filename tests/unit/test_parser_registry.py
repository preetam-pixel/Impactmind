"""Registry and service tests: routing, capability reporting and typed failures."""

from __future__ import annotations

import pytest

from fixtures.parsing_fixtures import PYTHON_SOURCE
from impactmind.core.errors import ParsingError
from impactmind.domain.parsing.base import ParseContext
from impactmind.domain.parsing.python_adapter import PythonAdapter
from impactmind.domain.parsing.registry import ParserRegistry
from impactmind.domain.parsing.service import ParsingService


def test_registry_routes_extensions_to_adapters() -> None:
    registry = ParserRegistry()
    assert isinstance(registry.adapter_for("mod.py"), PythonAdapter)
    assert registry.adapter_for("notes.txt") is None
    assert registry.supports("mod.py") is True
    assert registry.supports("notes.txt") is False
    assert registry.languages() == ("python",)


def test_registry_reports_available_python_capability() -> None:
    capabilities = ParserRegistry().capabilities()
    assert len(capabilities) == 1
    assert capabilities[0].language == "python"
    assert capabilities[0].available is True


def test_registry_rejects_unsupported_extension_with_typed_error() -> None:
    with pytest.raises(ParsingError) as exc:
        ParserRegistry().parse("x = 1", ParseContext(file_path="notes.txt"))
    assert exc.value.code == "PARSING_ERROR"
    assert exc.value.details["suffix"] == ".txt"


def test_registry_rejects_unavailable_adapter_with_typed_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(PythonAdapter, "is_available", lambda self: False)
    with pytest.raises(ParsingError) as exc:
        ParserRegistry().parse(PYTHON_SOURCE, ParseContext(file_path="mod.py"))
    assert exc.value.details["language"] == "python"


def test_service_parses_multiple_files_in_sorted_order() -> None:
    service = ParsingService()
    results = service.parse_files({"b.py": PYTHON_SOURCE, "a.py": "x = 1\n"})
    assert [result.file_path for result in results] == ["a.py", "b.py"]
    assert [result.language for result in results] == ["python", "python"]


def test_service_exposes_support_and_capabilities() -> None:
    service = ParsingService()
    assert service.supports("mod.py") is True
    assert service.supports("Main.java") is False
    assert len(service.capabilities()) == 1
    result = service.parse_file("mod.py", "x = 1\n", module_name="explicit")
    assert result.module_name == "explicit"
