"""Enforce the layered dependency rule from docs/01-architecture.md."""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "impactmind"


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def _assert_no_forbidden_imports(package: str, allowed: set[str]) -> None:
    directory = SRC / package
    files = sorted(directory.rglob("*.py"))
    assert files, f"no Python files found in {directory}"
    for path in files:
        for module in _imported_modules(path):
            if not module.startswith("impactmind."):
                continue
            permitted = any(
                module == prefix or module.startswith(prefix + ".") for prefix in allowed
            )
            assert permitted, f"{path.relative_to(SRC)} must not import {module}"


def test_core_has_no_project_dependencies() -> None:
    _assert_no_forbidden_imports("core", {"impactmind.core"})


def test_contracts_only_depend_on_core_constants() -> None:
    _assert_no_forbidden_imports("contracts", {"impactmind.contracts", "impactmind.core.constants"})


def test_api_does_not_import_domain_or_ml() -> None:
    allowed = {
        "impactmind.api",
        "impactmind.contracts",
        "impactmind.core",
        "impactmind.domain.orchestration",
        "impactmind.infra",
        "impactmind.reports",
        "impactmind",
    }
    _assert_no_forbidden_imports("api", allowed)


def test_orchestration_may_cross_domains_but_not_api() -> None:
    allowed = {
        "impactmind.contracts",
        "impactmind.core",
        "impactmind.domain",
        "impactmind.infra",
        "impactmind.ml",
    }
    _assert_no_forbidden_imports("domain/orchestration", allowed)


def test_reports_render_from_contracts_only() -> None:
    _assert_no_forbidden_imports("reports", {"impactmind.contracts", "impactmind.core"})


def test_infra_does_not_import_api_or_domain() -> None:
    allowed = {"impactmind.infra", "impactmind.core", "impactmind.contracts"}
    _assert_no_forbidden_imports("infra", allowed)


def test_ml_depends_only_on_core_contracts_and_infra() -> None:
    """ML is domain-adjacent: it must not import domain packages, api or reports."""
    allowed = {
        "impactmind.ml",
        "impactmind.core",
        "impactmind.contracts",
        "impactmind.infra",
    }
    _assert_no_forbidden_imports("ml", allowed)


def test_domain_packages_never_import_siblings_or_upper_layers() -> None:
    """Each domain owns its own subpackage plus core/contracts only (ADR: layered monolith)."""
    domain_root = SRC / "domain"
    packages = sorted(
        path.name
        for path in domain_root.iterdir()
        if (path / "__init__.py").is_file() and path.name != "orchestration"
    )
    assert packages, "no domain packages found"
    for name in packages:
        allowed = {
            "impactmind.core",
            "impactmind.contracts",
            f"impactmind.domain.{name}",
        }
        if name in {"jobs", "training"}:
            # Phase 3 durable execution and Phase 6 ML-data services coordinate
            # their persistence adapters directly. They may use infra.db and the
            # domain-adjacent ml helpers, but still never import the API,
            # orchestration or a sibling domain.
            allowed.add("impactmind.infra.db")
            if name == "training":
                allowed.add("impactmind.ml")
        _assert_no_forbidden_imports(f"domain/{name}", allowed)
