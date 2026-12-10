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
    feature_names: tuple[str, ...]
    metrics: MLModelMetrics
    label_strategy: str
    commit_count_scanned: int = Field(ge=1)


class MLTrainRequest(FrozenModel):
    """Request body for mining Git history and training a risk model."""

    repository_id: UUID | None = None
    repository_ids: tuple[UUID, ...] = ()
    max_commits: int = Field(default=150, ge=20, le=500)
    lookahead_commits: int = Field(default=5, ge=1, le=20)
    algorithm: Literal["auto", "logistic", "random_forest"] = "auto"

    @model_validator(mode="after")
    def _validate_repositories(self) -> MLTrainRequest:
        if not self.resolved_repository_ids:
            raise ValueError("Provide at least one repository_id or repository_ids")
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


class MLModelStatusResponse(FrozenModel):
    """Whether a trained ML risk artifact is currently available."""

    available: bool
    model: MLModelMetadata | None = None
