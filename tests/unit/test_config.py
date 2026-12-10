"""Configuration validation tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from impactmind.core.config import Settings


def _env_example_environment() -> dict[str, str]:
    """Parse the shipped .env.example into its IMPACTMIND_ environment values."""
    path = Path(__file__).resolve().parents[2] / ".env.example"
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def test_shipped_env_example_is_a_valid_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A developer copies .env.example to the project root as .env."""
    example = Path(__file__).resolve().parents[2] / ".env.example"
    for key in list(os.environ):
        if key.startswith("IMPACTMIND_"):
            monkeypatch.delenv(key, raising=False)
    for key, value in _env_example_environment().items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(example.parent)

    settings = Settings(_env_file=None)
    assert settings.database_url.startswith("sqlite:")


def test_default_settings_are_valid() -> None:
    settings = Settings(_env_file=None)
    assert settings.environment == "local"
    assert settings.log_json is True
    assert settings.api_prefix == "/api/v1"
    assert settings.database_url.startswith("sqlite:")
    assert abs(sum(settings.risk_weights.values()) - 1.0) < 1e-9


def test_thresholds_are_parsed_from_string() -> None:
    settings = Settings(_env_file=None, risk_thresholds="0.2, 0.8")
    assert settings.risk_thresholds == (0.2, 0.8)


@pytest.mark.parametrize("value", ["0.8,0.2", "0.0,0.0", "-0.1,0.5", "0.5,1.2", "abc,0.5"])
def test_invalid_thresholds_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, risk_thresholds=value)


@pytest.mark.parametrize("url", ["mysql://host/db", "postgresql://u:p@h/db", "not-a-url"])
def test_unsupported_database_scheme_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=url)


def test_weights_must_sum_to_one() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, risk_weights={"a": 0.1, "b": 0.2})


def test_allowed_roots_are_resolved(tmp_path: Path) -> None:
    sub = tmp_path / "code"
    sub.mkdir()
    settings = Settings(_env_file=None, allowed_repo_roots=f"{tmp_path};{sub}")
    roots = settings.allowed_repo_root_paths
    assert len(roots) == 2
    assert roots[0].is_absolute()
    assert sub.resolve() in roots


def test_empty_allowlist_denies_all() -> None:
    settings = Settings(_env_file=None, allowed_repo_roots="")
    assert settings.allowed_repo_root_paths == ()


def test_invalid_limit_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_diff_bytes=0)
