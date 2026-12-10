"""FastAPI dependency providers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from impactmind.core.config import Settings, get_settings
from impactmind.domain.orchestration.analysis import AnalysisOrchestrator
from impactmind.domain.orchestration.ml import MLOrchestrator
from impactmind.infra.db.base import get_db_session


def get_current_settings(request: Request) -> Settings:
    """Return the settings bound to the application instance."""
    configured = getattr(request.app.state, "settings", None)
    if isinstance(configured, Settings):
        return configured
    return get_settings()


def get_orchestrator(
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> AnalysisOrchestrator:
    """Build an orchestrator for the current request settings."""
    return AnalysisOrchestrator(settings)


def get_ml_orchestrator(
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> MLOrchestrator:
    """Build an ML orchestrator for model status and Git-history training."""
    return MLOrchestrator(settings)


__all__ = [
    "AnalysisOrchestrator",
    "MLOrchestrator",
    "Session",
    "get_current_settings",
    "get_db_session",
    "get_ml_orchestrator",
    "get_orchestrator",
]
