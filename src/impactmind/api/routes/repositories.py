"""Repository registration, cloning, pulling and inspection endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from impactmind.api.deps import AnalysisOrchestrator, get_db_session, get_orchestrator
from impactmind.contracts.api import (
    CloneRepositoryRequest,
    RegisterRepositoryRequest,
    RepositoryFileResponse,
    RepositoryResponse,
)
from impactmind.contracts.repository import CommitRef

router = APIRouter(prefix="/repositories", tags=["repositories"])


@router.post("", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
def register_repository(
    request: RegisterRepositoryRequest,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> RepositoryResponse:
    """Validate and register a local Git repository."""
    return orchestrator.register_repository(session, request)


@router.post("/clone", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
def clone_repository(
    request: CloneRepositoryRequest,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> RepositoryResponse:
    """Clone a public HTTP(S) Git repository without login and register it."""
    return orchestrator.clone_repository(session, request)


@router.post("/{repository_id}/pull", response_model=RepositoryResponse)
def pull_repository(
    repository_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> RepositoryResponse:
    """Pull the latest commits (fast-forward) for a registered repository."""
    return orchestrator.pull_repository(session, repository_id)


@router.get("", response_model=list[RepositoryResponse])
def list_repositories(
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> list[RepositoryResponse]:
    """List registered repositories."""
    return orchestrator.list_registered_repositories(session)


@router.get("/{repository_id}/history", response_model=list[CommitRef])
def repository_history(
    repository_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> list[CommitRef]:
    """Return real commit history for commit comparison selection."""
    return list(orchestrator.repository_history(session, repository_id))


@router.get("/{repository_id}/files", response_model=list[str])
def list_repository_files(
    repository_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> list[str]:
    """List supported source file paths inside a registered repository."""
    return orchestrator.list_repository_files(session, repository_id)


@router.get("/{repository_id}/file", response_model=RepositoryFileResponse)
def read_repository_file(
    repository_id: UUID,
    path: Annotated[str, Query(min_length=1, max_length=1024)],
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> RepositoryFileResponse:
    """Read the UTF-8 content of a file in a registered repository for pre-commit editing."""
    return orchestrator.read_repository_file(session, repository_id, path)


@router.delete("/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repository(
    repository_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
) -> None:
    """Unregister a repository and remove its stored analyses from SQLite."""
    orchestrator.delete_repository(session, repository_id)
