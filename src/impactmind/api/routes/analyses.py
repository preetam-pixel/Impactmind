"""Analysis execution, status polling and result access endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from impactmind.api.deps import AnalysisOrchestrator, get_db_session, get_orchestrator
from impactmind.contracts.analysis import AnalysisResult, AnalysisSummary
from impactmind.contracts.api import (
    AnalysisCreatedResponse,
    AnalysisStatusResponse,
    CreateAnalysisRequest,
)

router = APIRouter(prefix="/analyses", tags=["analyses"])


@router.post("", response_model=AnalysisCreatedResponse, status_code=status.HTTP_202_ACCEPTED)
def create_analysis(
    request: CreateAnalysisRequest,
    background_tasks: BackgroundTasks,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> AnalysisCreatedResponse:
    """Queue a real analysis and return its identifier for status polling."""
    created = orchestrator.create_analysis(session, request)
    background_tasks.add_task(orchestrator.execute, created.analysis_id, request)
    return created


@router.get("", response_model=list[AnalysisSummary])
def list_analyses(
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AnalysisSummary]:
    """List recent analysis runs for the history screen."""
    return orchestrator.list_analyses(session, limit=limit)


@router.get("/{analysis_id}", response_model=AnalysisStatusResponse)
def get_analysis_status(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> AnalysisStatusResponse:
    """Return live execution status for one analysis."""
    return orchestrator.status(session, analysis_id)


@router.get("/{analysis_id}/result", response_model=AnalysisResult)
def get_analysis_result(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> AnalysisResult:
    """Return the complete unified result for detailed dashboard screens."""
    return orchestrator.result(session, analysis_id)


@router.delete("/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_analysis(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> None:
    """Delete one stored analysis run."""
    orchestrator.delete_analysis(session, analysis_id)
