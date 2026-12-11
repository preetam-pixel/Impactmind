"""Contracts for lightweight ML risk training, status and inference."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from impactmind.contracts.common import FrozenModel


class MLModelMetrics(FrozenModel):
    """Held-out evaluation metrics from chronological validation."""

    accuracy: float = Field(ge=0.0, le=1.0)
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    f1: float = Field(ge=0.0, le=1.0)
    roc_auc: float | None = Field(default=None, ge=0.0, le=1.0)
    positive_rate: float = Field(ge=0.0, le=1.0)
    train_samples: int = Field(ge=1)
    test_samples: int = Field(ge=1)


class MLModelMetadata(FrozenModel):
    """Metadata describing the persisted scikit-learn artifact."""

    model_version: str
    algorithm: Literal["logistic", "random_forest"]
    trained_at: datetime
    repository_id: UUID
    repository_name: str
    repository_ids: tuple[UUID, ...] = ()
    repository_names: tuple[str, ...] = ()
    repository_urls: tuple[str, ...] = ()
    feature_names: tuple[str, ...]
    metrics: MLModelMetrics
    label_strategy: str
    commit_count_scanned: int = Field(ge=1)


class MLTrainRequest(FrozenModel):
    """Request body for mining Git history and training a risk model."""

    repository_id: UUID | None = None
    repository_ids: tuple[UUID, ...] = ()
    repository_urls: tuple[str, ...] = ()
    max_commits: int = Field(default=150, ge=20, le=500)
    lookahead_commits: int = Field(default=5, ge=1, le=20)
    algorithm: Literal["auto", "logistic", "random_forest"] = "auto"

    @model_validator(mode="after")
    def _validate_repositories(self) -> MLTrainRequest:
        if not self.resolved_repository_ids and not self.resolved_repository_urls:
            raise ValueError(
                "Provide at least one repository_id, repository_ids, or repository_urls"
            )
        return self

    @property
    def resolved_repository_ids(self) -> tuple[UUID, ...]:
        """Deduplicated repository IDs in request order."""
        ordered: list[UUID] = []
        candidates = (
            *((self.repository_id,) if self.repository_id is not None else ()),
            *self.repository_ids,
        )
        for rid in candidates:
            if rid not in ordered:
                ordered.append(rid)
        return tuple(ordered)

    @property
    def resolved_repository_urls(self) -> tuple[str, ...]:
        """Deduplicated, trimmed non-empty repository URLs in request order."""
        ordered: list[str] = []
        for raw in self.repository_urls:
            cleaned = raw.strip()
            if cleaned and cleaned not in ordered:
                ordered.append(cleaned)
        return tuple(ordered)


MLTrainingStage = Literal[
    "idle",
    "cloning",
    "mining",
    "evaluating",
    "saving",
    "succeeded",
    "failed",
]


class MLTrainingProgress(FrozenModel):
    """Live progress snapshot for an in-flight or recent ML training run."""

    active: bool = False
    stage: MLTrainingStage = "idle"
    progress_percent: int = Field(default=0, ge=0, le=100)
    message: str = "Ready to train"
    current_source: str | None = None
    completed_sources: int = Field(default=0, ge=0)
    total_sources: int = Field(default=0, ge=0)
    current_commit: int = Field(default=0, ge=0)
    total_commits: int = Field(default=0, ge=0)
    updated_at: datetime


class MLModelStatusResponse(FrozenModel):
    """Whether a trained ML risk artifact is currently available."""

    available: bool
    model: MLModelMetadata | None = None
