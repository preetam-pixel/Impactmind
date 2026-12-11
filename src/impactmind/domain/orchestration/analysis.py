"""Assemble a real AnalysisResult from every domain stage and persist its status."""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from impactmind.contracts.analysis import AnalysisResult, AnalysisSummary
from impactmind.contracts.api import (
    AnalysisCreatedResponse,
    AnalysisStatusResponse,
    CreateAnalysisRequest,
    ProposedFileInput,
    RegisterRepositoryRequest,
    RepositoryFileResponse,
    RepositoryResponse,
)
from impactmind.contracts.changes import FileChange
from impactmind.contracts.common import (
    AnalysisStatus,
    ComparisonKind,
    PredictionMode,
    Severity,
    SymbolKind,
    Warning,
)
from impactmind.contracts.explanation import (
    AnalysisExplanation,
    ImpactExplanation,
    RiskExplanation,
)
from impactmind.contracts.features import FeatureContext, FeatureSet
from impactmind.contracts.repository import CommitRef
from impactmind.contracts.symbols import ParseResult, SymbolRef
from impactmind.core.config import Settings
from impactmind.core.constants import IGNORED_DIRECTORIES, LANGUAGE_BY_EXTENSION
from impactmind.core.errors import (
    AnalysisNotFoundError,
    AnalysisNotReadyError,
    InvalidReferenceError,
    ModelArtifactError,
    RepositoryNotFoundError,
)
from impactmind.core.limits import enforce_size
from impactmind.core.logging import get_logger
from impactmind.core.security import validate_ref_string, validate_relative_repo_path
from impactmind.domain.changes.service import ChangeService
from impactmind.domain.features.complexity import average_complexity, python_cyclomatic_complexity
from impactmind.domain.features.service import FeatureService
from impactmind.domain.graph.builder import file_node_id
from impactmind.domain.graph.graph import DiGraph
from impactmind.domain.graph.impact import all_evidence
from impactmind.domain.graph.service import GraphService
from impactmind.domain.parsing.service import ParsingService
from impactmind.domain.repository.service import RepositoryService, ResolvedDiff
from impactmind.domain.risk.service import RiskService
from impactmind.domain.tests.service import TestRecommendationService
from impactmind.infra.db.base import get_session_factory
from impactmind.infra.db.models import AnalysisRunRecord, RepositoryRecord
from impactmind.infra.db.repositories import (
    add_repository,
    analysis_run_to_status,
    create_analysis_run,
    delete_analysis_run,
    get_analysis_run,
    get_repository,
    list_analysis_runs,
    list_repositories,
    load_analysis_result,
    update_analysis_run,
)
from impactmind.infra.db.repositories import (
    delete_repository as delete_repository_record,
)
from impactmind.ml.pipeline import MLPredictor

logger = get_logger(__name__)


def extract_touched_lines(change: FileChange) -> set[int]:
    """Return 1-based target-file line numbers touched by added or deleted diff hunks."""
    hunks = change.hunks
    if not hunks:
        return set()
    touched: set[int] = set()
    for idx, line in enumerate(hunks):
        if line.kind == "added" and line.new_line is not None:
            touched.add(line.new_line)
        elif line.kind == "deleted":
            prev_line = next(
                (
                    hunks[j].new_line
                    for j in range(idx - 1, -1, -1)
                    if hunks[j].new_line is not None
                ),
                None,
            )
            next_line = next(
                (
                    hunks[j].new_line
                    for j in range(idx + 1, len(hunks))
                    if hunks[j].new_line is not None
                ),
                None,
            )
            if prev_line is not None:
                touched.add(prev_line)
            if next_line is not None:
                touched.add(next_line)
            if prev_line is None and next_line is None and line.old_line is not None:
                touched.add(line.old_line)
    return touched


