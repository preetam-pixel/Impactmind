"""Health and readiness endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from impactmind import APP_NAME, APP_VERSION
from impactmind.api.deps import get_current_settings
from impactmind.contracts.common import DatabaseStatus
from impactmind.contracts.health import HealthProbeResponse, HealthResponse, InfoResponse
from impactmind.core.config import Settings
from impactmind.core.constants import ANALYSIS_SCHEMA_VERSION, FEATURE_SCHEMA_VERSION
from impactmind.core.logging import get_logger
from impactmind.infra.db.base import check_database_health, get_db_session

router = APIRouter(tags=["health"])
logger = get_logger(__name__)


@router.get("/health/live", response_model=HealthProbeResponse)
def liveness() -> HealthProbeResponse:
    """Report that the process is running."""
    return HealthProbeResponse(status="ok", version=APP_VERSION)


@router.get("/health/ready", response_model=HealthResponse)
def readiness(
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> HealthResponse:
    """Report process and database readiness."""
    database_ok = check_database_health(session)
    if not database_ok:
        logger.warning("readiness check: database unavailable")
    return HealthResponse(
        status="ok" if database_ok else "degraded",
        version=APP_VERSION,
        database=DatabaseStatus.OK if database_ok else DatabaseStatus.UNAVAILABLE,
        environment=settings.environment,
        checked_at=datetime.now(UTC),
    )


@router.get("/info", response_model=InfoResponse)
def application_info(
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> InfoResponse:
    """Return application metadata and schema versions."""
    return InfoResponse(
        name=APP_NAME,
        version=APP_VERSION,
        analysis_schema_version=ANALYSIS_SCHEMA_VERSION,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        ai_configured=settings.ai_configured,
    )
