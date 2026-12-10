"""Repository-management contracts."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from impactmind.contracts.common import FrozenModel


class RepositoryRef(FrozenModel):
    """A registered local Git repository."""

    repository_id: UUID
    display_name: str
    root_path: str
    default_branch: str | None = None


class CommitRef(FrozenModel):
    """A resolved Git commit."""

    sha: str
    short_sha: str
    message_summary: str
    authored_at: datetime
    parents: tuple[str, ...] = ()


class BranchRef(FrozenModel):
    """A local branch and the commit it points at."""

    name: str
    commit_sha: str
    is_current: bool


class RepositoryInspection(FrozenModel):
    """Observed state of a validated Git working tree."""

    root_path: str
    default_branch: str | None = None
    current_branch: str | None = None
    head: CommitRef | None = None
    branches: tuple[BranchRef, ...] = ()
    is_dirty: bool = False