def match_changed_symbols(
    changed_files: tuple[FileChange, ...],
    parse_results: tuple[ParseResult, ...],
) -> tuple[tuple[SymbolRef, ...], tuple[str, ...]]:
    """Match diff hunk lines to symbol spans, falling back to file level when needed."""
    symbols_by_file: dict[str, tuple[SymbolRef, ...]] = {
        parsed.file_path: parsed.symbols for parsed in parse_results
    }
    matched_symbols: list[SymbolRef] = []
    seen_symbol_ids: set[str] = set()
    fallback_paths: list[str] = []
    seen_fallback: set[str] = set()

    def _add_symbol(sym: SymbolRef) -> None:
        if sym.symbol_id not in seen_symbol_ids:
            seen_symbol_ids.add(sym.symbol_id)
            matched_symbols.append(sym)

    for change in changed_files:
        candidate_paths = tuple(p for p in (change.path, change.old_path) if p)
        file_symbols: list[SymbolRef] = []
        for path in candidate_paths:
            file_symbols.extend(symbols_by_file.get(path, ()))

        granular = [
            sym
            for sym in file_symbols
            if sym.kind not in {SymbolKind.MODULE, SymbolKind.FILE}
        ]
        touched_lines = extract_touched_lines(change)
        hunk_matches = (
            [
                sym
                for sym in granular
                if any(sym.line_span.start <= line <= sym.line_span.end for line in touched_lines)
            ]
            if touched_lines and granular
            else []
        )

        if hunk_matches:
            for sym in hunk_matches:
                _add_symbol(sym)
        else:
            for sym in file_symbols:
                _add_symbol(sym)
            for path in candidate_paths:
                if path not in seen_fallback:
                    seen_fallback.add(path)
                    fallback_paths.append(path)

    return tuple(matched_symbols), tuple(fallback_paths)


def compute_changed_complexity(
    sources: Mapping[str, str],
    changed_paths: set[str],
    changed_symbols: tuple[SymbolRef, ...],
) -> tuple[float | None, float | None]:
    """Compute mean cyclomatic complexity across changed Python functions and classes."""
    measurements: dict[str, float] = {}
    for path in sorted(changed_paths):
        if not path.endswith(".py"):
            continue
        source = sources.get(path)
        if source is None:
            continue
        measurements.update(python_cyclomatic_complexity(source))
    if not measurements:
        return None, None
    fn_avg = average_complexity(
        measurements,
        changed_symbols,
        frozenset({SymbolKind.FUNCTION, SymbolKind.METHOD}),
    )
    cls_avg = average_complexity(
        measurements,
        changed_symbols,
        frozenset({SymbolKind.CLASS}),
    )
    return fn_avg, cls_avg


