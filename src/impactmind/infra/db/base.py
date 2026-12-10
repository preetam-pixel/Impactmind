"""SQLAlchemy engine and session lifecycle for SQLite."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from impactmind.core.config import get_settings
from impactmind.core.errors import DatabaseError


@lru_cache(maxsize=8)
def get_engine(database_url: str) -> Engine:
    """Return a cached engine for a database URL, creating SQLite parent directories."""
    url = make_url(database_url)
    backend = url.get_backend_name()
    connect_args: dict[str, object] = {}

    if backend == "sqlite":
        if url.database and url.database != ":memory:":
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        connect_args["check_same_thread"] = False

    engine = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if backend == "sqlite":
        _enable_sqlite_foreign_keys(engine)
    return engine


def _enable_sqlite_foreign_keys(engine: Engine) -> None:
    """Make SQLite enforce declared foreign keys, including cascades."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _: Any) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()


def get_default_engine() -> Engine:
    """Return the engine for the configured database."""
    return get_engine(get_settings().database_url)


@lru_cache(maxsize=8)
def get_session_factory(database_url: str) -> sessionmaker[Session]:
    """Return a session factory for a database URL."""
    return sessionmaker(bind=get_engine(database_url), expire_on_commit=False, autoflush=False)


def get_db_session() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    session = get_session_factory(get_settings().database_url)()
    try:
        yield session
    finally:
        session.close()


def check_database_health(session: Session) -> bool:
    """Return True when a trivial query succeeds, False otherwise."""
    try:
        session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def require_database(session: Session) -> None:
    """Raise a typed error when the database is unreachable."""
    if not check_database_health(session):
        raise DatabaseError("Database connection check failed")


def init_database(database_url: str) -> None:
    """Create tables if they do not exist yet."""
    from impactmind.infra.db.models import Base

    Base.metadata.create_all(bind=get_engine(database_url))


def create_all_for_testing(engine: Engine) -> None:
    """Create all tables directly for isolated test databases."""
    from impactmind.infra.db.models import Base

    Base.metadata.create_all(bind=engine)
