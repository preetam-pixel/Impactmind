"""Framework-agnostic test discovery tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from fixtures.recommendation_fixtures import write_known_repo
from impactmind.core.errors import (
    InvalidRepositoryError,
    PathNotAllowedError,
    ResourceLimitError,
)
from impactmind.domain.tests.discovery import discover_tests


def test_discovers_python_tests_and_extracts_references(tmp_path: Path) -> None:
    write_known_repo(tmp_path)

    discovered = discover_tests(tmp_path)

    assert [item.path for item in discovered] == [
        "tests/test_app.py",
        "tests/test_core.py",
        "tests/test_unrelated.py",
    ]
    app_test = discovered[0]
    assert app_test.framework == "python"
    assert app_test.module_name == "test_app"
    assert "src.app" in app_test.imports
    assert "Service" in app_test.symbols
    assert "test_service_run" in app_test.test_names


def test_ignores_non_test_files_and_prunes_ignored_directories(tmp_path: Path) -> None:
    write_known_repo(tmp_path)
    for relative in (
        ".venv/test_hidden.py",
        "__pycache__/test_cached.py",
        "node_modules/pkg.test.js",
        ".hidden/test_secret.py",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def test_hidden(): pass\n", encoding="utf-8")

    discovered = discover_tests(tmp_path)

    assert all(".venv/" not in item.path for item in discovered)
    assert all("__pycache__" not in item.path for item in discovered)
    assert all("node_modules" not in item.path for item in discovered)
    assert all(".hidden" not in item.path for item in discovered)
    assert all(not item.path.endswith("README.md") for item in discovered)


def test_discovers_javascript_typescript_and_java_conventions(tmp_path: Path) -> None:
    (tmp_path / "web").mkdir()
    (tmp_path / "java").mkdir()
    (tmp_path / "web" / "foo.test.ts").write_text(
        "import { render } from '../src/app'; it('renders app', () => render());\n",
        encoding="utf-8",
    )
    (tmp_path / "web" / "bar.spec.js").write_text(
        "const core = require('../src/core'); test('works', () => core());\n",
        encoding="utf-8",
    )
    (tmp_path / "java" / "ServiceTest.java").write_text(
        "import com.example.Service;\n"
        "@Test public void testService() { new Service().run(); }\n",
        encoding="utf-8",
    )

    discovered = discover_tests(tmp_path)

    by_path = {item.path: item for item in discovered}
    assert by_path["web/foo.test.ts"].framework == "typescript"
    assert "../src/app" in by_path["web/foo.test.ts"].imports
    assert "renders app" in by_path["web/foo.test.ts"].test_names
    assert by_path["web/bar.spec.js"].framework == "javascript"
    assert "../src/core" in by_path["web/bar.spec.js"].imports
    assert by_path["java/ServiceTest.java"].framework == "java"
    assert "com.example.Service" in by_path["java/ServiceTest.java"].imports
    assert "testService" in by_path["java/ServiceTest.java"].test_names


def test_binary_test_file_is_skipped(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_binary.py").write_bytes(b"\x00\x01\x02def test_x(): pass")
    (tmp_path / "tests" / "test_text.py").write_text("def test_y(): pass\n", encoding="utf-8")

    discovered = discover_tests(tmp_path)

    assert [item.path for item in discovered] == ["tests/test_text.py"]


def test_unparseable_test_keeps_filename_evidence_only(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_broken.py").write_text("def test_x(:\n", encoding="utf-8")

    discovered = discover_tests(tmp_path)

    assert len(discovered) == 1
    assert discovered[0].path == "tests/test_broken.py"
    assert discovered[0].imports == ()
    assert discovered[0].test_names == ()


def test_oversized_test_file_raises_a_resource_error(tmp_path: Path) -> None:
    write_known_repo(tmp_path)

    with pytest.raises(ResourceLimitError, match="size limit"):
        discover_tests(tmp_path, max_file_bytes=10)


def test_too_many_test_files_raises_a_resource_error(tmp_path: Path) -> None:
    write_known_repo(tmp_path)

    with pytest.raises(ResourceLimitError, match="Too many"):
        discover_tests(tmp_path, max_files=2)


def test_non_directory_root_raises_a_typed_error(tmp_path: Path) -> None:
    with pytest.raises(InvalidRepositoryError, match="not a directory"):
        discover_tests(tmp_path / "missing")


def test_root_outside_allowed_roots_is_rejected(tmp_path: Path) -> None:
    write_known_repo(tmp_path)

    with pytest.raises(PathNotAllowedError, match="outside the allowed roots"):
        discover_tests(tmp_path, allowed_roots=(tmp_path / "elsewhere",))


def test_root_inside_allowed_roots_is_accepted(tmp_path: Path) -> None:
    write_known_repo(tmp_path)

    discovered = discover_tests(tmp_path, allowed_roots=(tmp_path,))
    assert len(discovered) == 3
