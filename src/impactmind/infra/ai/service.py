"""Create advisory AI explanations and grounded chat replies for a stored analysis."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime

from impactmind.contracts.ai import AIChatMessage, AIChatResponse, AIExplanation
from impactmind.contracts.analysis import AnalysisResult
from impactmind.core.config import Settings
from impactmind.core.errors import AINotConfiguredError
from impactmind.infra.ai.client import ChatCompletionClient
from impactmind.infra.ai.prompt import build_chat_messages, build_messages

_SECTION_KEYS = ("summary", "risk_reasoning", "impact_reasoning", "test_guidance")
_FALLBACK_CHARS = 4_000


class AIExplanationService:
    """Turn a stored AnalysisResult into an AI explanation or grounded chat reply."""

    def __init__(
        self,
        settings: Settings,
        client: ChatCompletionClient | None = None,
    ) -> None:
        self._settings = settings
        self._client = client

    def _build_client(self) -> ChatCompletionClient:
        settings = self._settings
        api_key = settings.ai_api_key.get_secret_value().strip()
        if not settings.ai_enabled:
            raise AINotConfiguredError(
                "AI features are disabled. Set IMPACTMIND_AI_ENABLED=true and configure a model."
            )
        if not settings.ai_model.strip():
            raise AINotConfiguredError(
                "AI features need IMPACTMIND_AI_MODEL (and IMPACTMIND_AI_API_KEY for hosted APIs)."
            )
        if not api_key and not settings.ai_is_local:
            raise AINotConfiguredError(
                "AI features need IMPACTMIND_AI_API_KEY for non-local endpoints."
            )
        if self._client is not None:
            return self._client
        return ChatCompletionClient(
            base_url=settings.effective_ai_base_url,
            api_key=api_key,
            model=settings.ai_model.strip(),
            timeout_seconds=settings.ai_timeout_seconds,
            provider=settings.ai_provider,
        )

    def explain(self, result: AnalysisResult) -> AIExplanation:
        """Call the provider once and return the structured explanation."""
        client = self._build_client()
        text = client.complete(build_messages(result))
        sections = _parse_sections(text)
        return AIExplanation(
            analysis_id=result.analysis_id,
            model=self._settings.ai_model.strip(),
            generated_at=datetime.now(UTC),
            **sections,
        )

    def chat(
        self, result: AnalysisResult, messages: Sequence[AIChatMessage]
    ) -> AIChatResponse:
        """Answer follow-up questions grounded in one AnalysisResult."""
        client = self._build_client()
        reply = client.complete(build_chat_messages(result, messages), max_tokens=1000)
        return AIChatResponse(
            analysis_id=result.analysis_id,
            reply=reply,
            model=self._settings.ai_model.strip(),
            generated_at=datetime.now(UTC),
        )


def _parse_sections(text: str) -> dict[str, str]:
    """Parse the model reply into the four sections, with a safe plain-text fallback."""
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.split("\n", 1)[-1]
        if candidate.rstrip().endswith("```"):
            candidate = candidate.rstrip()[:-3]
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(candidate[start : end + 1])
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            sections = {key: _as_text(parsed.get(key)) for key in _SECTION_KEYS}
            if any(sections.values()):
                return sections
    return {
        "summary": candidate[:_FALLBACK_CHARS],
        "risk_reasoning": "",
        "impact_reasoning": "",
        "test_guidance": "",
    }


def _as_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:2_000]


__all__ = ["AIExplanationService"]
