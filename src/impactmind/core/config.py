"""Centralised, validated application configuration.

Settings are loaded from environment variables prefixed with ``IMPACTMIND_`` and, when present,
from a local ``.env`` file.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from impactmind.core.errors import ConfigurationError

_DEFAULT_WEIGHTS: dict[str, float] = {
    "change_size": 0.30,
    "impact": 0.45,
    "dependency_degree": 0.25,
}


class Settings(BaseSettings):
    """Validated runtime settings for the application."""

    model_config = SettingsConfigDict(
        env_prefix="IMPACTMIND_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    environment: str = "local"
    debug: bool = False
    log_level: str = "INFO"
    log_json: bool = True
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = "sqlite:///./data/impactmind.db"
    allowed_repo_roots: str = ""

    git_timeout_seconds: int = 30
    max_diff_bytes: int = 52_428_800
    max_file_bytes: int = 2_097_152
    max_graph_nodes: int = 50_000
    max_snippet_chars: int = 2_000

    risk_weights: dict[str, float] = Field(default_factory=lambda: dict(_DEFAULT_WEIGHTS))
    risk_thresholds: tuple[float, float] = (0.34, 0.67)
    model_dir: Path = Path("models")
    ml_enabled: bool = True

    # Advisory AI explanations and grounded chat (OpenAI-compatible or Gemini).
    ai_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "ai_enabled", "IMPACTMIND_AI_ENABLED", "IMPACTMIND_LLM_ENABLED"
        ),
    )
    ai_provider: str = Field(
        default="openai_compatible",
        validation_alias=AliasChoices(
            "ai_provider", "IMPACTMIND_AI_PROVIDER", "IMPACTMIND_LLM_PROVIDER"
        ),
    )
    ai_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias=AliasChoices(
            "ai_base_url", "IMPACTMIND_AI_BASE_URL", "IMPACTMIND_LLM_BASE_URL"
        ),
    )
    ai_model: str = Field(
        default="",
        validation_alias=AliasChoices("ai_model", "IMPACTMIND_AI_MODEL", "IMPACTMIND_LLM_MODEL"),
    )
    ai_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "ai_api_key", "IMPACTMIND_AI_API_KEY", "IMPACTMIND_LLM_API_KEY"
        ),
    )
    ai_timeout_seconds: int = Field(
        default=45,
        validation_alias=AliasChoices(
            "ai_timeout_seconds", "IMPACTMIND_AI_TIMEOUT_SECONDS", "IMPACTMIND_LLM_TIMEOUT_SECONDS"
        ),
    )

    @field_validator("environment")
    @classmethod
    def _validate_environment(cls, value: str) -> str:
        normalised = value.strip().lower()
        if normalised not in {"local", "test", "ci", "staging", "production"}:
            raise ValueError("environment must be local, test, ci, staging or production")
        return normalised

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalised = value.strip().upper()
        if normalised not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level is not a valid logging level")
        return normalised

    @field_validator("ai_provider")
    @classmethod
    def _validate_ai_provider(cls, value: str) -> str:
        normalised = value.strip().lower()
        if normalised not in {"openai_compatible", "gemini"}:
            raise ValueError("ai_provider must be 'openai_compatible' or 'gemini'")
        return normalised

    @field_validator("ai_base_url")
    @classmethod
    def _validate_ai_base_url(cls, value: str) -> str:
        normalised = value.strip().rstrip("/")
        if not normalised:
            return "https://api.openai.com/v1"
        parsed = urlsplit(normalised)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("ai_base_url must be a valid http or https URL")
        return normalised

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        if "://" not in value:
            raise ValueError("database_url must be a SQLAlchemy URL")
        scheme = value.split("://", 1)[0].lower()
        if scheme != "sqlite":
            raise ValueError("database_url must use sqlite")
        return value

    @field_validator("risk_thresholds", mode="before")
    @classmethod
    def _parse_thresholds(cls, value: Any) -> tuple[float, float]:
        if isinstance(value, str):
            parts = [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]
            if len(parts) != 2:
                raise ValueError("risk_thresholds must be 'low,high' (e.g. 0.34,0.67)")
            try:
                value = (float(parts[0]), float(parts[1]))
            except ValueError as exc:
                raise ValueError("risk_thresholds must contain numbers") from exc
        if not isinstance(value, (tuple, list)) or len(value) != 2:
            raise ValueError("risk_thresholds must contain exactly two values")
        low, high = float(value[0]), float(value[1])
        if not (0.0 <= low < high <= 1.0):
            raise ValueError("risk_thresholds must satisfy 0 <= low < high <= 1")
        return (low, high)

    @field_validator("risk_weights")
    @classmethod
    def _validate_weights(cls, value: dict[str, float]) -> dict[str, float]:
        if not value:
            raise ValueError("risk_weights must not be empty")
        for name, weight in value.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("risk_weights keys must be non-empty strings")
            if not 0.0 <= float(weight) <= 1.0:
                raise ValueError(f"risk_weights['{name}'] must be between 0 and 1")
        total = sum(float(weight) for weight in value.values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"risk_weights must sum to 1.0 (got {total:.6f})")
        return {name: float(weight) for name, weight in value.items()}

    @model_validator(mode="after")
    def _validate_positive_limits(self) -> Settings:
        positive_fields = (
            "git_timeout_seconds",
            "max_diff_bytes",
            "max_file_bytes",
            "max_graph_nodes",
            "max_snippet_chars",
            "ai_timeout_seconds",
        )
        for name in positive_fields:
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if not self.api_prefix.startswith("/"):
            raise ValueError("api_prefix must start with '/'")
        return self

    @property
    def cors_allowed_origins(self) -> list[str]:
        """Comma-separated browser origins permitted to call the API."""
        return [part.strip() for part in self.cors_origins.split(",") if part.strip()]

    @property
    def allowed_repo_root_paths(self) -> tuple[Path, ...]:
        """Allowlisted roots as resolved absolute paths (empty tuple denies every path)."""
        parts = [
            part.strip()
            for part in self.allowed_repo_roots.replace(";", ",").split(",")
            if part.strip()
        ]
        roots: list[Path] = []
        for part in parts:
            candidate = Path(part).expanduser()
            roots.append(candidate.resolve() if candidate.exists() else candidate.absolute())
        return tuple(roots)

    @property
    def is_sqlite(self) -> bool:
        """True when the configured database is SQLite."""
        return self.database_url.startswith("sqlite:")

    @property
    def effective_ai_base_url(self) -> str:
        """Base URL for the configured AI provider."""
        if (
            self.ai_provider == "gemini"
            and self.ai_base_url == "https://api.openai.com/v1"
        ):
            return "https://generativelanguage.googleapis.com/v1beta"
        return self.ai_base_url

    @property
    def ai_is_local(self) -> bool:
        """True when the configured AI endpoint points to localhost."""
        host = (urlsplit(self.effective_ai_base_url).hostname or "").lower()
        return host in {"localhost", "127.0.0.1", "::1"}

    @property
    def ai_configured(self) -> bool:
        """True when AI is enabled with a model and either an API key or a local endpoint."""
        if not self.ai_enabled or not self.ai_model.strip():
            return False
        return bool(self.ai_api_key.get_secret_value().strip()) or self.ai_is_local


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    try:
        return Settings()
    except Exception as exc:  # Pydantic ValidationError included
        raise ConfigurationError(f"Invalid application configuration: {exc}") from exc


def reload_settings() -> Settings:
    """Discard the cached settings and re-read the environment."""
    get_settings.cache_clear()
    return get_settings()
