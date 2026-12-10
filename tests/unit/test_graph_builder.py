"""Graph construction tests from typed parse results and real parser output."""

from __future__ import annotations

import pytest

from fixtures.graph_fixtures import call, imported, known_parse_results, sym
from impactmind.contracts.common import Confidence, EvidenceRef, RelationKind, SymbolKind
from impactmind.contracts.symbols import ParseResult
from impactmind.core.errors import ResourceLimitError
from impactmind.domain.graph.builder import GraphBuilder, file_node_id
from impactmind.domain.parsing.service import ParsingService


def test_builder_creates_file_and_symbol_nodes() -> None:
    graph = GraphBuilder().build(known_parse_results())
    assert len(graph) == 12
    by_id = {item.node_id: item for item in graph.nodes()}
    assert by_id[file_node_id("app.py")].kind is SymbolKind.FILE
    assert by_id["app"].kind is SymbolKind.MODULE
    assert by_id["app:Service"].kind is SymbolKind.CLASS
    assert by_id["app:Service.run"].kind is SymbolKind.METHOD
    assert by_id["app:main"].kind is SymbolKind.FUNCTION
    assert by_id["app:Service.run"].attributes["name"] == "run"
    assert by_id["app:Service.run"].file_path == "app.py"


def test_builder_emits_every_edge_relation() -> None:
    graph = GraphBuilder().build(known_parse_results())
    triples = {(item.source, item.target, item.relation) for item in graph.edges()}
    assert ("file:app.py", "app", RelationKind.DEFINES) in triples
    assert ("app", "app:Service", RelationKind.DEFINES) in triples
    assert ("app", "core", RelationKind.IMPORTS) in triples
    assert ("app", "core:handler", RelationKind.REFERENCES) in triples
    assert ("app:Service", "core:Base", RelationKind.INHERITS) in triples
    assert ("app:main", "app:Service.run", RelationKind.CALLS) in triples
    assert ("cli", "app", RelationKind.IMPORTS) in triples
    assert ("cli:start", "app:main", RelationKind.CALLS) in triples
    assert {item.relation for item in graph.edges()} == {
        RelationKind.DEFINES,
        RelationKind.IMPORTS,
        RelationKind.REFERENCES,
        RelationKind.INHERITS,
        RelationKind.CALLS,
    }


def test_builder_preserves_confidence_and_provenance() -> None:
    graph = GraphBuilder().build(known_parse_results())
    edges = {(item.source, item.target): item for item in graph.edges()}
    assert edges[("app:Service.run", "core:handler")].confidence is Confidence.INFERRED
    assert edges[("app:Service.run", "core:handler")].provenance == "fixture:call"
    assert edges[("app:Service", "core:Base")].confidence is Confidence.INFERRED
    assert edges[("app", "core")].confidence is Confidence.CONFIRMED
    assert edges[("app", "core")].provenance == "fixture:import"


def test_external_import_is_unresolved_not_fabricated() -> None:
    graph = GraphBuilder().build(known_parse_results())
    assert [(item.referencing_file, item.name) for item in graph.unresolved] == [
        ("core.py", "os")
    ]
    assert graph.unresolved[0].reason == "external or unknown module"
    assert all(item.target != "os" for item in graph.edges())


def test_builder_output_is_deterministic() -> None:
    first = GraphBuilder().build(known_parse_results())
    second = GraphBuilder().build(tuple(reversed(known_parse_results())))
    assert first.snapshot() == second.snapshot()
    assert first.unresolved == second.unresolved


def test_builder_enforces_node_cap() -> None:
    with pytest.raises(ResourceLimitError) as exc:
        GraphBuilder(max_nodes=2).build(known_parse_results())
    assert exc.value.details["limit"] == 2


def test_builder_handles_empty_input() -> None:
    graph = GraphBuilder().build(())
    assert len(graph) == 0
    assert graph.snapshot().edges == ()
    assert graph.unresolved == ()


