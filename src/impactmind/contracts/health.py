"""Health-check contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from impactmind.contracts.common import DatabaseStatus, FrozenModel


class HealthProbeResponse(FrozenModel):
    """Tiny response for the liveness probe."""

    status: Literal["ok"]
    version: str


class HealthResponse(FrozenModel):
    """Liveness/readiness response."""

    status: Literal["ok", "degraded"]
    version: str
    database: DatabaseStatus
    environment: str
    checked_at: datetime


class InfoResponse(FrozenModel):
    """Basic application metadata and schema versions."""

    name: str
    version: str
    analysis_schema_version: str
    feature_schema_version: str
    ai_configured: bool = False
