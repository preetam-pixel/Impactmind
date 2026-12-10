"""API request and response contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from impactmind.contracts.common import AnalysisStatus, FrozenModel, PredictionMode, RiskCategory


class RegisterRepositoryRequest(FrozenModel):
    """Request body for registering a local repository."""

    display_name: str = Field(min_length=1, max_length=200)
    path: str = Field(min_length=1, max_length=4096)


class CloneRepositoryRequest(FrozenModel):
    """Request body for cloning a public Git repository URL without login."""

    url: str = Field(min_length=1, max_length=2048)
    display_name: str | None = Field(default=None, max_length=200)
    depth: int | None = Field(default=50, ge=1, le=5000)


class ProposedFileInput(FrozenModel):
    """A new or updated source file supplied for pre-commit analysis."""

    path: str = Field(min_length=1, max_length=1024)
    content: str = Field(max_length=2_000_000)


class RepositoryFileResponse(FrozenModel):
    """Relative file path and current text content in a registered repository."""

    path: str
    content: str


class CreateAnalysisRequest(FrozenModel):
    """Request body for starting an analysis."""

    repository_id: UUID
    base_ref: str | None = None
    target_ref: str | None = None
    proposed_files: tuple[ProposedFileInput, ...] = ()
    allow_ml: bool = True


class RepositoryResponse(FrozenModel):
    """A registered repository as exposed by the API."""

    repository_id: UUID
    display_name: str
    root_path: str
    default_branch: str | None = None


class AnalysisCreatedResponse(FrozenModel):
    """Immediate acknowledgement of a queued analysis run."""

    analysis_id: UUID
    repository_id: UUID
    status: AnalysisStatus


class AnalysisStatusResponse(FrozenModel):
    """Live status of one analysis run for dashboard polling."""

    analysis_id: UUID
    repository_id: UUID
    status: AnalysisStatus
    prediction_mode: PredictionMode | None = None
    risk_category: RiskCategory | None = None
    changed_file_count: int = 0
    started_at: datetime
    finished_at: datetime | None = None
    error_detail: str | None = None


ReportFormat = Literal["json", "csv"]


class ProblemDetail(FrozenModel):
    """RFC 9457-style error response."""

    type: str
    title: str
    status: int
    detail: str
    correlation_id: str
    code: str = "INTERNAL_ERROR"
    details: dict[str, object] = {}
