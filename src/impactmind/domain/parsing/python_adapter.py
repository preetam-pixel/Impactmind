"""Python adapter built on the standard-library ``ast`` module."""

from __future__ import annotations

import ast

from impactmind.contracts.common import (
    Confidence,
    EvidenceRef,
    LineRange,
    RelationKind,
    Severity,
    SymbolKind,
    Warning,
)
from impactmind.contracts.symbols import (
    CallRef,
    ImportRef,
    ParseResult,
    SymbolRef,
    UnresolvedSymbol,
)
from impactmind.domain.parsing.base import (
    AdapterCapability,
    ParseContext,
    file_suffix,
    infer_module_name,
    qualified_name,
    resolve_call_target,
    symbol_id,
)

PYTHON_PARSER_VERSION = "python-ast-1.0"


def _dotted_name(node: ast.expr | None) -> str | None:
    """Render a Name/Attribute chain as a dotted string, or None if dynamic."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted_name(node.value)
        return f"{base}.{node.attr}" if base else None
    if isinstance(node, ast.Call):
        return _dotted_name(node.func)
    return None


def _span(node: ast.AST, total_lines: int) -> LineRange:
    """Inclusive span, extended to cover decorators and clamped to the file."""
    start = int(getattr(node, "lineno", 1))
    end = int(getattr(node, "end_lineno", None) or start)
    for decorator in getattr(node, "decorator_list", None) or ():
        start = min(start, int(getattr(decorator, "lineno", start)))
    start = max(1, start)
    return LineRange(start=start, end=max(start, min(end, total_lines)))


class _Collector(ast.NodeVisitor):
    """Collect symbols, imports, calls and inheritance from one Python module."""

    def __init__(self, module_name: str, file_path: str, total_lines: int) -> None:
        self.module_name = module_name
        self.file_path = file_path
        self.total_lines = total_lines
        self.module_symbol = SymbolRef(
            symbol_id=symbol_id(module_name, ""),
            kind=SymbolKind.MODULE,
            name=module_name.rsplit(".", 1)[-1],
            qualified_name=module_name,
            file_path=file_path,
            line_span=LineRange(start=1, end=max(1, total_lines)),
        )
        self.symbols: list[SymbolRef] = [self.module_symbol]
        self.imports: list[ImportRef] = []
        self.calls: list[CallRef] = []
        self.unresolved: list[UnresolvedSymbol] = []
        self.inheritance: list[EvidenceRef] = []
        self._scope: list[SymbolRef] = []
        self._call_names: list[tuple[CallRef, str]] = []
        self._base_candidates: list[tuple[str, str | None, int]] = []

    def _qual_path(self, name: str) -> str:
        return ".".join([symbol.name for symbol in self._scope] + [name])

    def _current_parent_id(self) -> str:
        return self._scope[-1].symbol_id if self._scope else self.module_symbol.symbol_id

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qual = self._qual_path(node.name)
        symbol = SymbolRef(
            symbol_id=symbol_id(self.module_name, qual),
            kind=SymbolKind.CLASS,
            name=node.name,
            qualified_name=qualified_name(self.module_name, qual),
            file_path=self.file_path,
            line_span=_span(node, self.total_lines),
            parent_id=self._current_parent_id(),
        )
        self.symbols.append(symbol)
        for base in node.bases:
            self._base_candidates.append(
                (symbol.symbol_id, _dotted_name(base), int(getattr(base, "lineno", node.lineno)))
            )
        self._scope.append(symbol)
        self.generic_visit(node)
        self._scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        parent = self._scope[-1] if self._scope else None
        kind = (
            SymbolKind.METHOD
            if parent is not None and parent.kind is SymbolKind.CLASS
            else SymbolKind.FUNCTION
        )
        qual = self._qual_path(node.name)
        symbol = SymbolRef(
            symbol_id=symbol_id(self.module_name, qual),
            kind=kind,
            name=node.name,
            qualified_name=qualified_name(self.module_name, qual),
            file_path=self.file_path,
            line_span=_span(node, self.total_lines),
            parent_id=self._current_parent_id(),
        )
        self.symbols.append(symbol)
        self._scope.append(symbol)
        self.generic_visit(node)
        self._scope.pop()

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(
                ImportRef(
                    module=alias.name,
                    imported=None,
                    alias=alias.asname,
                    line=node.lineno,
                    confidence=Confidence.CONFIRMED,
                    provenance="ast:Import",
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = ("." * node.level) + (node.module or "")
        for alias in node.names:
            if alias.name == "*":
                self.unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=self.file_path,
                        name="*",
                        reason="wildcard import",
                        line=node.lineno,
                    )
                )
            self.imports.append(
                ImportRef(
                    module=module,
                    imported=alias.name,
                    alias=alias.asname,
                    line=node.lineno,
                    confidence=Confidence.CONFIRMED,
                    provenance="ast:ImportFrom",
                )
            )

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted_name(node.func)
        if name is None:
            name = "<dynamic>"
            self.unresolved.append(
                UnresolvedSymbol(
                    referencing_file=self.file_path,
                    name=name,
                    reason="dynamic call expression",
                    line=node.lineno,
                )
            )
        call = CallRef(
            caller_id=self._current_parent_id(),
            callee_name=name,
            resolved_callee_id=None,
            line=node.lineno,
            confidence=Confidence.UNKNOWN,
            provenance="ast:Call",
        )
        self._call_names.append((call, name))
        self.generic_visit(node)

    def finalize(self) -> None:
        """Resolve deferred call and inheritance targets after all symbols exist."""
        all_symbols = tuple(self.symbols)
        class_names = {symbol.name for symbol in all_symbols if symbol.kind is SymbolKind.CLASS}
        for owner_id, base_name, line in self._base_candidates:
            if base_name is None:
                self.unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=self.file_path,
                        name="<base expression>",
                        reason="unresolvable base expression",
                        line=line,
                    )
                )
                continue
            confidence = (
                Confidence.CONFIRMED
                if base_name.rsplit(".", 1)[-1] in class_names
                else Confidence.INFERRED
            )
            self.inheritance.append(
                EvidenceRef(
                    source=owner_id,
                    target=base_name,
                    relation=RelationKind.INHERITS,
                    confidence=confidence,
                    provenance="ast:ClassDef.bases",
                    line=line,
                    snippet=base_name,
                )
            )

        for call, name in self._call_names:
            target, confidence = resolve_call_target(name, self.module_name, all_symbols)
            resolved = call.model_copy(
                update={"resolved_callee_id": target, "confidence": confidence}
            )
            self.calls.append(resolved)
            if target is None:
                self.unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=self.file_path,
                        name=name,
                        reason="call target not defined in this file",
                        line=call.line,
                    )
                )


class PythonAdapter:
    """Extract symbols from Python source using :mod:`ast`."""

    language = "python"
    extensions = (".py",)
    parser_version = PYTHON_PARSER_VERSION

    def supports(self, path: str) -> bool:
        return file_suffix(path) in self.extensions

    def is_available(self) -> bool:
        return True

    def capability(self) -> AdapterCapability:
        return AdapterCapability(
            language=self.language,
            parser_version=self.parser_version,
            available=True,
            extensions=self.extensions,
        )

    def parse(self, source: str, context: ParseContext) -> ParseResult:
        module_name = context.module_name or infer_module_name(context.file_path, self.language)
        total_lines = max(1, len(source.splitlines()))
        try:
            tree = ast.parse(source, filename=context.file_path)
        except (SyntaxError, ValueError) as exc:
            line = getattr(exc, "lineno", None)
            return ParseResult(
                file_path=context.file_path,
                language=self.language,
                parser_version=self.parser_version,
                module_name=module_name,
                errors=(
                    Warning(
                        code="SYNTAX_ERROR",
                        severity=Severity.ERROR,
                        message=str(getattr(exc, "msg", exc)),
                        component=context.file_path,
                        details={"line": line} if line else {},
                    ),
                ),
            )

        collector = _Collector(module_name, context.file_path, total_lines)
        collector.visit(tree)
        collector.finalize()
        return ParseResult(
            file_path=context.file_path,
            language=self.language,
            parser_version=self.parser_version,
            module_name=module_name,
            symbols=tuple(collector.symbols),
            imports=tuple(collector.imports),
            calls=tuple(collector.calls),
            unresolved=tuple(collector.unresolved),
            inheritance=tuple(collector.inheritance),
        )
