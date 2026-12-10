"""Build a typed dependency graph from parser output contracts."""

from __future__ import annotations

from collections.abc import Sequence

from impactmind.contracts.common import Confidence, RelationKind, SymbolKind
from impactmind.contracts.graph import GraphEdge, GraphNode
from impactmind.contracts.symbols import ImportRef, ParseResult, SymbolRef, UnresolvedSymbol
from impactmind.core.errors import GraphError
from impactmind.domain.graph.graph import DiGraph


def file_node_id(path: str) -> str:
    """Stable node id for a file-level vertex."""
    return f"file:{path}"


def _basename(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def _normalise_module(name: str) -> str:
    return name.strip().lstrip(".")


class GraphBuilder:
    """Translate every symbol, import, call and inheritance record into edges.

    Unresolvable references are recorded on the graph as explicit
    ``UnresolvedSymbol`` entries — no edge is invented to satisfy a missing
    target. Cross-file symbol resolution is intentionally conservative: a
    module or class is only connected when a unique matching node exists.
    """

    def __init__(self, max_nodes: int | None = None) -> None:
        self._max_nodes = max_nodes

    def build(self, results: Sequence[ParseResult]) -> DiGraph:
        """Build a deterministic graph from parse results (sorted by file path)."""
        graph = DiGraph(max_nodes=self._max_nodes)
        ordered = tuple(sorted(results, key=lambda result: result.file_path))
        module_index = self._module_index(ordered)
        unresolved: list[UnresolvedSymbol] = []

        for result in ordered:
            self._add_nodes(graph, result)

        for result in ordered:
            unresolved.extend(self._add_defines(graph, result))
            unresolved.extend(self._add_imports(graph, result, module_index))
            unresolved.extend(self._add_calls(graph, result))
            unresolved.extend(self._add_inheritance(graph, result))

        graph.set_unresolved(unresolved)
        return graph

    def _module_index(self, results: Sequence[ParseResult]) -> dict[str, str]:
        index: dict[str, str] = {}
        for result in results:
            if not result.module_name:
                continue
            module_symbol = next(
                (symbol for symbol in result.symbols if symbol.kind is SymbolKind.MODULE), None
            )
            if module_symbol is None:
                continue
            index[_normalise_module(result.module_name)] = module_symbol.symbol_id
        return index

    def _add_nodes(self, graph: DiGraph, result: ParseResult) -> None:
        file_id = file_node_id(result.file_path)
        if not graph.has_node(file_id):
            graph.add_node(
                GraphNode(
                    node_id=file_id,
                    kind=SymbolKind.FILE,
                    label=_basename(result.file_path),
                    file_path=result.file_path,
                    attributes={"language": result.language},
                )
            )
        for symbol in result.symbols:
            # Python files with @overload, conditional if/else defs, or matching module
            # names across packages can emit the same symbol_id more than once.
            if graph.has_node(symbol.symbol_id):
                continue
            graph.add_node(
                GraphNode(
                    node_id=symbol.symbol_id,
                    kind=symbol.kind,
                    label=symbol.qualified_name,
                    file_path=symbol.file_path,
                    attributes=self._symbol_attributes(symbol),
                )
            )

    @staticmethod
    def _symbol_attributes(symbol: SymbolRef) -> dict[str, object]:
        return {
            "name": symbol.name,
            "qualified_name": symbol.qualified_name,
            "parent_id": symbol.parent_id,
            "start_line": symbol.line_span.start,
            "end_line": symbol.line_span.end,
        }

    def _add_defines(self, graph: DiGraph, result: ParseResult) -> list[UnresolvedSymbol]:
        unresolved: list[UnresolvedSymbol] = []
        module_symbol = next(
            (symbol for symbol in result.symbols if symbol.kind is SymbolKind.MODULE), None
        )
        if module_symbol is not None:
            graph.add_edge(
                GraphEdge(
                    source=file_node_id(result.file_path),
                    target=module_symbol.symbol_id,
                    relation=RelationKind.DEFINES,
                    confidence=Confidence.CONFIRMED,
                    provenance="parser:file-defines-module",
                )
            )
        for symbol in result.symbols:
            if symbol.parent_id is None or symbol.parent_id == symbol.symbol_id:
                continue
            if not graph.has_node(symbol.parent_id):
                unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=result.file_path,
                        name=symbol.parent_id,
                        reason="symbol parent not present in graph",
                        line=symbol.line_span.start,
                    )
                )
                continue
            graph.add_edge(
                GraphEdge(
                    source=symbol.parent_id,
                    target=symbol.symbol_id,
                    relation=RelationKind.DEFINES,
                    confidence=Confidence.CONFIRMED,
                    provenance="parser:symbol-parent",
                )
            )
        return unresolved

    def _add_imports(
        self,
        graph: DiGraph,
        result: ParseResult,
        module_index: dict[str, str],
    ) -> list[UnresolvedSymbol]:
        unresolved: list[UnresolvedSymbol] = []
        module_symbol = next(
            (symbol for symbol in result.symbols if symbol.kind is SymbolKind.MODULE), None
        )
        source = module_symbol.symbol_id if module_symbol else file_node_id(result.file_path)
        for imported in result.imports:
            target = self._resolve_module(imported, module_index)
            if target is None and _normalise_module(imported.module) == "" and imported.imported:
                target = self._resolve_module(ImportRef(
                    module=imported.imported,
                    imported=None,
                    alias=None,
                    line=imported.line,
                    confidence=imported.confidence,
                    provenance=imported.provenance,
                ), module_index)
            if target is None:
                unresolved.append(self._import_unresolved(result.file_path, imported))
                continue
            if target != source:
                graph.add_edge(self._import_edge(source, target, imported))
            if imported.imported and imported.imported != "*":
                symbol_target = self._resolve_symbol(graph, target, imported.imported)
                if symbol_target is not None and symbol_target != source:
                    graph.add_edge(
                        GraphEdge(
                            source=source,
                            target=symbol_target,
                            relation=RelationKind.REFERENCES,
                            confidence=imported.confidence,
                            provenance=f"{imported.provenance}:symbol",
                        )
                    )
                elif symbol_target is None:
                    unresolved.append(
                        UnresolvedSymbol(
                            referencing_file=result.file_path,
                            name=f"{imported.module}.{imported.imported}",
                            reason="imported symbol not found in resolved module",
                            line=imported.line,
                        )
                    )
        return unresolved

    @staticmethod
    def _import_edge(source: str, target: str, imported: ImportRef) -> GraphEdge:
        return GraphEdge(
            source=source,
            target=target,
            relation=RelationKind.IMPORTS,
            confidence=imported.confidence,
            provenance=imported.provenance,
        )

    @staticmethod
    def _import_unresolved(file_path: str, imported: ImportRef) -> UnresolvedSymbol:
        name = imported.module
        if imported.imported and imported.imported != "*":
            name = f"{name}.{imported.imported}"
        return UnresolvedSymbol(
            referencing_file=file_path,
            name=name,
            reason="external or unknown module",
            line=imported.line,
        )

    def _resolve_module(
        self, imported: ImportRef, module_index: dict[str, str]
    ) -> str | None:
        name = _normalise_module(imported.module)
        if name in module_index:
            return module_index[name]
        parts = name.split(".")
        for start in range(len(parts)):
            suffix = ".".join(parts[start:])
            if suffix in module_index:
                return module_index[suffix]
        if parts:
            candidates = [
                node_id
                for module, node_id in module_index.items()
                if module.split(".")[-1] == parts[-1]
            ]
            if len(candidates) == 1:
                return candidates[0]
        return None

    @staticmethod
    def _resolve_symbol(graph: DiGraph, module_node_id: str, name: str) -> str | None:
        module_file = graph.node(module_node_id)
        if module_file is None:
            return None
        candidates = [
            node
            for node in graph.nodes()
            if node.file_path == module_file.file_path
            and node.kind is not SymbolKind.FILE
            and (node.attributes.get("name") == name or node.label.rsplit(".", 1)[-1] == name)
        ]
        if len(candidates) == 1:
            return candidates[0].node_id
        return None

    def _add_calls(self, graph: DiGraph, result: ParseResult) -> list[UnresolvedSymbol]:
        unresolved: list[UnresolvedSymbol] = []
        for call in result.calls:
            if call.resolved_callee_id is None:
                unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=result.file_path,
                        name=call.callee_name,
                        reason="call target not resolved by parser",
                        line=call.line,
                    )
                )
                continue
            if not graph.has_node(call.resolved_callee_id):
                unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=result.file_path,
                        name=call.callee_name,
                        reason="resolved call target missing from graph",
                        line=call.line,
                    )
                )
                continue
            if not graph.has_node(call.caller_id):
                unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=result.file_path,
                        name=call.caller_id,
                        reason="caller not present in graph",
                        line=call.line,
                    )
                )
                continue
            graph.add_edge(
                GraphEdge(
                    source=call.caller_id,
                    target=call.resolved_callee_id,
                    relation=RelationKind.CALLS,
                    confidence=call.confidence,
                    provenance=call.provenance,
                )
            )
        return unresolved

    def _add_inheritance(self, graph: DiGraph, result: ParseResult) -> list[UnresolvedSymbol]:
        unresolved: list[UnresolvedSymbol] = []
        for evidence in result.inheritance:
            target = self._resolve_inheritance_target(graph, evidence.target)
            if target is None:
                unresolved.append(
                    UnresolvedSymbol(
                        referencing_file=result.file_path,
                        name=evidence.target,
                        reason="inheritance target not found in graph",
                        line=evidence.line,
                    )
                )
                continue
            if not graph.has_node(evidence.source):
                raise GraphError(
                    "Inheritance source is not a graph node",
                    details={"node_id": evidence.source},
                )
            graph.add_edge(
                GraphEdge(
                    source=evidence.source,
                    target=target,
                    relation=evidence.relation,
                    confidence=evidence.confidence,
                    provenance=evidence.provenance,
                )
            )
        return unresolved

    @staticmethod
    def _resolve_inheritance_target(graph: DiGraph, name: str) -> str | None:
        if graph.has_node(name):
            return name
        class_nodes = [
            node for node in graph.nodes() if node.kind is SymbolKind.CLASS
        ]
        by_name = [node for node in class_nodes if node.label.rsplit(".", 1)[-1] == name]
        if len(by_name) == 1:
            return by_name[0].node_id
        by_suffix = [node for node in class_nodes if node.label.endswith(f".{name}")]
        if len(by_suffix) == 1:
            return by_suffix[0].node_id
        return None
