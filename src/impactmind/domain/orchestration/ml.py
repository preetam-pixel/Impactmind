"""Mine real Git commit history into IMPACTMIND features and train the ML risk model."""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.orm import Session

from impactmind.contracts.features import FeatureContext
from impactmind.contracts.ml import (
    MLModelMetadata,
    MLModelStatusResponse,
    MLTrainingProgress,
    MLTrainingStage,
    MLTrainRequest,
)
from impactmind.contracts.symbols import ParseResult
from impactmind.core.config import Settings
from impactmind.core.constants import IGNORED_DIRECTORIES, LANGUAGE_BY_EXTENSION
from impactmind.core.errors import InsufficientTrainingDataError, RepositoryNotFoundError
from impactmind.domain.changes.service import ChangeService
from impactmind.domain.features.service import FeatureService
from impactmind.domain.graph.builder import file_node_id
from impactmind.domain.graph.service import GraphService
from impactmind.domain.orchestration.analysis import (
    compute_changed_complexity,
    match_changed_symbols,
)
from impactmind.domain.parsing.service import ParsingService
from impactmind.domain.repository.service import RepositoryService
from impactmind.infra.db.repositories import get_repository
from impactmind.ml.pipeline import ML_FEATURE_NAMES, MLPredictor, train_and_save_model

