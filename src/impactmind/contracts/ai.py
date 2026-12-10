"""Contracts for AI-generated explanations and grounded chat over a stored analysis."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from impactmind.contracts.common import FrozenModel


class AIExplanation(FrozenModel):
    """Plain-language explanation of one analysis, written by a language model.

    The model only reads a bounded summary of the stored result. It never runs repository
    code and it never changes the heuristic risk score.
    """

    analysis_id: UUID
    summary: str
    risk_reasoning: str
    impact_reasoning: str
    test_guidance: str
    model: str
    generated_at: datetime


class AIChatMessage(FrozenModel):
    """One turn in an analysis-grounded chat conversation."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4_000)


class AIChatRequest(FrozenModel):
    """Chat request grounded in one stored analysis result."""

    messages: tuple[AIChatMessage, ...] = Field(min_length=1, max_length=20)


class AIChatResponse(FrozenModel):
    """Grounded chat reply from the configured language model."""

    analysis_id: UUID
    reply: str
    model: str
    generated_at: datetime


class AIChatHistory(FrozenModel):
    """Persisted multi-turn chat history for one stored analysis."""

    analysis_id: UUID
    messages: tuple[AIChatMessage, ...] = ()
    model: str | None = None
    updated_at: datetime | None = None
