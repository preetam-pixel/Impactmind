"""Known dependency fixtures built from typed parse-result contracts."""

from __future__ import annotations

from impactmind.contracts.common import Confidence, EvidenceRef, LineRange, RelationKind, SymbolKind
from impactmind.contracts.graph import GraphEdge, GraphNode
from impactmind.contracts.symbols import CallRef, ImportRef, ParseResult, SymbolRef
from impactmind.domain.graph.graph import DiGraph


def sym(
    module: str,
    qual: str,
    kind: SymbolKind,
    path: str,
    *,
    parent: str | None = None,
    line: int = 1,
) -> SymbolRef:
    """Build a symbol whose id follows the ``module:Class.method`` convention."""
    symbol_id = f"{module}:{qual}" if qual else module
    return SymbolRef(
        symbol_id=symbol_id,
        kind=kind,
        name=qual.rsplit(".", 1)[-1],
        qualified_name=f"{module}.{qual}" if qual else module,
        file_path=path,
        line_span=LineRange(start=line, end=line + 2),
        parent_id=parent,
    )


def call(
    caller: str, name: str, target: str | None, confidence: Confidence, line: int = 1
) -> CallRef:
    return CallRef(
        caller_id=caller,
        callee_name=name,
        resolved_callee_id=target,
        line=line,
        confidence=confidence,
        provenance="fixture:call",
    )


def imported(module: str, name: str | None = None) -> ImportRef:
    return ImportRef(
        module=module,
        imported=name,
        alias=None,
        line=1,
        confidence=Confidence.CONFIRMED,
        provenance="fixture:import",
    )


def known_parse_results() -> tuple[ParseResult, ...]:
    """Three-file graph: cli -> app -> core, with a core.handler -> app.Service.run call."""
    app_module = sym("app", "", SymbolKind.MODULE, "app.py")
    app_service = sym("app", "Service", SymbolKind.CLASS, "app.py", parent="app", line=3)
    app_run = sym(
        "app", "Service.run", SymbolKind.METHOD, "app.py", parent="app:Service", line=5
    )
    app_main = sym("app", "main", SymbolKind.FUNCTION, "app.py", parent="app", line=9)
    core_module = sym("core", "", SymbolKind.MODULE, "core.py")
    core_base = sym("core", "Base", SymbolKind.CLASS, "core.py", parent="core", line=2)
    core_handler = sym("core", "handler", SymbolKind.FUNCTION, "core.py", parent="core", line=6)
    cli_module = sym("cli", "", SymbolKind.MODULE, "cli.py")
    cli_start = sym("cli", "start", SymbolKind.FUNCTION, "cli.py", parent="cli", line=2)

    return (
        ParseResult(
            file_path="app.py",
            language="python",
            parser_version="fixture",
            module_name="app",
            symbols=(app_module, app_service, app_run, app_main),
            imports=(imported("core", "handler"),),
            calls=(
                call("app:main", "Service.run", "app:Service.run", Confidence.CONFIRMED),
                call("app:Service.run", "handler", "core:handler", Confidence.INFERRED),
            ),
            inheritance=(
                EvidenceRef(
                    source="app:Service",
                    target="Base",
                    relation=RelationKind.INHERITS,
                    confidence=Confidence.INFERRED,
                    provenance="fixture:inherits",
                    line=4,
                ),
            ),
        ),
        ParseResult(
            file_path="core.py",
            language="python",
            parser_version="fixture",
            module_name="core",
            symbols=(core_module, core_base, core_handler),
            imports=(imported("os"),),
            calls=(call("core:handler", "Base", "core:Base", Confidence.CONFIRMED),),
        ),
        ParseResult(
            file_path="cli.py",
            language="python",
            parser_version="fixture",
            module_name="cli",
            symbols=(cli_module, cli_start),
            imports=(imported("app"),),
            calls=(call("cli:start", "main", "app:main", Confidence.CONFIRMED),),
        ),
    )


def node(node_id: str, *, kind: SymbolKind = SymbolKind.FUNCTION, path: str = "x.py") -> GraphNode:
    return GraphNode(node_id=node_id, kind=kind, label=node_id, file_path=path)


def edge(
    source: str,
    target: str,
    *,
    relation: RelationKind = RelationKind.CALLS,
    confidence: Confidence = Confidence.CONFIRMED,
    provenance: str = "fixture",
) -> GraphEdge:
    return GraphEdge(
        source=source,
        target=target,
        relation=relation,
        confidence=confidence,
        provenance=provenance,
    )


def small_graph() -> DiGraph:
    """A -> B -> C (calls), plus D -> D (self-loop)."""
    graph = DiGraph()
    for name in ("A", "B", "C", "D"):
        graph.add_node(node(name))
    graph.add_edge(edge("A", "B"))
    graph.add_edge(edge("B", "C"))
    graph.add_edge(edge("D", "D", relation=RelationKind.DEFINES))
    return graph
