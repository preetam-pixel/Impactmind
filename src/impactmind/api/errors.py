"""Map typed exceptions to stable HTTP problem responses."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from impactmind.contracts.api import ProblemDetail
from impactmind.core.errors import ImpactMindError
from impactmind.core.logging import get_correlation_id, get_logger

logger = get_logger(__name__)


def _problem(
    *,
    status: int,
    title: str,
    detail: str,
    code: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    payload = ProblemDetail(
        type="about:blank",
        title=title,
        status=status,
        detail=detail,
        correlation_id=get_correlation_id(),
        code=code,
        details=details or {},
    )
    return JSONResponse(status_code=status, content=payload.model_dump(mode="json"))


def install_exception_handlers(app: FastAPI) -> None:
    """Register all exception handlers on the FastAPI app."""

    @app.exception_handler(ImpactMindError)
    async def _handle_domain_error(_: Request, exc: ImpactMindError) -> JSONResponse:
        logger.warning("domain error: %s", exc.message, extra={"code": exc.code})
        return _problem(
            status=exc.http_status,
            title=exc.code.replace("_", " ").title(),
            detail=exc.message,
            code=exc.code,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _problem(
            status=422,
            title="Validation Error",
            detail="Request payload failed schema validation",
            code="VALIDATION_ERROR",
            details={"errors": exc.errors()},
        )

    @app.exception_handler(SQLAlchemyError)
    async def _handle_database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error("database error", extra={"error": str(exc)})
        return _problem(
            status=503,
            title="Database Unavailable",
            detail="The database operation could not be completed",
            code="DATABASE_ERROR",
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unexpected error", extra={"error_type": type(exc).__name__})
        return _problem(
            status=500,
            title="Internal Server Error",
            detail="An unexpected error occurred",
            code="INTERNAL_ERROR",
        )
