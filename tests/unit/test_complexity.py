"""Tests for the optional Python cyclomatic-complexity helper."""

from __future__ import annotations

from fixtures.feature_fixtures import symbol
from impactmind.contracts.common import SymbolKind
from impactmind.domain.features.complexity import average_complexity, python_cyclomatic_complexity


def test_simple_function_has_complexity_one() -> None:
    assert python_cyclomatic_complexity("def f():\n    return 1\n") == {"f": 1.0}


def test_branch_adds_decision_point() -> None:
    result = python_cyclomatic_complexity(
        "def f(x):\n    if x:\n        return 1\n    return 0\n"
    )
    assert result["f"] == 2.0


def test_loops_excepts_and_boolean_operators_increase_complexity() -> None:
    result = python_cyclomatic_complexity(
        "def f(items):\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        if item and item > 0:\n"
        "            total += item\n"
        "    try:\n"
        "        return total\n"
        "    except ValueError:\n"
        "        return 0\n"
    )
    # base 1 + for 1 + if 1 + `and` 1 + except 1 = 5
    assert result["f"] == 5.0


def test_comprehension_with_filter_adds_complexity() -> None:
    result = python_cyclomatic_complexity(
        "def f(items):\n    return [x for x in items if x > 0 if x < 10]\n"
    )
    # base 1 + comprehension 1 + two `if` filters 2 = 4
    assert result["f"] == 4.0


def test_nested_function_is_counted_separately_not_in_parent() -> None:
    result = python_cyclomatic_complexity(
        "def outer(x):\n"
        "    if x:\n"
        "        pass\n"
        "    def inner(y):\n"
        "        if y:\n"
        "            pass\n"
        "    return inner\n"
    )
    assert result["outer"] == 2.0
    assert result["outer.inner"] == 2.0


def test_class_complexity_is_average_of_methods() -> None:
    result = python_cyclomatic_complexity(
        "class C:\n"
        "    def a(self):\n"
        "        return 1\n"
        "    def b(self, x):\n"
        "        if x:\n"
        "            return 2\n"
        "        return 0\n"
    )
    # a = 1, b = 2 -> average 1.5
    assert result["C"] == 1.5
    assert result["C.a"] == 1.0
    assert result["C.b"] == 2.0


def test_empty_class_has_complexity_one() -> None:
    result = python_cyclomatic_complexity("class Empty:\n    pass\n")
    assert result["Empty"] == 1.0


def test_syntax_error_returns_empty_mapping() -> None:
    assert python_cyclomatic_complexity("def broken(:\n") == {}


def test_average_complexity_uses_symbol_qualified_names() -> None:
    symbols = (
        symbol("a.run", SymbolKind.FUNCTION),
        symbol("a.Service.go", SymbolKind.METHOD),
        symbol("a.Service", SymbolKind.CLASS),
    )
    measurements = {"a.run": 4.0, "a.Service.go": 6.0, "a.Service": 3.0}
    callable_kinds = frozenset({SymbolKind.FUNCTION, SymbolKind.METHOD})
    assert average_complexity(measurements, symbols, callable_kinds) == 5.0
    assert average_complexity(measurements, symbols, frozenset({SymbolKind.CLASS})) == 3.0


def test_average_complexity_falls_back_to_short_names() -> None:
    symbols = (symbol("a.run", SymbolKind.FUNCTION),)
    assert average_complexity({"run": 7.0}, symbols, frozenset({SymbolKind.FUNCTION})) == 7.0


def test_average_complexity_returns_none_when_no_match() -> None:
    symbols = (symbol("a.run", SymbolKind.FUNCTION),)
    assert average_complexity({}, symbols, frozenset({SymbolKind.FUNCTION})) is None
    assert average_complexity({"other": 2.0}, (), frozenset({SymbolKind.FUNCTION})) is None
