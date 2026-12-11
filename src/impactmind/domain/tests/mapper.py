"""Map discovered tests to changed and impacted components with explicit evidence.

Every recommendation is backed by an observed import, symbol reference, naming
convention or graph edge path. The mapper reports what it saw; it never executes a
test or claims an outcome.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass

from impactmind.contracts.changes import FileChange
from impactmind.contracts.common import (
    Confidence,
    EvidenceRef,
    RecommendationTier,
    RelationKind,
)
from impactmind.contracts.graph import GraphSnapshot, ImpactItem
from impactmind.contracts.symbols import SymbolRef
from impactmind.contracts.tests import DiscoveredTest, TestRecommendation

_TOKEN_SPLIT = re.compile(r"[^A-Za-z0-9]+")
_GENERIC_TOKENS = frozenset(
    {
        "__init__",
        "base",
        "common",
        "cs",
        "go",
        "helpers",
        "index",
        "java",
        "js",
        "jsx",
        "lib",
        "main",
        "php",
        "py",
        "spec",
        "specs",
        "src",
        "test",
        "tests",
        "ts",
        "tsx",
        "util",
        "utils",
    }
)
_TIER_ORDER = {
    RecommendationTier.DIRECT: 0,
    RecommendationTier.POTENTIAL: 1,
    RecommendationTier.SUGGESTED_MISSING: 2,
}
_CONFIDENCE_ORDER = {Confidence.CONFIRMED: 0, Confidence.INFERRED: 1, Confidence.UNKNOWN: 2}
_MAX_EVIDENCE_PER_TEST = 5
_MAX_GRAPH_DISTANCE = 2


def recommendation_sort_key(item: TestRecommendation) -> tuple[int, str, str]:
    """Public deterministic ordering for recommendations across tiers."""
    return (_TIER_ORDER[item.tier], item.path, item.test_id)


@dataclass(frozen=True)
class CodeTarget:
    """A changed or impacted component a test can be mapped to."""

    key: str
    identifier: str
    names: frozenset[str]
    paths: frozenset[str]
    kind: str
    qualified_modules: frozenset[str] = frozenset()
    leaf_modules: frozenset[str] = frozenset()

    @property
    def label(self) -> str:
        return self.identifier


@dataclass(frozen=True)
class TestMatch:
    """One observed piece of evidence linking a test to a code target."""

    target: CodeTarget
    tier: RecommendationTier
    reason: str
    evidence: EvidenceRef
    confidence: Confidence


@dataclass(frozen=True)
class MappingOutcome:
    """Recommendations for discovered tests plus the target keys they cover."""

    recommendations: tuple[TestRecommendation, ...]
    covered_targets: frozenset[str]


def _tokens(value: str) -> frozenset[str]:
    parts = (part.lower() for part in _TOKEN_SPLIT.split(value) if part)
    return frozenset(part for part in parts if part not in _GENERIC_TOKENS and len(part) >= 2)


def _file_stem(path: str) -> str:
    """Return the filename without directory prefix or extension."""
    filename = path.replace("\\", "/").rsplit("/", 1)[-1]
    if "." in filename:
        return filename.rsplit(".", 1)[0]
    return filename


def _module_leaf_tokens(path: str) -> frozenset[str]:
    """Tokens derived only from the file stem, never parent package directories."""
    stem = _file_stem(path)
    if stem.lower() in _GENERIC_TOKENS:
        return frozenset()
    return _tokens(stem)


def _module_import_candidates(path: str) -> tuple[frozenset[str], frozenset[str]]:
    """Return ``(qualified_modules, leaf_modules)`` for a repository relative path."""
    normalised = path.replace("\\", "/").strip("/")
    if not normalised:
        return frozenset(), frozenset()
    parts = [part for part in normalised.split("/") if part]
    if not parts:
        return frozenset(), frozenset()
    last = parts[-1]
    if "." in last:
        parts[-1] = last.rsplit(".", 1)[0]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts:
        return frozenset(), frozenset()

    lowered = [part.lower() for part in parts]
    qualified: set[str] = set()
    for start in range(len(lowered)):
        suffix = lowered[start:]
        if len(suffix) >= 2:
            qualified.add(".".join(suffix))

    leaf_set: set[str] = set()
    leaf = lowered[-1]
    if leaf not in _GENERIC_TOKENS:
        leaf_set.add(leaf)
    if len(lowered) == 1 and leaf not in _GENERIC_TOKENS:
        qualified.add(leaf)
    return frozenset(qualified), frozenset(leaf_set)


def _normalise_import(raw_import: str) -> str:
    cleaned = raw_import.strip().replace("\\", "/").replace("/", ".").strip(".")
    for ext in (".py", ".ts", ".tsx", ".js", ".jsx"):
        if cleaned.lower().endswith(ext):
            cleaned = cleaned[: -len(ext)]
            break
    return cleaned.strip(".").lower()


def _import_matches_target(imported: str, target: CodeTarget) -> bool:
    norm = _normalise_import(imported)
    if not norm:
        return False
    if "." in norm:
        return norm in target.qualified_modules
    return norm in target.leaf_modules or norm in target.qualified_modules


def _reference_tokens(test: DiscoveredTest) -> frozenset[str]:
    values: set[str] = set()
    for value in (*test.symbols, test.module_name, *test.test_names):
        values.update(_tokens(value))
    for imported in test.imports:
        norm = _normalise_import(imported)
        if norm:
            leaf = norm.rsplit(".", 1)[-1]
            values.update(_tokens(leaf))
    return frozenset(values)


def build_targets(
    changed_files: tuple[FileChange, ...],
    changed_symbols: tuple[SymbolRef, ...],
    impacted: tuple[ImpactItem, ...],
) -> tuple[CodeTarget, ...]:
    """Build stable, typed mapping targets from the change and impact stages."""
    targets: dict[str, CodeTarget] = {}
    for change in changed_files:
        paths = {change.path}
        names = set(_module_leaf_tokens(change.path))
        qualified, leaves = _module_import_candidates(change.path)
        qualified_set = set(qualified)
        leaf_set = set(leaves)
        if change.old_path:
            paths.add(change.old_path)
            names |= _module_leaf_tokens(change.old_path)
            old_q, old_l = _module_import_candidates(change.old_path)
            qualified_set |= old_q
            leaf_set |= old_l
        targets[f"file:{change.path}"] = CodeTarget(
            key=f"file:{change.path}",
            identifier=change.path,
            names=frozenset(names),
            paths=frozenset(paths),
            kind="file",
            qualified_modules=frozenset(qualified_set),
            leaf_modules=frozenset(leaf_set),
        )
    for symbol in changed_symbols:
        qualified, leaves = _module_import_candidates(symbol.file_path)
        leaf_symbol = symbol.name.rsplit(".", 1)[-1]
        targets[f"symbol:{symbol.symbol_id}"] = CodeTarget(
            key=f"symbol:{symbol.symbol_id}",
            identifier=symbol.symbol_id,
            names=_tokens(leaf_symbol),
            paths=frozenset({symbol.file_path}),
            kind="symbol",
            qualified_modules=qualified,
            leaf_modules=leaves,
        )
    for item in impacted:
        qualified, leaves = _module_import_candidates(item.file_path)
        leaf_label = item.component_label.rsplit(".", 1)[-1]
        targets[f"impact:{item.component_id}"] = CodeTarget(
            key=f"impact:{item.component_id}",
            identifier=item.component_id,
            names=_tokens(leaf_label) | _module_leaf_tokens(item.file_path),
            paths=frozenset({item.file_path}),
            kind="impact",
            qualified_modules=qualified,
            leaf_modules=leaves,
        )
    return tuple(sorted(targets.values(), key=lambda target: target.key))


def _graph_distances(
    snapshot: GraphSnapshot | None, reference_tokens: frozenset[str]
) -> dict[str, int]:
    """Undirected hop distances from any test-referenced node to all graph nodes."""
    if snapshot is None:
        return {}
    adjacency: dict[str, set[str]] = {node.node_id: set() for node in snapshot.nodes}
    for edge in snapshot.edges:
        if edge.source in adjacency and edge.target in adjacency:
            adjacency[edge.source].add(edge.target)
            adjacency[edge.target].add(edge.source)

    sources = [
        node.node_id
        for node in snapshot.nodes
        if (
            _tokens(node.label.rsplit(".", 1)[-1]) | _module_leaf_tokens(node.file_path)
        )
        & reference_tokens
    ]
    if not sources:
        return {}
    distances = {source: 0 for source in sources}
    queue: deque[str] = deque(sources)
    while queue:
        current = queue.popleft()
        for neighbour in sorted(adjacency.get(current, ())):
            if neighbour not in distances:
                distances[neighbour] = distances[current] + 1
                queue.append(neighbour)
    return distances


def _target_node_ids(
    target: CodeTarget, snapshot: GraphSnapshot | None
) -> frozenset[str]:
    if snapshot is None:
        return frozenset()
    matching = {
        node.node_id
        for node in snapshot.nodes
        if node.node_id == target.identifier or node.file_path in target.paths
    }
    return frozenset(matching)


def _evidence(
    test: DiscoveredTest, target: CodeTarget, relation: RelationKind, confidence: Confidence,
    provenance: str,
) -> EvidenceRef:
    return EvidenceRef(
        source=test.path,
        target=target.label,
        relation=relation,
        confidence=confidence,
        provenance=provenance,
    )


def _matches_for_test(
    test: DiscoveredTest,
    target: CodeTarget,
    snapshot: GraphSnapshot | None,
    distances: dict[str, int],
) -> tuple[TestMatch, ...]:
    matches: list[TestMatch] = []
    reference_tokens = _reference_tokens(test)

    if target.kind == "file":
        for imported in test.imports:
            if _import_matches_target(imported, target):
                matches.append(
                    TestMatch(
                        target=target,
                        tier=RecommendationTier.DIRECT,
                        reason=f"test imports changed component '{target.label}'",
                        evidence=_evidence(
                            test, target, RelationKind.IMPORTS, Confidence.CONFIRMED,
                            "test:import",
                        ),
                        confidence=Confidence.CONFIRMED,
                    )
                )
                break

    if target.kind == "symbol":
        strong = {token for token in reference_tokens if len(token) >= 4}
        if strong & target.names:
            matches.append(
                TestMatch(
                    target=target,
                    tier=RecommendationTier.DIRECT,
                    reason=f"test references changed symbol '{target.label}'",
                    evidence=_evidence(
                        test, target, RelationKind.REFERENCES, Confidence.INFERRED,
                        "test:symbol",
                    ),
                    confidence=Confidence.INFERRED,
                )
            )

    if target.kind == "file" and _tokens(test.module_name) & target.names:
        matches.append(
            TestMatch(
                target=target,
                tier=RecommendationTier.DIRECT,
                reason=f"test filename matches changed module '{target.label}'",
                evidence=_evidence(
                    test, target, RelationKind.REFERENCES, Confidence.INFERRED,
                    "test:naming",
                ),
                confidence=Confidence.INFERRED,
            )
        )

    if target.kind == "impact" and reference_tokens & target.names:
        matches.append(
            TestMatch(
                target=target,
                tier=RecommendationTier.POTENTIAL,
                reason=f"test references impacted component '{target.label}'",
                evidence=_evidence(
                    test, target, RelationKind.REFERENCES, Confidence.INFERRED,
                    "test:impact",
                ),
                confidence=Confidence.INFERRED,
            )
        )

    if snapshot is not None and distances:
        node_ids = _target_node_ids(target, snapshot)
        hops = [distances[node_id] for node_id in node_ids if node_id in distances]
        nearest = min(hops, default=None)
        if nearest is not None and 0 < nearest <= _MAX_GRAPH_DISTANCE:
            matches.append(
                TestMatch(
                    target=target,
                    tier=RecommendationTier.POTENTIAL,
                    reason=(
                        f"test module is {nearest} graph hop(s) from '{target.label}' "
                        "via a dependency edge"
                    ),
                    evidence=_evidence(
                        test, target, RelationKind.REFERENCES, Confidence.INFERRED,
                        "graph:distance",
                    ),
                    confidence=Confidence.INFERRED,
                )
            )
    return tuple(matches)


def map_tests_to_changes(
    discovered: tuple[DiscoveredTest, ...],
    *,
    changed_files: tuple[FileChange, ...] = (),
    changed_symbols: tuple[SymbolRef, ...] = (),
    impacted: tuple[ImpactItem, ...] = (),
    graph_snapshot: GraphSnapshot | None = None,
) -> MappingOutcome:
    """Return one evidence-backed recommendation per matched discovered test."""
    targets = build_targets(changed_files, changed_symbols, impacted)
    recommendations: list[TestRecommendation] = []
    covered: set[str] = set()

    for test in discovered:
        distances = _graph_distances(graph_snapshot, _reference_tokens(test))
        best_by_target: dict[str, TestMatch] = {}
        for target in targets:
            candidates = _matches_for_test(test, target, graph_snapshot, distances)
            if not candidates:
                continue
            best = min(
                candidates,
                key=lambda match: (
                    _TIER_ORDER[match.tier],
                    _CONFIDENCE_ORDER[match.confidence],
                    match.target.key,
                ),
            )
            best_by_target[target.key] = best
            covered.add(target.key)
        if not best_by_target:
            continue

        ordered = sorted(
            best_by_target.values(),
            key=lambda match: (
                _TIER_ORDER[match.tier],
                _CONFIDENCE_ORDER[match.confidence],
                match.target.key,
            ),
        )
        tier = ordered[0].tier
        confidence = min(ordered, key=lambda match: _CONFIDENCE_ORDER[match.confidence]).confidence
        reasons = list(dict.fromkeys(match.reason for match in ordered))[:3]
        evidence = sorted(
            {match.evidence for match in ordered},
            key=lambda item: (item.provenance, item.target),
        )[:_MAX_EVIDENCE_PER_TEST]
        recommendations.append(
            TestRecommendation(
                test_id=test.path,
                path=test.path,
                tier=tier,
                reason="; ".join(reasons),
                evidence=tuple(evidence),
                confidence=confidence,
                executed=False,
                execution_result=None,
            )
        )
    return MappingOutcome(
        recommendations=tuple(recommendations), covered_targets=frozenset(covered)
    )
