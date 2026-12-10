"""Structured logging with per-request correlation IDs."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from typing import Any, cast

from pythonjsonlogger import json as jsonlogger

from impactmind.core.config import Settings

_correlation_id: ContextVar[str] = ContextVar("impactmind_correlation_id", default="-")

_REDACTED = "[REDACTED]"
_SENSITIVE_KEY_MARKERS = (
    "access_token",
    "authorization",
    "client_secret",
    "code_verifier",
    "cookie",
    "credential",
    "installation_token",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "session_token",
    "token",
)
_SECRET_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
)
_STANDARD_RECORD_KEYS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


def redact_text(value: str) -> str:
    """Remove common credential shapes from a log message."""
    redacted = value
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(_REDACTED, redacted)
    return redacted


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(marker in lowered for marker in _SENSITIVE_KEY_MARKERS)


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {
            key: _REDACTED if _is_sensitive_key(str(key)) else _redact_value(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return type(value)(_redact_value(item) for item in value)
    return value


class RedactionFilter(logging.Filter):
    """Scrub credential-shaped values before any handler formats a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        rendered = record.getMessage()
        record.msg = redact_text(rendered)
        record.args = ()
        for key, value in list(record.__dict__.items()):
            if key in _STANDARD_RECORD_KEYS or key.startswith("_"):
                continue
            if _is_sensitive_key(key):
                record.__dict__[key] = _REDACTED
            else:
                record.__dict__[key] = _redact_value(value)
        return True



class CorrelationFilter(logging.Filter):
    """Inject the current correlation ID into every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = _correlation_id.get()
        return True


def set_correlation_id(value: str) -> None:
    """Set the correlation ID for the current context."""
    _correlation_id.set(value)


def get_correlation_id() -> str:
    """Return the correlation ID for the current context."""
    return _correlation_id.get()


def configure_logging(settings: Settings, *, force: bool = False) -> None:
    """Configure root logging for the application.

    Args:
        settings: Validated settings controlling level and JSON output.
        force: Reconfigure even if handlers already exist (used by tests).
    """
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.log_level))

    if force:
        for handler in list(root.handlers):
            root.removeHandler(handler)

    if root.handlers:
        return

    handler = logging.StreamHandler(sys.stdout)
    if settings.log_json:
        formatter: logging.Formatter = jsonlogger.JsonFormatter(
            "%(asctime)s %(levelname)s %(name)s %(correlation_id)s %(message)s"
        )
    else:
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    handler.setFormatter(formatter)
    handler.addFilter(CorrelationFilter())
    handler.addFilter(RedactionFilter())
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a module logger."""
    return logging.getLogger(name)


def log_stage(
    logger: logging.Logger,
    *,
    stage: str,
    analysis_id: str,
    duration_ms: int,
    outcome: str,
    **extra: Any,
) -> None:
    """Emit a structured stage-completion log entry."""
    logger.info(
        "analysis stage completed",
        extra={
            "stage": stage,
            "analysis_id": analysis_id,
            "duration_ms": duration_ms,
            "outcome": outcome,
            **extra,
        },
    )


def parse_log_line(line: str) -> dict[str, Any]:
    """Parse one JSON log line, used by tests to verify structured output."""
    return cast(dict[str, Any], json.loads(line))