_FIX_PATTERN = re.compile(
    r"\b(fix|fixes|fixed|bug|hotfix|patch|revert|reverted|error|crash|broken|regression|issue)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _CommitSample:
    changed_paths: set[str]
    message: str
    authored_at: datetime
    vector: list[float]


def _is_fix_commit(message: str) -> bool:
    return bool(_FIX_PATTERN.search(message))


_PROGRESS_LOCK = threading.Lock()
_PROGRESS_BY_MODEL_DIR: dict[str, MLTrainingProgress] = {}


class MLOrchestrator:
    """Coordinate Git-history mining, training and artifact status queries."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._repositories = RepositoryService(settings)
        self._changes = ChangeService(settings)
        self._parsing = ParsingService()
        self._graphs = GraphService(max_nodes=settings.max_graph_nodes)
        self._features = FeatureService()
        self._predictor = MLPredictor(settings.model_dir)
        self._progress_key = str(settings.model_dir.resolve())

    def status(self) -> MLModelStatusResponse:
        """Return whether a trained ML model is present and its metadata."""
        return self._predictor.status()

    def progress(self) -> MLTrainingProgress:
        """Return the latest training progress snapshot for this workspace."""
        with _PROGRESS_LOCK:
            current = _PROGRESS_BY_MODEL_DIR.get(self._progress_key)
        if current is not None:
            return current
        return MLTrainingProgress(updated_at=datetime.now(UTC))

    def _set_progress(
        self,
        *,
        active: bool,
        stage: MLTrainingStage,
        progress_percent: int,
        message: str,
        current_source: str | None = None,
        completed_sources: int = 0,
        total_sources: int = 0,
        current_commit: int = 0,
        total_commits: int = 0,
    ) -> None:
        snapshot = MLTrainingProgress(
            active=active,
            stage=stage,
            progress_percent=max(0, min(100, progress_percent)),
            message=message,
            current_source=current_source,
            completed_sources=completed_sources,
            total_sources=total_sources,
            current_commit=current_commit,
            total_commits=total_commits,
            updated_at=datetime.now(UTC),
        )
        with _PROGRESS_LOCK:
            _PROGRESS_BY_MODEL_DIR[self._progress_key] = snapshot

    def train_from_repository(
        self, session: Session, request: MLTrainRequest
    ) -> MLModelMetadata:
        """Mine commits from registered repositories and/or temporary Git URLs to train ML."""
        target_ids = request.resolved_repository_ids
        target_urls = request.resolved_repository_urls
        records = []
        for repo_id in target_ids:
            record = get_repository(session, repo_id)
            if record is None:
                raise RepositoryNotFoundError(f"Repository {repo_id} was not registered")
            records.append(record)

        combined_labeled: list[tuple[datetime, list[float], int]] = []
        total_commits_scanned = 0
        lookahead = request.lookahead_commits
        source_names: list[str] = []
        cloned_urls: list[str] = []

        total_sources = len(records) + len(target_urls)
        mine_start = 25 if target_urls else 5
        mine_span = 85 - mine_start
        mined_sources = 0

        self._set_progress(
            active=True,
            stage="cloning" if target_urls else "mining",
            progress_percent=2,
            message="Preparing ML training environment…",
            completed_sources=0,
            total_sources=total_sources,
        )

        def _mine_into(root: Path, display_name: str, source_index: int) -> None:
            nonlocal total_commits_scanned, mined_sources
            commits_desc = self._repositories.history(root, limit=request.max_commits + 1)
            if len(commits_desc) < 2:
                if total_sources == 1:
                    raise InsufficientTrainingDataError(
                        f"Repository '{display_name}' only has {len(commits_desc)} commits; "
                        "need at least 17 commits to mine and split chronologically."
                    )
                mined_sources += 1
                return

            total_commits_scanned += len(commits_desc)
            commits = list(reversed(commits_desc))
            total_steps = max(1, len(commits) - 1)
            self._set_progress(
                active=True,
                stage="mining",
                progress_percent=mine_start
                + int((source_index / max(1, total_sources)) * mine_span),
                message=f"Parsing dependency graph for {display_name}…",
                current_source=display_name,
                completed_sources=source_index,
                total_sources=total_sources,
                current_commit=0,
                total_commits=total_steps,
            )

            extensions = tuple(LANGUAGE_BY_EXTENSION)
            blob_source_cache: dict[str, str | None] = {}
            parse_cache: dict[tuple[str, str], ParseResult] = {}

            history_log = self._repositories.read_commit_file_log(
                root, ref=commits[-1].sha, limit=request.max_commits + 200
            )
            history_by_sha = {
                sha: (author, touched) for sha, author, touched in history_log
            }
            cumulative_history: list[tuple[str, tuple[str, ...]]] = []
            if commits[0].sha in history_by_sha:
                cumulative_history.append(history_by_sha[commits[0].sha])

            repo_samples: list[_CommitSample] = []
            for idx in range(1, len(commits)):
                fraction = (source_index + (idx / total_steps)) / max(1, total_sources)
                self._set_progress(
                    active=True,
                    stage="mining",
                    progress_percent=mine_start + int(fraction * mine_span),
                    message=f"Mining {display_name} · commit {idx}/{total_steps}",
                    current_source=display_name,
                    completed_sources=source_index,
                    total_sources=total_sources,
                    current_commit=idx,
                    total_commits=total_steps,
                )
                base = commits[idx - 1]
                target = commits[idx]
                resolved = self._repositories.diff_commits_with_refs(root, base.sha, target.sha)
                changed_files = self._changes.from_diff(resolved.payload)
                if not changed_files:
                    if target.sha in history_by_sha:
                        cumulative_history.append(history_by_sha[target.sha])
                    continue

                entries = self._repositories.list_tree_blobs(
                    root,
                    target.sha,
                    extensions=extensions,
                    max_files=self._settings.max_graph_nodes,
                )
                commit_sources: dict[str, str] = {}
                commit_parse_list: list[ParseResult] = []
                for rel_path, blob_sha, _size in entries:
                    if blob_sha not in blob_source_cache:
                        blob_source_cache[blob_sha] = self._repositories.read_blob_text(
                            root, blob_sha
                        )
                    text = blob_source_cache[blob_sha]
                    if text is None:
                        continue
                    commit_sources[rel_path] = text
                    cache_key = (rel_path, blob_sha)
                    if cache_key not in parse_cache:
                        parse_cache[cache_key] = self._parsing.parse_file(rel_path, text)
                    commit_parse_list.append(parse_cache[cache_key])

                parse_results = tuple(commit_parse_list)
                graph = self._graphs.build(parse_results)
                graph_node_ids = {node.node_id for node in graph.nodes()}
                graph_file_paths = {node.file_path for node in graph.nodes()}

                changed_paths = {
                    path
                    for change in changed_files
                    for path in (change.path, change.old_path)
                    if path
                }
                changed_symbols, fallback_paths = match_changed_symbols(
                    changed_files, parse_results
                )
                changed_symbol_ids = tuple(symbol.symbol_id for symbol in changed_symbols)
                file_paths = tuple(sorted(set(fallback_paths) & graph_file_paths))
                impacted = self._graphs.impact(
                    graph, changed_symbol_ids=changed_symbol_ids, changed_file_paths=file_paths
                )
                candidate_nodes = set(changed_symbol_ids)
                candidate_nodes.update(file_node_id(path) for path in file_paths)
                node_ids = tuple(sorted(candidate_nodes & graph_node_ids))
                metrics = tuple(self._graphs.metrics(graph, node_id) for node_id in node_ids)

                fn_complexity, cls_complexity = compute_changed_complexity(
                    commit_sources, changed_paths, changed_symbols
                )
                context = FeatureContext(
                    changed_files=changed_files,
                    changed_symbols=changed_symbols,
                    metrics=metrics,
                    impacted_count=len(impacted),
                    function_complexity=fn_complexity,
                    class_complexity=cls_complexity,
                    historical_commits=tuple(cumulative_history) if cumulative_history else None,
                )
                features = self._features.extract(context)
                repo_samples.append(
                    _CommitSample(
                        changed_paths=changed_paths,
                        message=target.message_summary,
                        authored_at=target.authored_at,
                        vector=features.vector(ML_FEATURE_NAMES),
                    )
                )
                if target.sha in history_by_sha:
                    cumulative_history.append(history_by_sha[target.sha])

            for idx, sample in enumerate(repo_samples):
                window = repo_samples[idx + 1 : idx + 1 + lookahead]
                risky = any(
                    _is_fix_commit(future.message)
                    and bool(sample.changed_paths & future.changed_paths)
                    for future in window
                )
                combined_labeled.append((sample.authored_at, sample.vector, 1 if risky else 0))
            mined_sources += 1

        try:
            source_idx = 0
            for record in records:
                source_names.append(record.display_name)
                _mine_into(Path(record.root_path), record.display_name, source_idx)
                source_idx += 1

            if target_urls:
                def _on_clone(idx: int, total: int, name: str) -> None:
                    self._set_progress(
                        active=True,
                        stage="cloning",
                        progress_percent=4 + int((idx / max(1, total)) * 20),
                        message=f"Cloning {name} ({idx + 1}/{total}) into sandbox…",
                        current_source=name,
                        completed_sources=idx,
                        total_sources=total_sources,
                    )

                with self._repositories.clone_temporary(
                    target_urls,
                    depth=request.max_commits + 1,
                    on_source_start=_on_clone,
                ) as cloned_repos:
                    for display_name, temp_root, safe_url in cloned_repos:
                        source_names.append(display_name)
                        cloned_urls.append(safe_url)
                        _mine_into(temp_root, display_name, source_idx)
                        source_idx += 1

            combined_labeled.sort(key=lambda item: item[0])
            rows = [item[1] for item in combined_labeled]
            labels = [item[2] for item in combined_labeled]

            repo_ids = tuple(UUID(record.id) for record in records)
            primary_id = (
                repo_ids[0]
                if repo_ids
                else uuid5(NAMESPACE_URL, "|".join(cloned_urls))
            )
            repo_names = tuple(source_names)
            combined_name = repo_names[0] if len(repo_names) == 1 else " + ".join(repo_names)

            self._set_progress(
                active=True,
                stage="evaluating",
                progress_percent=88,
                message=f"Cross-validating & fitting classifier across {len(rows)} samples…",
                completed_sources=total_sources,
                total_sources=total_sources,
            )

            metadata = train_and_save_model(
                rows=rows,
                labels=labels,
                model_dir=self._settings.model_dir,
                repository_id=primary_id,
                repository_name=combined_name,
                repository_ids=repo_ids,
                repository_names=repo_names,
                repository_urls=tuple(cloned_urls),
                commit_count_scanned=max(1, total_commits_scanned),
                label_strategy=f"szz_lookahead_{lookahead}_fix_commits",
                algorithm=request.algorithm,
            )
            self._set_progress(
                active=False,
                stage="succeeded",
                progress_percent=100,
                message=f"Trained {metadata.algorithm} model (v{metadata.model_version})",
                completed_sources=total_sources,
                total_sources=total_sources,
            )
            return metadata
        except Exception as exc:
            self._set_progress(
                active=False,
                stage="failed",
                progress_percent=0,
                message=str(exc)[:240] or "ML training failed",
                completed_sources=mined_sources,
                total_sources=total_sources,
            )
            raise

    def _collect_sources(self, root: Path) -> dict[str, str]:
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
