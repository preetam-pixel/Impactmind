"""Mine real Git commit history into IMPACTMIND features and train the ML risk model."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.orm import Session

from impactmind.contracts.features import FeatureContext
from impactmind.contracts.ml import MLModelMetadata, MLModelStatusResponse, MLTrainRequest
from impactmind.core.config import Settings
from impactmind.core.constants import IGNORED_DIRECTORIES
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

    def status(self) -> MLModelStatusResponse:
        """Return whether a trained ML model is present and its metadata."""
        return self._predictor.status()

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

        def _mine_into(root: Path, display_name: str) -> None:
            nonlocal total_commits_scanned
            commits_desc = self._repositories.history(root, limit=request.max_commits + 1)
            if len(commits_desc) < 2:
                if total_sources == 1:
                    raise InsufficientTrainingDataError(
                        f"Repository '{display_name}' only has {len(commits_desc)} commits; "
                        "need at least 17 commits to mine and split chronologically."
                    )
                return

            total_commits_scanned += len(commits_desc)
            commits = list(reversed(commits_desc))
            sources = self._collect_sources(root)
            parse_results = self._parsing.parse_files(sources)
            graph = self._graphs.build(parse_results)
            graph_node_ids = {node.node_id for node in graph.nodes()}
            graph_file_paths = {node.file_path for node in graph.nodes()}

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
                base = commits[idx - 1]
                target = commits[idx]
                resolved = self._repositories.diff_commits_with_refs(root, base.sha, target.sha)
                changed_files = self._changes.from_diff(resolved.payload)
                if not changed_files:
                    if target.sha in history_by_sha:
                        cumulative_history.append(history_by_sha[target.sha])
                    continue

                changed_paths = {
                    path for change in changed_files for path in (change.path, change.old_path) if path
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
                    sources, changed_paths, changed_symbols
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

        for record in records:
            source_names.append(record.display_name)
            _mine_into(Path(record.root_path), record.display_name)

        if target_urls:
            with self._repositories.clone_temporary(
                target_urls, depth=request.max_commits + 1
            ) as cloned_repos:
                for display_name, temp_root, safe_url in cloned_repos:
                    source_names.append(display_name)
                    cloned_urls.append(safe_url)
                    _mine_into(temp_root, display_name)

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

        return train_and_save_model(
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
