"""Test recommendation domain entry point used by orchestration.

The three tiers are evidence-based: ``direct`` and ``potential`` come from observed
test content and graph edges; ``suggested_missing`` names a test that does not exist.
No recommendation is ever marked executed here — only a real, controlled test runner
may set that field, and this phase does not run tests.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from impactmind.contracts.changes import FileChange
from impactmind.contracts.common import Confidence, RecommendationTier
from impactmind.contracts.graph import GraphSnapshot, ImpactItem
from impactmind.contracts.symbols import SymbolRef
from impactmind.contracts.tests import TestRecommendation
from impactmind.domain.tests.discovery import discover_tests
from impactmind.domain.tests.mapper import map_tests_to_changes, recommendation_sort_key


def _suggested_path(change_path: str, used: set[str]) -> str:
    normalised = change_path.replace("\\", "/")
    path = PurePosixPath(normalised)
    stem = path.stem
    if stem.startswith("test_"):
        stem = stem[len("test_") :]
    parent = path.parent.name
    if parent in {"", ".", "/", "lib", "src"}:
        parent = ""
    base = f"tests/test_{parent}_{stem}.py" if parent else f"tests/test_{stem}.py"
    candidate = base
    counter = 2
    while candidate in used:
        candidate = base.removesuffix(".py") + f"_{counter}.py"
        counter += 1
    used.add(candidate)
    return candidate


class TestRecommendationService:
    """Discover tests and recommend which to run, with evidence and honest tiers."""

    def __init__(
        self, *, max_files: int = 5_000, max_file_bytes: int = 2_097_152
    ) -> None:
        self._max_files = max_files
        self._max_file_bytes = max_file_bytes

    def recommend(
        self,
        repo_root: Path,
        *,
        changed_files: tuple[FileChange, ...] = (),
        changed_symbols: tuple[SymbolRef, ...] = (),
        impacted: tuple[ImpactItem, ...] = (),
        graph_snapshot: GraphSnapshot | None = None,
        allowed_roots: tuple[Path, ...] = (),
    ) -> tuple[TestRecommendation, ...]:
        """Return deterministic, deduplicated recommendations for one change."""
        discovered = discover_tests(
            repo_root,
            max_files=self._max_files,
            max_file_bytes=self._max_file_bytes,
            allowed_roots=allowed_roots,
        )
        mapping = map_tests_to_changes(
            discovered,
            changed_files=changed_files,
            changed_symbols=changed_symbols,
            impacted=impacted,
            graph_snapshot=graph_snapshot,
        )

        missing: list[TestRecommendation] = []
        used_paths = {item.path for item in mapping.recommendations}
        for change in changed_files:
            key = f"file:{change.path}"
            if key in mapping.covered_targets:
                continue
            suggested = _suggested_path(change.path, used_paths)
            missing.append(
                TestRecommendation(
                    test_id=f"missing:{change.path}",
                    path=suggested,
                    tier=RecommendationTier.SUGGESTED_MISSING,
                    reason=(
                        f"No discovered test imports, references or names '{change.path}'. "
                        "Add a focused test; this is a suggestion, not an executed test."
                    ),
                    evidence=(),
                    confidence=Confidence.UNKNOWN,
                    executed=False,
                    execution_result=None,
                )
            )

        return tuple(
            sorted(
                (*mapping.recommendations, *missing),
                key=recommendation_sort_key,
            )
        )
