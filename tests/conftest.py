"""Shared pytest fixtures for IMPACTMIND tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from impactmind.api.main import create_app
from impactmind.core.config import Settings, get_settings, reload_settings
from impactmind.infra.db.base import (
    create_all_for_testing,
    get_db_session,
    get_engine,
    get_session_factory,
)


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Settings]:
    """Isolated settings pointing at temporary storage."""
    monkeypatch.setenv("IMPACTMIND_ENVIRONMENT", "test")
    monkeypatch.setenv("IMPACTMIND_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("IMPACTMIND_ALLOWED_REPO_ROOTS", str(tmp_path / "repos"))
    monkeypatch.setenv("IMPACTMIND_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("IMPACTMIND_LOG_LEVEL", "INFO")
    monkeypatch.setenv("IMPACTMIND_LOG_JSON", "true")
    monkeypatch.setenv("IMPACTMIND_AI_ENABLED", "false")
    monkeypatch.setenv("IMPACTMIND_AI_MODEL", "")
    monkeypatch.setenv("IMPACTMIND_AI_API_KEY", "")
    (tmp_path / "repos").mkdir(exist_ok=True)

    configured = reload_settings()
    yield configured

    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()


@pytest.fixture
def db_engine(settings: Settings) -> Iterator[Engine]:
    """Per-test SQLite engine with the full schema and foreign keys enforced."""
    engine = get_engine(settings.database_url)
    create_all_for_testing(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """A database session backed by the test engine."""
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(settings: Settings, db_engine: Engine) -> Iterator[TestClient]:
    """FastAPI test client with database dependency overridden to the test DB."""

    def override_session() -> Iterator[Session]:
        factory = get_session_factory(settings.database_url)
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app(settings)
    app.dependency_overrides[get_db_session] = override_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
