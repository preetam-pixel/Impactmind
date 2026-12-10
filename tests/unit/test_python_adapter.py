"""Python adapter tests against a manually verified source fixture."""

from __future__ import annotations

from fixtures.parsing_fixtures import (
    PYTHON_EXPECTED_SYMBOLS,
    PYTHON_SOURCE,
    PYTHON_SYNTAX_ERROR,
)
from impactmind.contracts.common import Confidence, RelationKind, Severity, SymbolKind
from impactmind.contracts.symbols import ParseResult
from impactmind.domain.parsing.base import ParseContext
from impactmind.domain.parsing.python_adapter import PythonAdapter


def _parse(source: str = PYTHON_SOURCE, path: str = "demo.py") -> ParseResult:
    return PythonAdapter().parse(source, ParseContext(file_path=path))


def test_python_symbol_set_matches_fixture() -> None:
    result = _parse()
    assert {symbol.qualified_name for symbol in result.symbols} == PYTHON_EXPECTED_SYMBOLS
    assert result.module_name == "demo"
    assert result.language == "python"
    assert result.errors == ()


def test_module_and_nested_definition_spans_and_parents() -> None:
    result = _parse()
    by_name = {symbol.qualified_name: symbol for symbol in result.symbols}

    module = by_name["demo"]
    assert module.kind is SymbolKind.MODULE
    assert module.parent_id is None
    assert (module.line_span.start, module.line_span.end) == (1, 26)

    base = by_name["demo.Base"]
    assert base.kind is SymbolKind.CLASS
    assert base.parent_id == "demo"
    assert (base.line_span.start, base.line_span.end) == (10, 14)

    setup = by_name["demo.Base.setup"]
    assert setup.kind is SymbolKind.METHOD
    assert setup.parent_id == "demo:Base"

    service = by_name["demo.Service"]
    assert service.kind is SymbolKind.CLASS
    assert service.parent_id == "demo"

    run = by_name["demo.Service.run"]
    assert run.kind is SymbolKind.METHOD
    assert run.parent_id == "demo:Service"

    inner = by_name["demo.Service.run.inner"]
    assert inner.kind is SymbolKind.FUNCTION
    assert inner.parent_id == "demo:Service.run"
    assert (inner.line_span.start, inner.line_span.end) == (19, 20)


def test_python_imports_include_alias_relative_and_wildcard() -> None:
    result = _parse()
    imports = {(item.module, item.imported, item.alias) for item in result.imports}
    assert ("os", None, None) in imports
    assert ("collections", "defaultdict", "dd") in imports
    assert (".", "helpers", None) in imports
    assert (".helpers", "*", None) in imports
    assert all(item.confidence is Confidence.CONFIRMED for item in result.imports)
    assert any(item.reason == "wildcard import" for item in result.unresolved)


def test_python_calls_resolve_locally_and_keep_external_calls_explicit() -> None:
    result = _parse()
    by_callee = {call.callee_name: call for call in result.calls}
    assert by_callee["helper"].resolved_callee_id == "demo:helper"
    assert by_callee["helper"].confidence is Confidence.CONFIRMED
    assert by_callee["inner"].resolved_callee_id == "demo:Service.run.inner"
    assert by_callee["os.getcwd"].resolved_callee_id is None
    assert by_callee["os.getcwd"].confidence is Confidence.UNKNOWN
    assert any(item.name == "os.getcwd" for item in result.unresolved)
    assert all(call.caller_id for call in result.calls)


def test_python_inheritance_is_confirmed_for_local_base() -> None:
    result = _parse()
    assert len(result.inheritance) == 1
    edge = result.inheritance[0]
    assert edge.source == "demo:Service"
    assert edge.target == "Base"
    assert edge.relation is RelationKind.INHERITS
    assert edge.confidence is Confidence.CONFIRMED
    assert edge.line == 17


def test_python_syntax_error_is_reported_without_raising() -> None:
    result = _parse(PYTHON_SYNTAX_ERROR)
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.code == "SYNTAX_ERROR"
    assert error.severity is Severity.ERROR
    assert error.component == "demo.py"
    assert result.symbols == ()
    assert result.calls == ()


def test_python_module_name_inference_and_capability() -> None:
    adapter = PythonAdapter()
    assert adapter.supports("pkg/mod.py")
    assert not adapter.supports("Main.java")
    assert adapter.is_available()
    capability = adapter.capability()
    assert capability.language == "python"
    assert capability.available is True
    assert capability.extensions == (".py",)

    init = adapter.parse("x = 1\n", ParseContext(file_path="pkg/__init__.py"))
    assert init.module_name == "pkg"
    explicit = adapter.parse("x = 1\n", ParseContext(file_path="pkg/mod.py", module_name="custom"))
    assert explicit.module_name == "custom"
