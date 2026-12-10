"""Small repository (data-access) helpers used by the orchestration layer."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from impactmind.contracts.ai import AIChatHistory, AIChatMessage, AIExplanation
from impactmind.contracts.analysis import AnalysisResult
from impactmind.contracts.common import AnalysisStatus
from impactmind.infra.db.models import AnalysisAIRecord, AnalysisRunRecord, RepositoryRecord


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def add_repository(
    session: Session,
    *,
    repository_id: UUID,
    display_name: str,
    root_path: str,
    default_branch: str | None = None,
) -> RepositoryRecord:
    """Insert a new repository record and commit it."""
    record = RepositoryRecord(
        id=str(repository_id),
        display_name=display_name,
        root_path=root_path,
        default_branch=default_branch,
        created_at=utc_now(),
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def get_repository(session: Session, repository_id: UUID) -> RepositoryRecord | None:
    """Fetch a registered repository by ID."""
    return session.get(RepositoryRecord, str(repository_id))


def list_repositories(session: Session) -> list[RepositoryRecord]:
    """List all registered local repositories, newest first."""
    statement = select(RepositoryRecord).order_by(RepositoryRecord.created_at.desc())
    return list(session.scalars(statement))


def delete_repository(session: Session, repository_id: UUID) -> bool:
    """Delete a registered repository record and its cascaded analyses."""
    record = get_repository(session, repository_id)
    if record is None:
        return False
    session.delete(record)
    session.commit()
    return True


def create_analysis_run(
    session: Session,
    *,
    analysis_id: UUID,
    repository_id: UUID,
    comparison_kind: str,
    base_commit: str | None = None,
    target_commit: str | None = None,
) -> AnalysisRunRecord:
    """Insert a queued analysis record before background execution starts."""
    record = AnalysisRunRecord(
        id=str(analysis_id),
        repository_id=str(repository_id),
        status=AnalysisStatus.QUEUED.value,
        comparison_kind=comparison_kind,
        base_commit=base_commit,
        target_commit=target_commit,
        changed_file_count=0,
        started_at=utc_now(),
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def get_analysis_run(session: Session, analysis_id: UUID) -> AnalysisRunRecord | None:
    """Fetch an analysis run by ID."""
    return session.get(AnalysisRunRecord, str(analysis_id))


def list_analysis_runs(session: Session, limit: int = 100) -> list[AnalysisRunRecord]:
    """List recent analysis runs, newest first."""
    return list(
        session.scalars(
            select(AnalysisRunRecord).order_by(AnalysisRunRecord.started_at.desc()).limit(limit)
        )
    )


def delete_analysis_run(session: Session, analysis_id: UUID) -> bool:
    """Delete an analysis run and any attached persisted AI state."""
    record = get_analysis_run(session, analysis_id)
    if record is None:
        return False
    session.delete(record)
    session.commit()
    return True


def update_analysis_run(
    session: Session,
    analysis_id: UUID,
    *,
    status: AnalysisStatus,
    finished_at: datetime | None = None,
    stage_timings_ms: dict[str, int] | None = None,
    result: Any = None,
    warnings: list[dict[str, Any]] | None = None,
    limitations: list[str] | None = None,
    prediction_mode: str | None = None,
    risk_category: str | None = None,
    changed_file_count: int | None = None,
    error_detail: str | None = None,
) -> AnalysisRunRecord | None:
    """Apply a terminal or intermediate update to one analysis run."""
    record = get_analysis_run(session, analysis_id)
    if record is None:
        return None
    record.status = status.value
    if finished_at is not None:
        record.finished_at = finished_at
    if stage_timings_ms is not None:
        record.stage_timings_json = json.dumps(stage_timings_ms, sort_keys=True)
    if result is not None:
        payload = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
        record.result_json = json.dumps(payload, sort_keys=True, default=str)
    if warnings is not None:
        record.warnings_json = json.dumps(warnings, sort_keys=True)
    if limitations is not None:
        record.limitations_json = json.dumps(limitations, sort_keys=True)
    if prediction_mode is not None:
        record.prediction_mode = prediction_mode
    if risk_category is not None:
        record.risk_category = risk_category
    if changed_file_count is not None:
        record.changed_file_count = changed_file_count
    if error_detail is not None:
        record.error_detail = error_detail
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def load_analysis_result(record: AnalysisRunRecord | None) -> AnalysisResult | None:
    """Deserialise a stored result, returning None when the run has no result yet."""
    if record is None or not record.result_json:
        return None
    return AnalysisResult.model_validate_json(record.result_json)


def analysis_run_to_status(record: AnalysisRunRecord) -> dict[str, Any]:
    """Build the typed status payload for one run without importing API layers."""
    return {
        "analysis_id": UUID(record.id),
        "repository_id": UUID(record.repository_id),
        "status": AnalysisStatus(record.status),
        "prediction_mode": record.prediction_mode,
        "risk_category": record.risk_category,
        "changed_file_count": record.changed_file_count,
        "started_at": record.started_at,
        "finished_at": record.finished_at,
        "error_detail": record.error_detail,
    }


def reconcile_interrupted_analyses(session: Session) -> int:
    """Fail runs left non-terminal by a process exit and return the number changed."""
    interrupted = tuple(
        session.scalars(
            select(AnalysisRunRecord).where(
                AnalysisRunRecord.status.in_(
                    (AnalysisStatus.QUEUED.value, AnalysisStatus.RUNNING.value)
                )
            )
        )
    )
    if not interrupted:
        return 0
    finished_at = utc_now()
    for record in interrupted:
        previous = record.status
        update_analysis_run(
            session,
            UUID(record.id),
            status=AnalysisStatus.FAILED,
            finished_at=finished_at,
            error_detail=(
                f"Analysis was interrupted by an application restart while status was "
                f"'{previous}'. Re-submit the analysis to retry."
            ),
        )
    return len(interrupted)


def _get_or_create_ai_record(session: Session, analysis_id: UUID) -> AnalysisAIRecord:
    record = session.get(AnalysisAIRecord, str(analysis_id))
    if record is None:
        record = AnalysisAIRecord(
            analysis_id=str(analysis_id),
            updated_at=utc_now(),
        )
    return record


def get_ai_explanation(session: Session, analysis_id: UUID) -> AIExplanation | None:
    """Load a previously saved AI explanation for one analysis, if present."""
    record = session.get(AnalysisAIRecord, str(analysis_id))
    if record is None or not record.explanation_json:
        return None
    return AIExplanation.model_validate_json(record.explanation_json)


def save_ai_explanation(
    session: Session, analysis_id: UUID, explanation: AIExplanation
) -> AIExplanation:
    """Persist or overwrite the AI explanation for one analysis."""
    record = _get_or_create_ai_record(session, analysis_id)
    record.explanation_json = explanation.model_dump_json()
    record.updated_at = utc_now()
    session.add(record)
    session.commit()
    return explanation


def get_ai_chat_history(session: Session, analysis_id: UUID) -> AIChatHistory:
    """Load persisted chat messages for one analysis."""
    record = session.get(AnalysisAIRecord, str(analysis_id))
    if record is None or not record.chat_messages_json:
        return AIChatHistory(analysis_id=analysis_id)
    raw = json.loads(record.chat_messages_json)
    messages = tuple(AIChatMessage.model_validate(item) for item in raw)
    return AIChatHistory(
        analysis_id=analysis_id,
        messages=messages,
        model=record.chat_model,
        updated_at=record.updated_at,
    )


def save_ai_chat_history(
    session: Session,
    analysis_id: UUID,
    messages: tuple[AIChatMessage, ...] | list[AIChatMessage],
    model: str | None,
) -> AIChatHistory:
    """Persist the full chat message list and model for one analysis."""
    record = _get_or_create_ai_record(session, analysis_id)
    serialised = [
        item.model_dump(mode="json") if isinstance(item, AIChatMessage) else item
        for item in messages
    ]
    record.chat_messages_json = json.dumps(serialised)
    record.chat_model = model
    record.updated_at = utc_now()
    session.add(record)
    session.commit()
    session.refresh(record)
    return AIChatHistory(
        analysis_id=analysis_id,
        messages=tuple(messages),
        model=record.chat_model,
        updated_at=record.updated_at,
    )


def clear_ai_chat_history(session: Session, analysis_id: UUID) -> None:
    """Clear stored chat messages for one analysis while keeping any saved explanation."""
    record = session.get(AnalysisAIRecord, str(analysis_id))
    if record is None:
        return
    record.chat_messages_json = None
    record.chat_model = None
    record.updated_at = utc_now()
    session.add(record)
    session.commit()
