"""Framework-agnostic discovery of test files and the code references inside them.

Discovery uses filename conventions and syntax-light extraction, not a specific test
runner. Python files are parsed with :mod:`ast`; other languages use conservative
regular expressions. Nothing here executes a test or infers a pass/fail result.
"""

from __future__ import annotations

import ast
import keyword
import os
import re
from pathlib import Path

from impactmind.contracts.tests import DiscoveredTest
from impactmind.core.constants import IGNORED_DIRECTORIES
from impactmind.core.errors import InvalidRepositoryError, PathNotAllowedError, ResourceLimitError

_TEST_FILE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^test_.+\.py$"), "python"),
    (re.compile(r".+_test\.py$"), "python"),
    (re.compile(r".+\.test\.[cm]?jsx?$"), "javascript"),
    (re.compile(r".+\.spec\.[cm]?jsx?$"), "javascript"),
    (re.compile(r".+\.test\.[cm]?tsx?$"), "typescript"),
    (re.compile(r".+\.spec\.[cm]?tsx?$"), "typescript"),
    (re.compile(r"(?:.+Test|Test.+)\.java$"), "java"),
    (re.compile(r".+Tests?\.cs$"), "csharp"),
    (re.compile(r"^test_.+\.go$"), "go"),
    (re.compile(r".+_test\.php$"), "php"),
)

_JS_IMPORT_RE = re.compile(r"""(?:from\s+|require\(\s*|import\s+)['"]([^'"]+)['"]""")
_JS_TEST_NAME_RE = re.compile(r"""\b(?:it|test|describe)\s*\(\s*['"]([^'"]+)['"]""")
_JAVA_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;", re.MULTILINE)
_JAVA_TEST_METHOD_RE = re.compile(
    r"(?:@Test\s+)?(?:public\s+)?void\s+((?:test)[\w]*|[\w]*Test)\s*\(", re.IGNORECASE
)
_IDENTIFIER_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{2,}")
_MAX_REFERENCES_PER_FILE = 500
_PYTHON_NOISE = frozenset(
    {
        "assert",
        "class",
        "def",
        "from",
        "import",
        "return",
        "self",
        "test",
        "tests",
        "true",
        "false",
        "none",
    }
)


def _framework_for(filename: str) -> str | None:
    for pattern, framework in _TEST_FILE_PATTERNS:
        if pattern.fullmatch(filename):
            return framework
    stem = Path(filename).stem.lower()
    if "test" in stem or "spec" in stem:
        return "generic"
    return None


def _clean_references(values: set[str]) -> tuple[str, ...]:
    cleaned = {
        value.strip()
        for value in values
        if value and value.lower() not in _PYTHON_NOISE and not value.startswith("_")
    }
    return tuple(sorted(cleaned)[:_MAX_REFERENCES_PER_FILE])


def _extract_python(text: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...],]:
    imports: set[str] = set()
    symbols: set[str] = set()
    test_names: set[str] = set()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return (), (), ()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
        elif isinstance(node, ast.Name) and not keyword.iskeyword(node.id):
            symbols.add(node.id)
        elif isinstance(node, ast.Attribute):
            symbols.add(node.attr)
        elif (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.name.lower().startswith("test")
        ):
            test_names.add(node.name)
    return _clean_references(imports), _clean_references(symbols), tuple(sorted(test_names))


def _extract_pattern_based(
    text: str, framework: str
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    if framework == "java":
        imports = set(_JAVA_IMPORT_RE.findall(text))
        test_names = set(m.group(1) for m in _JAVA_TEST_METHOD_RE.finditer(text))
    else:
        imports = set(_JS_IMPORT_RE.findall(text))
        test_names = set(_JS_TEST_NAME_RE.findall(text))
    symbols = set(_IDENTIFIER_RE.findall(text))
    return _clean_references(imports), _clean_references(symbols), tuple(sorted(test_names))


def discover_tests(
    root: Path,
    *,
    max_files: int = 5_000,
    max_file_bytes: int = 2_097_152,
    allowed_roots: tuple[Path, ...] = (),
) -> tuple[DiscoveredTest, ...]:
    """Return all convention-matching test files under ``root``, sorted by path.

    Hidden and ignored directories are pruned. Oversized or too numerous files raise
    a typed resource error instead of producing a partial, misleading inventory;
    binary files (NUL bytes) are skipped because they contain no readable references.
    """
    if allowed_roots:
        resolved = root.resolve()
        if not any(resolved == allowed or allowed in resolved.parents for allowed in allowed_roots):
            raise PathNotAllowedError(
                "Test discovery root is outside the allowed roots",
                details={"root": str(root)},
            )
    if not root.is_dir():
        raise InvalidRepositoryError(
            "Test discovery root is not a directory", details={"root": str(root)}
        )
    if max_files <= 0 or max_file_bytes <= 0:
        raise ValueError("max_files and max_file_bytes must be positive")

    discovered: list[DiscoveredTest] = []
    for current, directory_names, file_names in os.walk(root):
        directory_names[:] = sorted(
            name
            for name in directory_names
            if name not in IGNORED_DIRECTORIES and not name.startswith(".")
        )
        directory = Path(current)
        for filename in sorted(file_names):
            framework = _framework_for(filename)
            if framework is None:
                continue
            if len(discovered) >= max_files:
                raise ResourceLimitError(
                    "Too many candidate test files", details={"max_files": max_files}
                )
            path = directory / filename
            raw = path.read_bytes()
            if len(raw) > max_file_bytes:
                raise ResourceLimitError(
                    "Test file exceeds the size limit",
                    details={"path": str(path), "bytes": len(raw)},
                )
            if b"\x00" in raw:
                continue
            text = raw.decode("utf-8", errors="replace")
            if framework == "python":
                imports, symbols, test_names = _extract_python(text)
            else:
                imports, symbols, test_names = _extract_pattern_based(text, framework)
            discovered.append(
                DiscoveredTest(
                    path=path.relative_to(root).as_posix(),
                    module_name=Path(filename).stem,
                    framework=framework,
                    imports=imports,
                    symbols=symbols,
                    test_names=test_names,
                )
            )
    return tuple(sorted(discovered, key=lambda item: item.path))