class AnalysisOrchestrator:
    """Execute and expose the local analysis pipeline over real Git repositories."""

    def __init__(
        self,
        settings: Settings,
        *,
        session_factory: sessionmaker[Session] | None = None,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory or get_session_factory(settings.database_url)
        self._repositories = RepositoryService(settings)
        self._changes = ChangeService(settings)
        self._parsing = ParsingService()
        self._graphs = GraphService(max_nodes=settings.max_graph_nodes)
        self._features = FeatureService()
        self._risk = RiskService(settings)
        self._tests = TestRecommendationService()
        self._ml = MLPredictor(settings.model_dir)

    # -- repository and status queries -------------------------------------------------

    def register_repository(
        self, session: Session, request: RegisterRepositoryRequest
    ) -> RepositoryResponse:
        """Validate a local Git repository and persist its registration."""
        ref = self._repositories.register(request.display_name, request.path)
        add_repository(
            session,
            repository_id=ref.repository_id,
            display_name=ref.display_name,
            root_path=ref.root_path,
            default_branch=ref.default_branch,
        )
        return RepositoryResponse(
            repository_id=ref.repository_id,
            display_name=ref.display_name,
            root_path=ref.root_path,
            default_branch=ref.default_branch,
        )

    def clone_repository(
        self, session: Session, request: object
    ) -> RepositoryResponse:
        """Clone a public Git URL without login and persist its registration."""
        from impactmind.contracts.api import CloneRepositoryRequest

        req = CloneRepositoryRequest.model_validate(request)
        ref = self._repositories.clone(
            req.url,
            display_name=req.display_name,
            depth=req.depth,
        )
        add_repository(
            session,
            repository_id=ref.repository_id,
            display_name=ref.display_name,
            root_path=ref.root_path,
            default_branch=ref.default_branch,
        )
        return RepositoryResponse(
            repository_id=ref.repository_id,
            display_name=ref.display_name,
            root_path=ref.root_path,
            default_branch=ref.default_branch,
        )

    def pull_repository(self, session: Session, repository_id: UUID) -> RepositoryResponse:
        """Fast-forward pull the latest commits for a registered repository."""
        record = self._require_repository(session, repository_id)
        inspection = self._repositories.pull(record.root_path)
        if inspection.default_branch and inspection.default_branch != record.default_branch:
            record.default_branch = inspection.default_branch
            session.add(record)
            session.commit()
            session.refresh(record)
        return RepositoryResponse(
            repository_id=UUID(record.id),
            display_name=record.display_name,
            root_path=record.root_path,
            default_branch=record.default_branch,
        )

    def list_registered_repositories(self, session: Session) -> list[RepositoryResponse]:
        """Return all registered repositories, newest first."""
        return [
            RepositoryResponse(
                repository_id=UUID(record.id),
                display_name=record.display_name,
                root_path=record.root_path,
                default_branch=record.default_branch,
            )
            for record in list_repositories(session)
        ]

    def repository_history(self, session: Session, repository_id: UUID) -> tuple[CommitRef, ...]:
        """Return real commit history for a registered repository."""
        record = self._require_repository(session, repository_id)
        return self._repositories.history(record.root_path)

    def list_repository_files(self, session: Session, repository_id: UUID) -> list[str]:
        """Return sorted relative paths of supported source files in a registered repository."""
        record = self._require_repository(session, repository_id)
        return sorted(self._collect_sources(Path(record.root_path)).keys())

    def read_repository_file(
        self, session: Session, repository_id: UUID, file_path: str
    ) -> RepositoryFileResponse:
        """Read the UTF-8 content of a single file inside a registered repository."""
        record = self._require_repository(session, repository_id)
        clean_path, content = self._repositories.read_file_text(record.root_path, file_path)
        return RepositoryFileResponse(path=clean_path, content=content)

    def delete_repository(self, session: Session, repository_id: UUID) -> None:
        """Unregister a repository and delete its stored analyses from the database."""
        if not delete_repository_record(session, repository_id):
            raise RepositoryNotFoundError(f"Repository {repository_id} was not found")

    def delete_analysis(self, session: Session, analysis_id: UUID) -> None:
        """Delete one stored analysis run and its persisted AI state."""
        if not delete_analysis_run(session, analysis_id):
            raise AnalysisNotFoundError(f"Analysis {analysis_id} was not found")

    def status(self, session: Session, analysis_id: UUID) -> AnalysisStatusResponse:
        """Return live status for one analysis run."""
        record = get_analysis_run(session, analysis_id)
        if record is None:
            raise AnalysisNotFoundError(f"Analysis {analysis_id} was not found")
        return AnalysisStatusResponse.model_validate(analysis_run_to_status(record))

    def list_analyses(self, session: Session, limit: int = 100) -> list[AnalysisSummary]:
        """Return recent analysis summaries."""
        summaries: list[AnalysisSummary] = []
        for record in list_analysis_runs(session, limit=limit):
            summaries.append(
                AnalysisSummary(
                    analysis_id=UUID(record.id),
                    repository_id=UUID(record.repository_id),
                    status=AnalysisStatus(record.status),
                    risk_category=record.risk_category,
                    prediction_mode=record.prediction_mode,
                    changed_file_count=record.changed_file_count,
                    started_at=record.started_at,
                )
            )
        return summaries

    def result(self, session: Session, analysis_id: UUID) -> AnalysisResult:
        """Load a completed result for reports and detailed screens."""
        record = get_analysis_run(session, analysis_id)
        if record is None:
            raise AnalysisNotFoundError(f"Analysis {analysis_id} was not found")
        result = load_analysis_result(record)
        if result is None:
            raise AnalysisNotReadyError(f"Analysis {analysis_id} has no completed result")
        return result

    # -- execution ---------------------------------------------------------------------

    def create_analysis(
        self, session: Session, request: CreateAnalysisRequest
    ) -> AnalysisCreatedResponse:
        """Persist a queued analysis run and return its identifier immediately."""
        self._require_repository(session, request.repository_id)
        has_base = request.base_ref is not None
        has_target = request.target_ref is not None
        has_proposed = len(request.proposed_files) > 0
        if has_base != has_target:
            raise InvalidReferenceError(
                "base_ref and target_ref must be supplied together, or both omitted"
            )
        if has_proposed and (has_base or has_target):
            raise InvalidReferenceError(
                "proposed_files cannot be combined with base_ref or target_ref"
            )
        if has_proposed:
            self._validate_proposed_files(request.proposed_files)
        if has_base and request.base_ref is not None and request.target_ref is not None:
            validate_ref_string(request.base_ref)
            validate_ref_string(request.target_ref)
        if has_proposed:
            kind = ComparisonKind.PROPOSED_FILES
        elif has_base:
            kind = ComparisonKind.COMMITS
        else:
            kind = ComparisonKind.WORKING_TREE
        analysis_id = uuid4()
        create_analysis_run(
            session,
            analysis_id=analysis_id,
            repository_id=request.repository_id,
            comparison_kind=kind.value,
            base_commit=request.base_ref,
            target_commit=request.target_ref,
        )
        return AnalysisCreatedResponse(
            analysis_id=analysis_id,
            repository_id=request.repository_id,
            status=AnalysisStatus.QUEUED,
        )

    def execute(self, analysis_id: UUID, request: CreateAnalysisRequest) -> AnalysisResult:
        """Run the pipeline in its own session and persist success or failure."""
        with self._session_factory() as session:
            record = get_analysis_run(session, analysis_id)
            if record is None:
                raise AnalysisNotFoundError(f"Analysis {analysis_id} was not found")
            if request.repository_id != UUID(record.repository_id):
                raise InvalidReferenceError("Analysis request repository does not match the run")
            if request.base_ref is not None and request.target_ref is not None:
                request = request.model_copy(
                    update={
                        "base_ref": validate_ref_string(request.base_ref),
                        "target_ref": validate_ref_string(request.target_ref),
                    }
                )
            update_analysis_run(session, analysis_id, status=AnalysisStatus.RUNNING)
            timings: dict[str, int] = {}
            try:
                result, timings = self._run_pipeline(session, record, request)
                update_analysis_run(
                    session,
                    analysis_id,
                    status=AnalysisStatus.SUCCEEDED,
                    finished_at=datetime.now(UTC),
                    stage_timings_ms=timings,
                    result=result,
                    warnings=[item.model_dump(mode="json") for item in result.warnings],
                    limitations=list(result.limitations),
                    prediction_mode=result.prediction_mode.value,
                    risk_category=result.risk.category.value,
                    changed_file_count=len(result.changed_files),
                )
                logger.info("analysis completed", extra={"analysis_id": str(analysis_id)})
                return result
            except Exception as exc:
                update_analysis_run(
                    session,
                    analysis_id,
                    status=AnalysisStatus.FAILED,
                    finished_at=datetime.now(UTC),
                    stage_timings_ms=timings,
                    error_detail=str(exc)[:2000],
                )
                logger.exception("analysis failed", extra={"analysis_id": str(analysis_id)})
                raise

    def _run_pipeline(
        self, session: Session, record: AnalysisRunRecord, request: CreateAnalysisRequest
    ) -> tuple[AnalysisResult, dict[str, int]]:
        timings: dict[str, int] = {}
        repository = self._require_repository(session, request.repository_id)
        root = Path(repository.root_path)

        with self._stage(timings, "diff"):
            resolved = self._diff(repository, request)

        proposed_overrides = (
            self._validate_proposed_files(request.proposed_files)
            if request.proposed_files
            else None
        )

        return self._execute_stages(
            record=record,
            root=root,
            repository_id=request.repository_id,
            resolved=resolved,
            timings=timings,
            allow_ml=request.allow_ml,
            allowed_roots=self._settings.allowed_repo_root_paths,
            proposed_overrides=proposed_overrides,
        )

    def _execute_stages(
        self,
        *,
        record: AnalysisRunRecord,
        root: Path,
        repository_id: UUID,
        resolved: ResolvedDiff,
        timings: dict[str, int],
        allow_ml: bool,
        allowed_roots: tuple[Path, ...],
        proposed_overrides: Mapping[str, str] | None = None,
    ) -> tuple[AnalysisResult, dict[str, int]]:
        changed_files = self._changes.from_diff(resolved.payload)
        base_ref, target_ref = resolved.base, resolved.target

        with self._stage(timings, "parse"):
            if record.comparison_kind == ComparisonKind.COMMITS.value and target_ref is not None:
                sources = self._repositories.collect_sources_at_ref(
                    root,
                    target_ref.sha,
                    extensions=tuple(LANGUAGE_BY_EXTENSION),
                    max_files=self._settings.max_graph_nodes,
                    allowed_roots=allowed_roots,
                )
            else:
                sources = dict(self._collect_sources(root))
            for rel_path, new_content in (proposed_overrides or {}).items():
                if self._parsing.supports(rel_path):
                    sources[rel_path] = new_content
            parse_results = self._parsing.parse_files(sources)
            changed_paths = {
                path for change in changed_files for path in (change.path, change.old_path) if path
            }
            changed_symbols, fallback_file_paths = match_changed_symbols(
                changed_files, parse_results
            )

        with self._stage(timings, "graph"):
            graph = self._graphs.build(parse_results)
            changed_symbol_ids = tuple(symbol.symbol_id for symbol in changed_symbols)
            graph_file_paths = {n.file_path for n in graph.nodes()}
            file_paths = tuple(sorted(set(fallback_file_paths) & graph_file_paths))
            impacted = self._graphs.impact(
                graph, changed_symbol_ids=changed_symbol_ids, changed_file_paths=file_paths
            )
            snapshot = self._graphs.snapshot(graph)
            dependency_evidence = all_evidence(graph)
            node_ids = self._metric_node_ids(graph, changed_symbol_ids, file_paths)
            metrics = tuple(self._graphs.metrics(graph, node_id) for node_id in node_ids)

        with self._stage(timings, "features"):
            fn_complexity, cls_complexity = compute_changed_complexity(
                sources, changed_paths, changed_symbols
            )
            history_ref = (
                target_ref.sha
                if target_ref is not None
                else (base_ref.sha if base_ref is not None else "HEAD")
            )
            prior_entries = self._repositories.read_commit_file_log(
                root, ref=history_ref, limit=250
            )
            if target_ref is not None:
                prior_entries = tuple(
                    entry for entry in prior_entries if entry[0] != target_ref.sha
                )
            historical_commits = tuple(
                (author, touched) for _sha, author, touched in prior_entries
            )
            context = FeatureContext(
                changed_files=changed_files,
                changed_symbols=changed_symbols,
                metrics=metrics,
                impacted_count=len(impacted),
                function_complexity=fn_complexity,
                class_complexity=cls_complexity,
                historical_commits=historical_commits if historical_commits else None,
            )
            features = self._features.extract(context)

        with self._stage(timings, "risk"):
            warnings = self._collect_warnings(parse_results)
            limitations = self._collect_limitations(features)
            heuristic_assessment = self._risk.assess(features)
            prediction_mode = PredictionMode.HEURISTIC
            model_version: str | None = None
            assessment = heuristic_assessment
            ml_risk = None

            if self._settings.ml_enabled:
                try:
                    ml_output = self._ml.predict(features, self._settings.risk_thresholds)
                except ModelArtifactError as exc:
                    if allow_ml:
                        warnings.append(
                            Warning(
                                code="ML_FALLBACK",
                                severity=Severity.WARNING,
                                message=(
                                    f"ML prediction failed ({exc.message}); heuristic mode used."
                                ),
                                component="risk",
                            )
                        )
                    ml_output = None
                if ml_output is not None:
                    ml_assessment, ml_version = ml_output
                    ml_risk = ml_assessment.result
                    if allow_ml:
                        assessment = ml_assessment
                        model_version = ml_version
                        prediction_mode = PredictionMode.ML

            risk_explanation = RiskExplanation(
                factors=assessment.explanation.factors,
                category_reason=assessment.explanation.category_reason,
                uncertain_or_unavailable=tuple(limitations),
            )

        with self._stage(timings, "tests"):
            recommendations = self._tests.recommend(
                root,
                changed_files=changed_files,
                changed_symbols=changed_symbols,
                impacted=impacted,
                graph_snapshot=snapshot,
                allowed_roots=allowed_roots,
            )

        explanation = AnalysisExplanation(
            impacted=tuple(
                ImpactExplanation(
                    component_id=item.component_id,
                    why_affected=item.reason,
                    causing_edges=item.relation_path,
                    dependency_depth=item.depth,
                )
                for item in impacted
            ),
            risk=risk_explanation,
            limitations=tuple(limitations),
        )
        result = AnalysisResult(
            analysis_id=UUID(record.id),
            repository_id=repository_id,
            base_commit=base_ref,
            target_commit=target_ref,
            comparison_kind=ComparisonKind(record.comparison_kind),
            changed_files=changed_files,
            changed_symbols=changed_symbols,
            dependency_evidence=dependency_evidence,
            impacted_components=impacted,
            features=features,
            risk=assessment.result,
            heuristic_risk=heuristic_assessment.result,
            ml_risk=ml_risk,
            prediction_mode=prediction_mode,
            model_version=model_version,
            test_recommendations=recommendations,
            execution_status=AnalysisStatus.SUCCEEDED,
            started_at=record.started_at,
            finished_at=datetime.now(UTC),
            stage_timings_ms=timings,
            warnings=tuple(warnings),
            limitations=tuple(limitations),
            explanation=explanation,
            graph_snapshot=snapshot,
        )
        return result, timings

    # -- helpers -----------------------------------------------------------------------

    class _stage:
        """Tiny context manager that records elapsed milliseconds for one stage."""

        def __init__(self, timings: dict[str, int], name: str) -> None:
            self._timings = timings
            self._name = name

        def __enter__(self) -> None:
            self._started = time.perf_counter()

        def __exit__(self, *_: object) -> None:
            self._timings[self._name] = int((time.perf_counter() - self._started) * 1000)

    def _require_repository(self, session: Session, repository_id: UUID) -> RepositoryRecord:
        record = get_repository(session, repository_id)
        if record is None:
            raise RepositoryNotFoundError(f"Repository {repository_id} was not registered")
        return record

    def _validate_proposed_files(
        self, proposed_files: tuple[ProposedFileInput, ...]
    ) -> dict[str, str]:
        overrides: dict[str, str] = {}
        for item in proposed_files:
            clean_path = validate_relative_repo_path(item.path)
            if clean_path in overrides:
                raise InvalidReferenceError(f"Duplicate proposed file path: {clean_path}")
            raw = item.content.encode("utf-8", errors="replace")
            enforce_size(raw, self._settings.max_file_bytes, "proposed file")
            if b"\x00" in raw:
                raise InvalidReferenceError(f"Proposed file '{clean_path}' must be UTF-8 text")
            overrides[clean_path] = item.content
        return overrides

    def _diff(
        self, repository: RepositoryRecord, request: CreateAnalysisRequest
    ) -> ResolvedDiff:
        if request.proposed_files:
            return self._repositories.diff_proposed_files_with_refs(
                repository.root_path, request.proposed_files
            )
        if request.base_ref is not None and request.target_ref is not None:
            return self._repositories.diff_commits_with_refs(
                repository.root_path, request.base_ref, request.target_ref
            )
        return self._repositories.diff_working_tree_with_refs(
            repository.root_path, include_untracked=True
        )

    def _collect_sources(self, root: Path) -> Mapping[str, str]:
        """Read supported source files from the real repository, bounded by settings."""
        sources: dict[str, str] = {}
        for current, directories, filenames in os.walk(root):
            directories[:] = sorted(
                name
                for name in directories
                if name not in IGNORED_DIRECTORIES and not name.startswith(".")
            )
            directory = Path(current)
            for filename in sorted(filenames):
                path = directory / filename
                relative = path.relative_to(root).as_posix()
                if not self._parsing.supports(relative):
                    continue
                raw = path.read_bytes()
                if len(raw) > self._settings.max_file_bytes or b"\x00" in raw:
                    continue
                sources[relative] = raw.decode("utf-8", errors="replace")
                if len(sources) >= self._settings.max_graph_nodes:
                    return sources
        return sources

    @staticmethod
    def _metric_node_ids(
        graph: DiGraph,
        symbol_ids: tuple[str, ...],
        file_paths: tuple[str, ...],
    ) -> tuple[str, ...]:
        available = {node.node_id for node in graph.nodes()}
        candidates = set(symbol_ids)
        candidates.update(file_node_id(path) for path in file_paths)
        return tuple(sorted(candidates & available))

    @staticmethod
    def _collect_warnings(parse_results: tuple[ParseResult, ...]) -> list[Warning]:
        seen: set[tuple[str, str, str | None]] = set()
        warnings: list[Warning] = []
        for parsed in parse_results:
            for warning in parsed.errors:
                key = (warning.code, warning.message, warning.component)
                if key in seen:
                    continue
                seen.add(key)
                warnings.append(warning)
        return warnings

    @staticmethod
    def _collect_limitations(features: FeatureSet) -> list[str]:
        limitations: list[str] = []
        for name, feature in sorted(features.values.items()):
            if not feature.available and feature.reason_if_missing:
                limitations.append(f"{name}: {feature.reason_if_missing}")
        return limitations