def test_relative_import_falls_back_to_imported_module_name() -> None:
    core = ParseResult(
        file_path="core.py",
        language="python",
        parser_version="fixture",
        module_name="core",
        symbols=(sym("core", "", SymbolKind.MODULE, "core.py"),),
    )
    app = ParseResult(
        file_path="app.py",
        language="python",
        parser_version="fixture",
        module_name="app",
        symbols=(sym("app", "", SymbolKind.MODULE, "app.py"),),
        imports=(imported(".", "core"),),
    )
    graph = GraphBuilder().build((app, core))
    assert ("app", "core", RelationKind.IMPORTS) in {
        (item.source, item.target, item.relation) for item in graph.edges()
    }
    assert graph.unresolved == ()


def test_imported_symbol_not_found_is_reported() -> None:
    core = ParseResult(
        file_path="core.py",
        language="python",
        parser_version="fixture",
        module_name="core",
        symbols=(sym("core", "", SymbolKind.MODULE, "core.py"),),
    )
    app = ParseResult(
        file_path="app.py",
        language="python",
        parser_version="fixture",
        module_name="app",
        symbols=(sym("app", "", SymbolKind.MODULE, "app.py"),),
        imports=(imported("core", "Missing"),),
    )
    unresolved = GraphBuilder().build((app, core)).unresolved
    assert [(item.name, item.reason) for item in unresolved] == [
        ("core.Missing", "imported symbol not found in resolved module")
    ]


def test_unresolvable_calls_are_recorded_not_fabricated() -> None:
    module = sym("x", "", SymbolKind.MODULE, "x.py")
    function = sym("x", "f", SymbolKind.FUNCTION, "x.py", parent="x")
    result = ParseResult(
        file_path="x.py",
        language="python",
        parser_version="fixture",
        module_name="x",
        symbols=(module, function),
        calls=(
            call("x", "dynamic", None, Confidence.UNKNOWN),
            call("x", "ghost", "ghost:fn", Confidence.INFERRED),
            call("ghost:caller", "f", "x:f", Confidence.CONFIRMED),
        ),
    )
    unresolved = GraphBuilder().build((result,)).unresolved
    assert [item.reason for item in unresolved] == [
        "call target not resolved by parser",
        "resolved call target missing from graph",
        "caller not present in graph",
    ]
    assert all(item.name for item in unresolved)


def test_unresolved_inheritance_and_parent_are_recorded() -> None:
    module = sym("x", "", SymbolKind.MODULE, "x.py")
    orphan = sym("x", "f", SymbolKind.FUNCTION, "x.py", parent="ghost:parent")
    result = ParseResult(
        file_path="x.py",
        language="python",
        parser_version="fixture",
        module_name="x",
        symbols=(module, orphan),
        inheritance=(
            EvidenceRef(
                source="x:f",
                target="Ghost",
                relation=RelationKind.INHERITS,
                confidence=Confidence.INFERRED,
                provenance="fixture:inherits",
            ),
        ),
    )
    unresolved = GraphBuilder().build((result,)).unresolved
    assert [item.reason for item in unresolved] == [
        "inheritance target not found in graph",
        "symbol parent not present in graph",
    ]


def test_real_parser_output_is_accepted_without_sibling_imports() -> None:
    service = ParsingService()
    results = (
        service.parse_file("models.py", "class User:\n    pass\n"),
        service.parse_file(
            "svc.py",
            "from models import User\n"
            "class Service:\n"
            "    def run(self):\n"
            "        return User()\n",
        ),
    )
    graph = GraphBuilder().build(results)
    edges = {(item.source, item.target, item.relation) for item in graph.edges()}
    assert ("svc", "models", RelationKind.IMPORTS) in edges
    assert ("svc", "models:User", RelationKind.REFERENCES) in edges
    assert any(item.name == "User" for item in graph.unresolved)
    assert graph.has_node("svc:Service.run")


def test_builder_handles_overloaded_and_duplicate_symbol_ids() -> None:
    service = ParsingService()
    results = (
        service.parse_file(
            "typed.py",
            "from typing import overload\n"
            "@overload\n"
            "def fetch(x: int) -> int: ...\n"
            "@overload\n"
            "def fetch(x: str) -> str: ...\n"
            "def fetch(x):\n"
            "    return x\n",
        ),
    )
    graph = GraphBuilder().build(results)
    assert graph.has_node("typed:fetch")
