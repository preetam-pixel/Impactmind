"""Persistence layer integration tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from impactmind.contracts.common import AnalysisStatus
from impactmind.core.errors import DatabaseError
from impactmind.infra.db.base import check_database_health, require_database
from impactmind.infra.db.repositories import (
    add_repository,
    create_analysis_run,
    get_analysis_run,
    get_repository,
    list_analysis_runs,
    list_repositories,
)

pytestmark = pytest.mark.integration


def test_repository_can_be_registered_and_read(db_session: Session) -> None:
    repo_id = uuid4()
    record = add_repository(
        db_session,
        repository_id=repo_id,
        display_name="Demo",
        root_path="D:/PROJECTS/demo",
        default_branch="main",
    )
    assert record.id == str(repo_id)
    assert record.created_at.tzinfo is not None

    fetched = get_repository(db_session, repo_id)
    assert fetched is not None
    assert fetched.display_name == "Demo"
    assert [row.id for row in list_repositories(db_session)] == [str(repo_id)]


def test_analysis_run_lifecycle(db_session: Session) -> None:
    repo_id = uuid4()
    add_repository(db_session, repository_id=repo_id, display_name="Demo", root_path="/repo")
    analysis_id = uuid4()
    create_analysis_run(
        db_session,
        analysis_id=analysis_id,
        repository_id=repo_id,
        comparison_kind="commits",
        base_commit="a" * 40,
        target_commit="b" * 40,
    )
    run = get_analysis_run(db_session, analysis_id)
    assert run is not None
    assert run.status == AnalysisStatus.QUEUED.value
    assert run.base_commit == "a" * 40
    assert len(list_analysis_runs(db_session)) == 1


def test_database_health_check(db_session: Session) -> None:
    assert check_database_health(db_session) is True
    require_database(db_session)


def test_require_database_raises_when_query_fails() -> None:
    class BrokenSession:
        def execute(self, _: object) -> None:
            raise RuntimeError("connection lost")

    with pytest.raises(DatabaseError):
        require_database(BrokenSession())  # type: ignore[arg-type]


def test_utc_now_is_timezone_aware() -> None:
    from impactmind.infra.db.repositories import utc_now

    now: datetime = utc_now()
    assert now.tzinfo == UTC
