"""ML model status and Git-history training endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from impactmind.api.deps import MLOrchestrator, get_db_session, get_ml_orchestrator
from impactmind.contracts.ml import (
    MLModelMetadata,
    MLModelStatusResponse,
    MLTrainingProgress,
    MLTrainRequest,
)

router = APIRouter(prefix="/ml", tags=["ml"])


@router.get("/status", response_model=MLModelStatusResponse)
def ml_status(
    ml: Annotated[MLOrchestrator, Depends(get_ml_orchestrator)],
) -> MLModelStatusResponse:
    """Return whether a trained ML risk model is available and its metrics."""
    return ml.status()


@router.get("/progress", response_model=MLTrainingProgress)
def ml_training_progress(
    ml: Annotated[MLOrchestrator, Depends(get_ml_orchestrator)],
) -> MLTrainingProgress:
    """Return live progress for any in-flight or recent ML training run."""
    return ml.progress()


@router.post("/train", response_model=MLModelMetadata)
def train_ml_model(
    request: MLTrainRequest,
    session: Annotated[Session, Depends(get_db_session)],
    ml: Annotated[MLOrchestrator, Depends(get_ml_orchestrator)],
) -> MLModelMetadata:
    """Mine commit history from one or more registered repositories and fit the ML classifier."""
    return ml.train_from_repository(session, request)
