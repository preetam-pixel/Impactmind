"""Optional cyclomatic-complexity measurement for Python source."""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping

from impactmind.contracts.common import SymbolKind
from impactmind.contracts.symbols import SymbolRef

_DECISION_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.IfExp,
    ast.Assert,
    ast.match_case,
)


def _local_children(node: ast.AST) -> Iterator[ast.AST]:
    """Yield descendants without crossing into nested functions/classes."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield child
        yield from _local_children(child)


def _complexity(node: ast.AST) -> int:
    score = 1
    for child in _local_children(node):
        if isinstance(child, _DECISION_NODES):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            score += 1 + len(child.ifs)
    return score


def python_cyclomatic_complexity(source: str) -> dict[str, float]:
    """Map qualified class/function names to cyclomatic complexity.

    Syntax-invalid source yields an empty mapping; the caller then reports the
    feature as unavailable rather than substituting a fabricated value.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}

    result: dict[str, float] = {}

    def visit(node: ast.AST, scope: tuple[str, ...]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = ".".join((*scope, child.name))
                if isinstance(child, ast.ClassDef):
                    methods = [
                        item
                        for item in child.body
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    ]
                    result[name] = (
                        sum(_complexity(method) for method in methods) / len(methods)
                        if methods
                        else 1.0
                    )
                else:
                    result[name] = float(_complexity(child))
                visit(child, (*scope, child.name))
            else:
                visit(child, scope)

    visit(tree, ())
    return result


def average_complexity(
    measurements: Mapping[str, float],
    symbols: tuple[SymbolRef, ...],
    kinds: frozenset[SymbolKind],
) -> float | None:
    """Average measurements for symbols of the requested kinds, or None."""
    targets = {
        symbol.qualified_name
        for symbol in symbols
        if symbol.kind in kinds
    }
    short_targets = {name.rsplit(".", 1)[-1] for name in targets}
    values = [
        value
        for key, value in measurements.items()
        if key in targets or key.rsplit(".", 1)[-1] in short_targets
    ]
    if not values:
        return None
    return sum(values) / len(values)
