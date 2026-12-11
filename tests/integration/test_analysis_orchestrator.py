"""Orchestration integration evidence: real Git, real parsing, real persistence."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from fixtures.git_helpers import commit_file, git, init_repo, write_file
from impactmind.contracts.api import (
    CreateAnalysisRequest,
    ProposedFileInput,
    RegisterRepositoryRequest,
)
from impactmind.contracts.common import AnalysisStatus, ChangeType, ComparisonKind, PredictionMode
from impactmind.core.config import Settings
from impactmind.core.errors import GitCommandError
from impactmind.domain.orchestration.analysis import AnalysisOrchestrator

pytestmark = pytest.mark.integration


@pytest.fixture
def analysis_repo(settings: Settings) -> tuple[Path, str, str]:
    root = settings.allowed_repo_root_paths[0] / "integration-sample"
    init_repo(root)
    base = commit_file(root, "app.py", "def helper():\n    return 1\n", "add helper")
    commit_file(
        root,
        "cli.py",
        "from app import helper\n\ndef main():\n    return helper()\n",
        "add caller",
    )
    commit_file(
        root,
        "tests/test_app.py",
        "from app import helper\n\ndef test_helper():\n    assert helper() == 1\n",
        "add test",
    )
    target = commit_file(
        root, "app.py", "def helper():\n    return 2\n", "change helper"
    )
    return root, base, target


def _orchestrator(settings: Settings) -> AnalysisOrchestrator:
    return AnalysisOrchestrator(settings)


def _register(
    orchestrator: AnalysisOrchestrator, session: Session, root: Path
) -> str:
    response = orchestrator.register_repository(
        session,
        RegisterRepositoryRequest(display_name="Integration", path=str(root)),
    )
    return str(response.repository_id)


def test_orchestrator_runs_real_pipeline_and_persists_status(
    settings: Settings, db_session: Session, analysis_repo: tuple[Path, str, str]
) -> None:
    root, base, target = analysis_repo
    orchestrator = _orchestrator(settings)
    repository_id = _register(orchestrator, db_session, root)
    request = CreateAnalysisRequest(
        repository_id=UUID(repository_id),
        base_ref=base,
        target_ref=target,
    )
    created = orchestrator.create_analysis(db_session, request)
    assert orchestrator.status(db_session, created.analysis_id).status is AnalysisStatus.QUEUED

    result = orchestrator.execute(created.analysis_id, request)
    status = orchestrator.status(db_session, created.analysis_id)

    assert status.status is AnalysisStatus.SUCCEEDED
    assert status.prediction_mode is PredictionMode.HEURISTIC
    assert status.changed_file_count == len(result.changed_files)
    assert status.changed_file_count >= 1
    assert status.finished_at is not None
    assert result.base_commit is not None and result.base_commit.sha == base
    assert result.target_commit is not None and result.target_commit.sha == target
    assert {"parse", "graph", "features", "risk", "tests", "diff"} <= set(
        result.stage_timings_ms
    )
    assert any(change.path == "app.py" for change in result.changed_files)
    assert result.test_recommendations
    assert all(item.executed is False for item in result.test_recommendations)
    assert orchestrator.result(db_session, created.analysis_id) == result
    # Prior commits exist across the diffed files, so git churn and ownership are populated.
    assert result.features.values["change_frequency"].available is True
    assert result.features.values["change_frequency"].value == 3.0
    assert result.features.values["code_ownership"].available is True
    assert result.features.values["code_ownership"].value == 1.0
    assert result.heuristic_risk == result.risk
    assert result.ml_risk is None


def test_hunk_to_symbol_matching_isolates_touched_function(
    settings: Settings, db_session: Session
) -> None:
    root = settings.allowed_repo_root_paths[0] / "hunk-precision"
    init_repo(root)
    pre_target = commit_file(
        root,
        "services.py",
        (
            "def alpha(x):\n"
            "    return x + 1\n\n"
            "def use_alpha(v):\n"
            "    return alpha(v)\n\n"
            "def beta(x):\n"
            "    return x + 2\n\n"
            "def use_beta(v):\n"
            "    return beta(v)\n"
        ),
        "add alpha, beta and callers",
    )
    target = commit_file(
        root,
        "services.py",
        (
            "def alpha(x):\n"
            "    return x + 1\n\n"
            "def use_alpha(v):\n"
            "    return alpha(v)\n\n"
            "def beta(x):\n"
            "    return x * 10\n\n"
            "def use_beta(v):\n"
            "    return beta(v)\n"
        ),
        "modify only beta",
    )

    orchestrator = _orchestrator(settings)
    repo_id = _register(orchestrator, db_session, root)
    req = CreateAnalysisRequest(repository_id=UUID(repo_id), base_ref=pre_target, target_ref=target)
    created = orchestrator.create_analysis(db_session, req)
    result = orchestrator.execute(created.analysis_id, req)

    changed_names = {sym.name for sym in result.changed_symbols}
    assert changed_names == {"beta"}
    assert "alpha" not in changed_names
    assert result.features.values["changed_functions"].value == 1.0

    impacted_labels = {item.component_label for item in result.impacted_components}
    assert "services.use_beta" in impacted_labels
    assert "services.use_alpha" not in impacted_labels


def test_failed_execution_is_persisted_as_failed(
    settings: Settings, db_session: Session, analysis_repo: tuple[Path, str, str]
) -> None:
    root, base, _ = analysis_repo
    orchestrator = _orchestrator(settings)
    repository_id = _register(orchestrator, db_session, root)
    request = CreateAnalysisRequest(
        repository_id=UUID(repository_id),
        base_ref=base,
        target_ref="ref-that-does-not-exist",
    )
    created = orchestrator.create_analysis(db_session, request)

    with pytest.raises(GitCommandError):
        orchestrator.execute(created.analysis_id, request)

    status = orchestrator.status(db_session, created.analysis_id)
    assert status.status is AnalysisStatus.FAILED
    assert status.error_detail
    with pytest.raises(Exception) as exc_info:
        orchestrator.result(db_session, created.analysis_id)
    assert getattr(exc_info.value, "code", None) == "ANALYSIS_NOT_READY"


def test_pre_commit_proposed_files_analyze_without_committing(
    settings: Settings, db_session: Session, analysis_repo: tuple[Path, str, str]
) -> None:
    root, _, _ = analysis_repo
    orchestrator = _orchestrator(settings)
    repository_id = _register(orchestrator, db_session, root)

    request = CreateAnalysisRequest(
        repository_id=UUID(repository_id),
        proposed_files=(
            ProposedFileInput(
                path="app.py",
                content="def helper():\n    return 99\n",
            ),
            ProposedFileInput(
                path="invoice.py",
                content=(
                    "from app import helper\n\n"
                    "def calculate_total(qty):\n"
                    "    return qty * helper()\n"
                ),
            ),
        ),
    )
    created = orchestrator.create_analysis(db_session, request)
    result = orchestrator.execute(created.analysis_id, request)

    assert result.comparison_kind is ComparisonKind.PROPOSED_FILES
    changed = {c.path: c.change_type for c in result.changed_files}
    assert changed["app.py"] is ChangeType.MODIFIED
    assert changed["invoice.py"] is ChangeType.ADDED
    symbol_names = {sym.name for sym in result.changed_symbols}
    assert {"helper", "calculate_total"} <= symbol_names
    impacted_labels = {item.component_label for item in result.impacted_components}
    assert "cli.py" in impacted_labels or "cli" in impacted_labels
    assert git(root, "status", "--porcelain") == ""


def test_working_tree_analysis_includes_untracked_files_before_commit(
    settings: Settings, db_session: Session, analysis_repo: tuple[Path, str, str]
) -> None:
    root, _, _ = analysis_repo
    write_file(
        root,
        "draft_report.py",
        "from app import helper\n\ndef render_draft():\n    return helper()\n",
    )
    orchestrator = _orchestrator(settings)
    repository_id = _register(orchestrator, db_session, root)
    request = CreateAnalysisRequest(repository_id=UUID(repository_id))
    created = orchestrator.create_analysis(db_session, request)
    result = orchestrator.execute(created.analysis_id, request)

    assert result.comparison_kind is ComparisonKind.WORKING_TREE
    assert any(
        c.path == "draft_report.py" and c.change_type is ChangeType.ADDED
        for c in result.changed_files
    )


def test_commit_analysis_parses_target_commit_snapshot_instead_of_working_tree(
    settings: Settings, db_session: Session
) -> None:
    root = settings.allowed_repo_root_paths[0] / "historical-snapshot"
    init_repo(root)
    c1 = commit_file(
        root,
        "engine.py",
        "def legacy_calc(x):\n    return x + 1\n",
        "initial legacy_calc",
    )
    c2 = commit_file(
        root,
        "engine.py",
        "def legacy_calc(x):\n    if x < 0:\n        return 0\n    return x + 2\n",
        "update legacy_calc",
    )
    # Subsequent commit deletes legacy_calc and replaces it with modern_calc at HEAD,
    # and an uncommitted working-tree file adds noise.
    commit_file(
        root,
        "engine.py",
        "def modern_calc(x):\n    return x * 10\n",
        "replace legacy_calc with modern_calc",
    )
    write_file(root, "engine.py", "def broken_uncommitted(\n")

    orchestrator = _orchestrator(settings)
    repository_id = _register(orchestrator, db_session, root)
    req = CreateAnalysisRequest(repository_id=UUID(repository_id), base_ref=c1, target_ref=c2)
    created = orchestrator.create_analysis(db_session, req)
    result = orchestrator.execute(created.analysis_id, req)

    changed_names = {sym.name for sym in result.changed_symbols}
    assert changed_names == {"legacy_calc"}
    assert "modern_calc" not in changed_names
    assert not result.warnings
    assert result.features.values["function_complexity"].available is True
