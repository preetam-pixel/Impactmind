"""Application-wide constants that do not vary with configuration."""

from __future__ import annotations

APP_NAME = "IMPACTMIND"
APP_VERSION = "0.1.0"

ANALYSIS_SCHEMA_VERSION = "analysis-1.0"
FEATURE_SCHEMA_VERSION = "features-1.0"

IMPLEMENTED_LANGUAGES: tuple[str, ...] = ("python",)
PLANNED_LANGUAGES: tuple[str, ...] = ()

LANGUAGE_BY_EXTENSION: dict[str, str] = {
    ".py": "python",
}

IGNORED_DIRECTORIES: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
    }
)
