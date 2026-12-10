"""Typed exception hierarchy.

Every expected failure in IMPACTMIND raises one of these classes so the API layer can map
it to a stable problem response without string matching.
"""

from __future__ import annotations

from typing import Any


class ImpactMindError(Exception):
    """Base class for all domain and infrastructure errors."""

    code = "INTERNAL_ERROR"
    http_status = 500

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.details: dict[str, Any] = details or {}
        super().__setattr__("args", (message,))

    def as_dict(self) -> dict[str, Any]:
        """Return a serialisable representation for logs and HTTP problem bodies."""
        return {"code": self.code, "message": self.message, "details": self.details}


class ConfigurationError(ImpactMindError):
    code = "CONFIGURATION_ERROR"
    http_status = 500


class SecurityError(ImpactMindError):
    code = "SECURITY_ERROR"
    http_status = 400


class PathNotAllowedError(SecurityError):
    code = "PATH_NOT_ALLOWED"
    http_status = 403


class InvalidReferenceError(SecurityError):
    code = "INVALID_REFERENCE"
    http_status = 400


class ResourceLimitError(ImpactMindError):
    code = "RESOURCE_LIMIT_EXCEEDED"
    http_status = 413


class RepositoryError(ImpactMindError):
    code = "REPOSITORY_ERROR"
    http_status = 400


class InvalidRepositoryError(RepositoryError):
    code = "INVALID_REPOSITORY"
    http_status = 422


class NotFoundError(ImpactMindError):
    """A requested resource does not exist."""

    code = "NOT_FOUND"
    http_status = 404


class RepositoryNotFoundError(NotFoundError):
    code = "REPOSITORY_NOT_FOUND"


class AnalysisNotReadyError(ImpactMindError):
    """The analysis exists but has not produced a result yet."""

    code = "ANALYSIS_NOT_READY"
    http_status = 409


class GitCommandError(RepositoryError):
    code = "GIT_COMMAND_FAILED"
    http_status = 502


class DiffError(ImpactMindError):
    code = "DIFF_ERROR"
    http_status = 422


class ParsingError(ImpactMindError):
    code = "PARSING_ERROR"
    http_status = 422


class GraphError(ImpactMindError):
    code = "GRAPH_ERROR"
    http_status = 500


class FeatureError(ImpactMindError):
    code = "FEATURE_ERROR"
    http_status = 500


class RiskError(ImpactMindError):
    code = "RISK_ERROR"
    http_status = 500


class ReportError(ImpactMindError):
    code = "REPORT_ERROR"
    http_status = 500


class AINotConfiguredError(ImpactMindError):
    """AI explanations are turned off or have no key or model configured."""

    code = "AI_NOT_CONFIGURED"
    http_status = 503


class AIProviderError(ImpactMindError):
    """The hosted language-model provider failed or answered badly."""

    code = "AI_PROVIDER_ERROR"
    http_status = 502


class InsufficientTrainingDataError(ImpactMindError):
    """Not enough labeled commits were available to fit an ML model."""

    code = "INSUFFICIENT_TRAINING_DATA"
    http_status = 422


class ModelArtifactError(ImpactMindError):
    """A stored ML artifact could not be read or validated."""

    code = "MODEL_ARTIFACT_INVALID"
    http_status = 503


class DatabaseError(ImpactMindError):
    code = "DATABASE_ERROR"
    http_status = 503


class AnalysisNotFoundError(ImpactMindError):
    code = "ANALYSIS_NOT_FOUND"
    http_status = 404
