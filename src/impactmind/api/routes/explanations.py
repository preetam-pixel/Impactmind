"""Advisory AI explanation and grounded chat endpoints for a stored analysis."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from impactmind.api.deps import (
    AnalysisOrchestrator,
    get_current_settings,
    get_db_session,
    get_orchestrator,
)
from impactmind.contracts.ai import (
    AIChatHistory,
    AIChatMessage,
    AIChatRequest,
    AIChatResponse,
    AIExplanation,
)
from impactmind.core.config import Settings
from impactmind.infra.ai.service import AIExplanationService
from impactmind.infra.db.repositories import (
    clear_ai_chat_history,
    get_ai_chat_history,
    get_ai_explanation,
    save_ai_chat_history,
    save_ai_explanation,
)

router = APIRouter(prefix="/analyses", tags=["ai"])


@router.get("/{analysis_id}/explanation", response_model=AIExplanation | None)
def get_saved_explanation(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> AIExplanation | None:
    """Return a previously persisted AI explanation for a finished analysis, if any."""
    orchestrator.result(session, analysis_id)
    return get_ai_explanation(session, analysis_id)


@router.post("/{analysis_id}/explanation", response_model=AIExplanation)
def explain_analysis(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> AIExplanation:
    """Write and persist a short AI explanation for a finished analysis."""
    result = orchestrator.result(session, analysis_id)
    explanation = AIExplanationService(settings).explain(result)
    return save_ai_explanation(session, analysis_id, explanation)


@router.get("/{analysis_id}/chat", response_model=AIChatHistory)
def get_saved_chat_history(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> AIChatHistory:
    """Return persisted AI chat history for one finished analysis."""
    orchestrator.result(session, analysis_id)
    return get_ai_chat_history(session, analysis_id)


@router.post("/{analysis_id}/chat", response_model=AIChatResponse)
def chat_about_analysis(
    analysis_id: UUID,
    request: AIChatRequest,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> AIChatResponse:
    """Answer follow-up questions grounded in one finished analysis and persist chat turns."""
    result = orchestrator.result(session, analysis_id)
    response = AIExplanationService(settings).chat(result, request.messages)
    full_history = (*request.messages, AIChatMessage(role="assistant", content=response.reply))
    save_ai_chat_history(session, analysis_id, full_history, response.model)
    return response


@router.delete("/{analysis_id}/chat", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_chat_history(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> None:
    """Clear persisted AI chat messages for one analysis."""
    orchestrator.result(session, analysis_id)
    clear_ai_chat_history(session, analysis_id)
