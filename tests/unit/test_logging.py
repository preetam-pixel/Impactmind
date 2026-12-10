"""Structured logging tests."""

from __future__ import annotations

import logging
import sys

from impactmind.core.config import Settings
from impactmind.core.logging import (
    configure_logging,
    get_correlation_id,
    log_stage,
    parse_log_line,
    set_correlation_id,
)


def test_json_logging_includes_correlation_id(capsys, settings: Settings) -> None:
    configure_logging(settings, force=True)
    set_correlation_id("test-correlation-123")
    logging.getLogger("impactmind.test").info("hello structured world")
    captured = capsys.readouterr().out.strip().splitlines()
    assert captured, "no log output captured"
    record = parse_log_line(captured[-1])
    assert record["message"] == "hello structured world"
    assert record["correlation_id"] == "test-correlation-123"
    assert record["levelname"] == "INFO"


def test_plain_logging_mode(settings: Settings) -> None:
    plain = Settings(_env_file=None, log_json=False, log_level="DEBUG")
    configure_logging(plain, force=True)
    logger = logging.getLogger("impactmind.test.plain")
    assert logger.isEnabledFor(logging.DEBUG)
    configure_logging(settings, force=True)


def test_log_stage_emits_stage_fields(capsys, settings: Settings) -> None:
    configure_logging(settings, force=True)
    log_stage(
        logging.getLogger("impactmind.test"),
        stage="graph",
        analysis_id="analysis-1",
        duration_ms=12,
        outcome="success",
    )
    record = parse_log_line(capsys.readouterr().out.strip().splitlines()[-1])
    assert record["stage"] == "graph"
    assert record["duration_ms"] == 12
    assert record["outcome"] == "success"


def test_correlation_id_default() -> None:
    set_correlation_id("reset-value")
    assert get_correlation_id() == "reset-value"
    assert sys.stdout is not None
