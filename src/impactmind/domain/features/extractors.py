"""Individual feature extractors; every one returns an explicit availability flag."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence

from impactmind.contracts.common import ChangeType, SymbolKind
from impactmind.contracts.features import FeatureContext, FeatureValue

Extractor = Callable[[FeatureContext], FeatureValue]


def _available(name: str, source: str, value: float) -> FeatureValue:
    return FeatureValue(name=name, value=float(value), available=True, source=source)


def _unavailable(name: str, source: str, reason: str) -> FeatureValue:
    return FeatureValue(
        name=name, value=None, available=False, reason_if_missing=reason, source=source
    )


def changed_files(context: FeatureContext) -> FeatureValue:
    return _available("changed_files", "changes", len(context.changed_files))


def insertions(context: FeatureContext) -> FeatureValue:
    total = sum(item.insertions for item in context.changed_files)
    return _available("insertions", "changes", total)


def deletions(context: FeatureContext) -> FeatureValue:
    return _available("deletions", "changes", sum(item.deletions for item in context.changed_files))


def change_lines(context: FeatureContext) -> FeatureValue:
    total = sum(item.insertions + item.deletions for item in context.changed_files)
    return _available("change_lines", "changes", total)


def changed_functions(context: FeatureContext) -> FeatureValue:
    count = sum(
        1
        for symbol in context.changed_symbols
        if symbol.kind in {SymbolKind.FUNCTION, SymbolKind.METHOD}
    )
    return _available("changed_functions", "symbols", count)


def changed_classes(context: FeatureContext) -> FeatureValue:
    count = sum(1 for symbol in context.changed_symbols if symbol.kind is SymbolKind.CLASS)
    return _available("changed_classes", "symbols", count)


def modified_files(context: FeatureContext) -> FeatureValue:
    count = sum(
        1 for item in context.changed_files if item.change_type is ChangeType.MODIFIED
    )
    return _available("modified_files", "changes", count)


def dependency_count(context: FeatureContext) -> FeatureValue:
    if not context.metrics:
        return _unavailable("dependency_count", "graph", "graph metrics not provided")
    return _available(
        "dependency_count", "graph", sum(item.dependency_count for item in context.metrics)
    )


def dependency_depth(context: FeatureContext) -> FeatureValue:
    if not context.metrics:
        return _unavailable("dependency_depth", "graph", "graph metrics not provided")
    return _available(
        "dependency_depth", "graph", max(item.dependency_depth for item in context.metrics)
    )


def downstream_dependents(context: FeatureContext) -> FeatureValue:
    if context.impacted_count is not None:
        return _available("downstream_dependents", "graph", context.impacted_count)
    if context.metrics:
        return _available(
            "downstream_dependents",
            "graph",
            sum(item.downstream_dependents for item in context.metrics),
        )
    return _unavailable(
        "downstream_dependents", "graph", "neither impact count nor graph metrics provided"
    )


def function_complexity(context: FeatureContext) -> FeatureValue:
    if context.function_complexity is None:
        return _unavailable(
            "function_complexity", "complexity", "function complexity measurements not provided"
        )
    return _available("function_complexity", "complexity", context.function_complexity)


def class_complexity(context: FeatureContext) -> FeatureValue:
    if context.class_complexity is None:
        return _unavailable(
            "class_complexity", "complexity", "class complexity measurements not provided"
        )
    return _available("class_complexity", "complexity", context.class_complexity)


def summarize_git_history(
    historical_commits: Sequence[tuple[str, Sequence[str]]],
    target_paths: set[str],
) -> tuple[float | None, float | None]:
    """Compute historical commit churn count and primary-author ownership share.

    Returns ``(None, None)`` when no prior commits touch ``target_paths`` (such as
    for newly created files or empty/shallow history).
    """
    if not historical_commits or not target_paths:
        return None, None
    author_counts: Counter[str] = Counter()
    total_touches = 0
    for author, files in historical_commits:
        if any(path in target_paths for path in files):
            total_touches += 1
            normalized_author = author.strip().lower() or "unknown"
            author_counts[normalized_author] += 1
    if total_touches == 0:
        return None, None
    top_author_commits = max(author_counts.values())
    ownership = round(top_author_commits / total_touches, 4)
    return float(total_touches), ownership


def _history_target_paths(context: FeatureContext) -> set[str]:
    return {
        path
        for change in context.changed_files
        for path in (change.path, change.old_path)
        if path
    }


def change_frequency(context: FeatureContext) -> FeatureValue:
    if context.change_frequency is not None:
        return _available("change_frequency", "history", context.change_frequency)
    if context.historical_commits is not None:
        freq, _ = summarize_git_history(
            context.historical_commits, _history_target_paths(context)
        )
        if freq is not None:
            return _available("change_frequency", "history", freq)
        return _unavailable(
            "change_frequency", "history", "no prior git commits found for changed files"
        )
    return _unavailable("change_frequency", "history", "historical change data not provided")


def historical_defects(context: FeatureContext) -> FeatureValue:
    if context.historical_defects is None:
        return _unavailable("historical_defects", "history", "historical defect data not provided")
    return _available("historical_defects", "history", context.historical_defects)


def test_coverage(context: FeatureContext) -> FeatureValue:
    if context.test_coverage is None:
        return _unavailable("test_coverage", "coverage", "test coverage data not provided")
    return _available("test_coverage", "coverage", context.test_coverage)


def code_ownership(context: FeatureContext) -> FeatureValue:
    if context.code_ownership is not None:
        return _available("code_ownership", "ownership", context.code_ownership)
    if context.historical_commits is not None:
        _, ownership = summarize_git_history(
            context.historical_commits, _history_target_paths(context)
        )
        if ownership is not None:
            return _available("code_ownership", "ownership", ownership)
        return _unavailable(
            "code_ownership", "ownership", "no prior authorship commits found for changed files"
        )
    return _unavailable("code_ownership", "ownership", "ownership data not provided")


EXTRACTORS: Mapping[str, Extractor] = {
    "changed_files": changed_files,
    "insertions": insertions,
    "deletions": deletions,
    "change_lines": change_lines,
    "changed_functions": changed_functions,
    "changed_classes": changed_classes,
    "modified_files": modified_files,
    "dependency_count": dependency_count,
    "dependency_depth": dependency_depth,
    "downstream_dependents": downstream_dependents,
    "function_complexity": function_complexity,
    "class_complexity": class_complexity,
    "change_frequency": change_frequency,
    "historical_defects": historical_defects,
    "test_coverage": test_coverage,
    "code_ownership": code_ownership,
}
