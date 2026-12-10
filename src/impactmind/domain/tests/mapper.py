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
        "cs",
        "go",
        "index",
        "java",
        "js",
        "jsx",
        "lib",
        "php",
        "py",
        "spec",
        "specs",
        "src",
        "test",
        "tests",
        "ts",
        "tsx",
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


def _reference_tokens(test: DiscoveredTest) -> frozenset[str]:
    values: set[str] = set()
    for value in (*test.imports, *test.symbols, test.module_name, *test.test_names):
        values.update(_tokens(value))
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
        names = _tokens(change.path)
        if change.old_path:
            paths.add(change.old_path)
            names |= _tokens(change.old_path)
        targets[f"file:{change.path}"] = CodeTarget(
            key=f"file:{change.path}",
            identifier=change.path,
            names=frozenset(names),
            paths=frozenset(paths),
            kind="file",
        )
    for symbol in changed_symbols:
        targets[f"symbol:{symbol.symbol_id}"] = CodeTarget(
            key=f"symbol:{symbol.symbol_id}",
            identifier=symbol.symbol_id,
            names=_tokens(symbol.name) | _tokens(symbol.qualified_name),
            paths=frozenset({symbol.file_path}),
            kind="symbol",
        )
    for item in impacted:
        targets[f"impact:{item.component_id}"] = CodeTarget(
            key=f"impact:{item.component_id}",
            identifier=item.component_id,
            names=_tokens(item.component_label) | _tokens(item.file_path),
            paths=frozenset({item.file_path}),
            kind="impact",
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
        if (_tokens(node.label) | _tokens(node.file_path)) & reference_tokens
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

    if target.kind in {"file", "symbol"}:
        for imported in test.imports:
            if _tokens(imported) & target.names:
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
