"""Minimal OpenAI-compatible and Gemini LLM client."""

from __future__ import annotations

from typing import Any

import httpx

from impactmind.core.errors import AIProviderError


class ChatCompletionClient:
    """Call an OpenAI-compatible or Gemini endpoint and return the reply text."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: int,
        provider: str = "openai_compatible",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._provider = provider
        self._transport = transport

    def complete(self, messages: list[dict[str, str]], *, max_tokens: int = 900) -> str:
        """Send chat messages and return the assistant text content."""
        if self._provider == "gemini":
            return self._complete_gemini(messages, max_tokens=max_tokens)
        return self._complete_openai_compatible(messages, max_tokens=max_tokens)

    def _complete_openai_compatible(
        self, messages: list[dict[str, str]], *, max_tokens: int
    ) -> str:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }
        payload = self._post(
            f"{self._base_url}/chat/completions", headers=headers, body=body
        )
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                "The AI provider returned an unexpected response body.",
                details={"reason": "malformed_response"},
            ) from exc
        if not isinstance(content, str) or not content.strip():
            raise AIProviderError(
                "The AI provider returned an empty reply.",
                details={"reason": "empty_reply"},
            )
        return content.strip()

    def _complete_gemini(
        self, messages: list[dict[str, str]], *, max_tokens: int
    ) -> str:
        system_parts = [
            {"text": msg["content"]} for msg in messages if msg.get("role") == "system"
        ]
        contents = [
            {
                "role": "model" if msg.get("role") == "assistant" else "user",
                "parts": [{"text": msg.get("content", "")}],
            }
            for msg in messages
            if msg.get("role") != "system"
        ]
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["x-goog-api-key"] = self._api_key
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": max(max_tokens, 2048),
            },
        }
        if system_parts:
            body["systemInstruction"] = {"parts": system_parts}
        payload = self._post(
            f"{self._base_url}/models/{self._model}:generateContent",
            headers=headers,
            body=body,
        )
        try:
            parts = payload["candidates"][0]["content"]["parts"]
            text = "".join(
                str(part.get("text", ""))
                for part in parts
                if isinstance(part, dict) and part.get("thought") is not True
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                "The AI provider returned an unexpected response body.",
                details={"reason": "malformed_response"},
            ) from exc
        if not text.strip():
            raise AIProviderError(
                "The AI provider returned an empty reply.",
                details={"reason": "empty_reply"},
            )
        return text.strip()

    def _post(
        self, url: str, *, headers: dict[str, str], body: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            with httpx.Client(
                timeout=self._timeout_seconds, transport=self._transport
            ) as client:
                response = client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise AIProviderError(
                "The AI provider did not answer in time. Try again.",
                details={"reason": "timeout"},
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                "Could not reach the AI provider.",
                details={"reason": "connection_error"},
            ) from exc

        if response.status_code != 200:
            raise AIProviderError(
                f"The AI provider returned HTTP {response.status_code}.",
                details={"provider_status": response.status_code},
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise AIProviderError(
                "The AI provider returned an unexpected response body.",
                details={"reason": "malformed_response"},
            ) from exc
        if not isinstance(payload, dict):
            raise AIProviderError(
                "The AI provider returned an unexpected response body.",
                details={"reason": "malformed_response"},
            )
        return payload
