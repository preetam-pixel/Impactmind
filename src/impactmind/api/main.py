"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from impactmind import APP_NAME, APP_VERSION
from impactmind.api.errors import install_exception_handlers
from impactmind.api.routes.analyses import router as analyses_router
from impactmind.api.routes.explanations import router as explanations_router
from impactmind.api.routes.health import router as health_router
from impactmind.api.routes.ml import router as ml_router
from impactmind.api.routes.reports import router as reports_router
from impactmind.api.routes.repositories import router as repositories_router
from impactmind.core.config import Settings, get_settings
from impactmind.core.logging import configure_logging, get_logger, set_correlation_id
from impactmind.infra.db.base import get_session_factory, init_database
from impactmind.infra.db.repositories import reconcile_interrupted_analyses

logger = get_logger(__name__)

_DEFAULT_FRONTEND_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
_RESERVED_PREFIXES = ("/api", "/health", "/info", "/docs", "/redoc", "/openapi.json", "/_test")


def _resolve_spa_asset(dist_dir: Path, request_path: str) -> Path | None:
    """Return a static asset inside dist_dir or its index.html fallback when built."""
    index_file = dist_dir / "index.html"
    if not index_file.is_file():
        return None
    dist_resolved = dist_dir.resolve()
    rel = request_path.lstrip("/")
    if rel:
        candidate = (dist_resolved / rel).resolve()
        try:
            is_inside = candidate.is_relative_to(dist_resolved)
        except AttributeError:  # pragma: no cover - Python <3.9 guard
            is_inside = False
        if is_inside and candidate.is_file():
            return candidate
    return index_file


def create_app(
    settings: Settings | None = None,
    *,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    """Build the FastAPI application with middleware, handlers and core routers."""
    settings = settings or get_settings()
    dist_dir = frontend_dist_dir or _DEFAULT_FRONTEND_DIST

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings, force=settings.environment in {"test", "ci"})
        init_database(settings.database_url)
        with get_session_factory(settings.database_url)() as session:
            recovered = reconcile_interrupted_analyses(session)
        logger.info(
            "application started",
            extra={"environment": settings.environment, "recovered_analyses": recovered},
        )
        if recovered:
            logger.warning(
                "marked interrupted analyses as failed", extra={"count": recovered}
            )
        yield
        logger.info("application stopped")

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="Lightweight code-change impact analysis and heuristic regression risk",
        lifespan=lifespan,
    )
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", "X-Correlation-ID"],
    )

    @app.middleware("http")
    async def spa_fallback_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        if response.status_code != 404 or request.method not in {"GET", "HEAD"}:
            return response
        path = request.url.path
        api_prefix = settings.api_prefix.rstrip("/") or "/api"
        if path == api_prefix or path.startswith(f"{api_prefix}/") or any(
            path == prefix or path.startswith(f"{prefix}/") for prefix in _RESERVED_PREFIXES
        ):
            return response
        asset = _resolve_spa_asset(dist_dir, path)
        if asset is None:
            return response
        return FileResponse(asset)

    @app.middleware("http")
    async def correlation_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid4())
        set_correlation_id(correlation_id)
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation_id
        return response

    install_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(health_router, prefix=settings.api_prefix)
    app.include_router(repositories_router, prefix=settings.api_prefix)
    app.include_router(analyses_router, prefix=settings.api_prefix)
    app.include_router(explanations_router, prefix=settings.api_prefix)
    app.include_router(reports_router, prefix=settings.api_prefix)
    app.include_router(ml_router, prefix=settings.api_prefix)
    return app


app = create_app()
