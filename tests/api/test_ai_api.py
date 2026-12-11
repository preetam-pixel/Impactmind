"""Unit and API tests for advisory AI explanations and grounded chat."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from fixtures.git_helpers import commit_file, init_repo
from fixtures.recommendation_fixtures import analysis_with_recommendations
from impactmind.contracts.ai import AIChatMessage
from impactmind.core.config import Settings
from impactmind.core.errors import AINotConfiguredError, AIProviderError
from impactmind.infra.ai.client import ChatCompletionClient
from impactmind.infra.ai.service import AIExplanationService


def _create_sample_analysis(client: TestClient, settings: Settings) -> str:
    root = settings.allowed_repo_root_paths[0] / "ai-sample"
    init_repo(root)
    base = commit_file(root, "core.py", "def calc(x):\n    return x + 1\n", "base")
    target = commit_file(root, "core.py", "def calc(x):\n    return x + 2\n", "update")
    repo_resp = client.post(
        "/api/v1/repositories",
        json={"display_name": "AI Sample", "path": str(root)},
    )
    assert repo_resp.status_code == 201
    repo_id = repo_resp.json()["repository_id"]
    run_resp = client.post(
        "/api/v1/analyses",
        json={"repository_id": repo_id, "base_ref": base, "target_ref": target},
    )
    assert run_resp.status_code == 202
    return str(run_resp.json()["analysis_id"])


def test_openai_compatible_client_and_service_explain_and_chat() -> None:
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "gpt-4o-mini"
        if len(body["messages"]) == 2 and "Analysis payload:" in body["messages"][1]["content"]:
            content = json.dumps(
                {
                    "summary": "Small change to calc.",
                    "risk_reasoning": "Low change size.",
                    "impact_reasoning": "No downstream breakage.",
                    "test_guidance": "Run unit tests.",
                }
            )
        else:
            content = "Start by running pytest on core.py."
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}]},
        )

    settings = Settings(
        _env_file=None,
        ai_enabled=True,
        ai_provider="openai_compatible",
        ai_base_url="https://api.example.test/v1",
        ai_model="gpt-4o-mini",
        ai_api_key="test-key",
    )
    client = ChatCompletionClient(
        base_url=settings.effective_ai_base_url,
        api_key="test-key",
        model="gpt-4o-mini",
        timeout_seconds=10,
        provider="openai_compatible",
        transport=httpx.MockTransport(handler),
    )
    service = AIExplanationService(settings, client=client)
    result = analysis_with_recommendations(())

    explanation = service.explain(result)
    assert explanation.summary == "Small change to calc."
    assert explanation.risk_reasoning == "Low change size."
    assert explanation.model == "gpt-4o-mini"

    chat_reply = service.chat(
        result, [AIChatMessage(role="user", content="Which tests should I run?")]
    )
    assert chat_reply.reply == "Start by running pytest on core.py."
    assert all(url == "https://api.example.test/v1/chat/completions" for url in captured_urls)


def test_gemini_provider_formats_request_and_parses_reply() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "Gemini grounded reply."}]}}]},
        )

    settings = Settings(
        _env_file=None,
        ai_enabled=True,
        ai_provider="gemini",
        ai_model="gemini-2.5-flash",
        ai_api_key="gem-key",
    )
    client = ChatCompletionClient(
        base_url=settings.effective_ai_base_url,
        api_key="gem-key",
        model="gemini-2.5-flash",
        timeout_seconds=10,
        provider="gemini",
        transport=httpx.MockTransport(handler),
    )
    service = AIExplanationService(settings, client=client)
    result = analysis_with_recommendations(())

    reply = service.chat(result, [AIChatMessage(role="user", content="Summarize risk.")])
    assert reply.reply == "Gemini grounded reply."
    assert captured["url"].endswith("/models/gemini-2.5-flash:generateContent")
    assert captured["headers"]["x-goog-api-key"] == "gem-key"
    assert "systemInstruction" in captured["body"]


def test_local_endpoint_works_without_api_key() -> None:
    settings = Settings(
        _env_file=None,
        ai_enabled=True,
        ai_base_url="http://localhost:11434/v1",
        ai_model="llama3.2",
    )
    assert settings.ai_is_local is True
    assert settings.ai_configured is True


def test_disabled_ai_raises_not_configured() -> None:
    settings = Settings(_env_file=None, ai_enabled=False)
    service = AIExplanationService(settings)
    with pytest.raises(AINotConfiguredError):
        service.explain(analysis_with_recommendations(()))


def test_http_error_from_provider_maps_to_ai_provider_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "upstream failure"})

    client = ChatCompletionClient(
        base_url="https://api.example.test/v1",
        api_key="key",
        model="m",
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(AIProviderError):
        client.complete([{"role": "user", "content": "hi"}])


def test_ai_endpoints_return_503_when_disabled_and_200_when_configured(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analysis_id = _create_sample_analysis(client, settings)

    disabled_explain = client.post(f"/api/v1/analyses/{analysis_id}/explanation")
    assert disabled_explain.status_code == 503
    assert disabled_explain.json()["code"] == "AI_NOT_CONFIGURED"

    disabled_chat = client.post(
        f"/api/v1/analyses/{analysis_id}/chat",
        json={"messages": [{"role": "user", "content": "Why?"}]},
    )
    assert disabled_chat.status_code == 503
    assert disabled_chat.json()["code"] == "AI_NOT_CONFIGURED"

    monkeypatch.setattr(
        ChatCompletionClient,
        "complete",
        lambda self, messages, max_tokens=900: (
            '{"summary":"One function changed.","risk_reasoning":"Low lines.",'
            '"impact_reasoning":"Isolated.","test_guidance":"Run core tests."}'
            if any("Analysis payload:" in m["content"] and m["role"] == "user" for m in messages)
            else "The change is Low risk because only 1 file was modified."
        ),
    )
    app_settings = settings.model_copy(
        update={
            "ai_enabled": True,
            "ai_model": "gpt-4o-mini",
            "ai_api_key": SecretStr("test-secret"),
        }
    )
    client.app.state.settings = app_settings  # type: ignore[attr-defined]

    explain_resp = client.post(f"/api/v1/analyses/{analysis_id}/explanation")
    assert explain_resp.status_code == 200
    assert explain_resp.json()["summary"] == "One function changed."

    chat_resp = client.post(
        f"/api/v1/analyses/{analysis_id}/chat",
        json={"messages": [{"role": "user", "content": "Why is this Low risk?"}]},
    )
    assert chat_resp.status_code == 200
    assert chat_resp.json()["reply"] == "The change is Low risk because only 1 file was modified."


def test_ai_explanation_and_chat_persist_and_clear_in_sqlite(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analysis_id = _create_sample_analysis(client, settings)

    # Initially empty before any AI call.
    initial_exp = client.get(f"/api/v1/analyses/{analysis_id}/explanation")
    assert initial_exp.status_code == 200
    assert initial_exp.json() is None

    initial_chat = client.get(f"/api/v1/analyses/{analysis_id}/chat")
    assert initial_chat.status_code == 200
    assert initial_chat.json()["messages"] == []
    assert initial_chat.json()["model"] is None

    monkeypatch.setattr(
        ChatCompletionClient,
        "complete",
        lambda self, messages, max_tokens=900: (
            '{"summary":"Persisted summary.","risk_reasoning":"Small diff.",'
            '"impact_reasoning":"Single file.","test_guidance":"Run core tests."}'
            if any("Analysis payload:" in m["content"] and m["role"] == "user" for m in messages)
            else "Persisted AI chat answer."
        ),
    )
    client.app.state.settings = settings.model_copy(  # type: ignore[attr-defined]
        update={
            "ai_enabled": True,
            "ai_model": "gemini-3.5-flash-lite",
            "ai_api_key": SecretStr("test-secret"),
        }
    )

    assert client.post(f"/api/v1/analyses/{analysis_id}/explanation").status_code == 200
    saved_exp = client.get(f"/api/v1/analyses/{analysis_id}/explanation")
    assert saved_exp.status_code == 200
    assert saved_exp.json()["summary"] == "Persisted summary."
    assert saved_exp.json()["model"] == "gemini-3.5-flash-lite"

    chat_post = client.post(
        f"/api/v1/analyses/{analysis_id}/chat",
        json={"messages": [{"role": "user", "content": "Any hidden impact?"}]},
    )
    assert chat_post.status_code == 200

    saved_chat = client.get(f"/api/v1/analyses/{analysis_id}/chat")
    assert saved_chat.status_code == 200
    chat_payload = saved_chat.json()
    assert chat_payload["model"] == "gemini-3.5-flash-lite"
    assert chat_payload["messages"] == [
        {"role": "user", "content": "Any hidden impact?"},
        {"role": "assistant", "content": "Persisted AI chat answer."},
    ]

    cleared = client.delete(f"/api/v1/analyses/{analysis_id}/chat")
    assert cleared.status_code == 204
    after_clear = client.get(f"/api/v1/analyses/{analysis_id}/chat")
    assert after_clear.status_code == 200
    assert after_clear.json()["messages"] == []
    # Clearing chat leaves the saved explanation intact.
    saved = client.get(f"/api/v1/analyses/{analysis_id}/explanation").json()
    assert saved["summary"] == "Persisted summary."


def test_gemini_filters_out_thought_parts() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Internal reasoning should not leak.", "thought": True},
                                {"text": "Final ", "thought": False},
                                {"text": "answer."},
                            ]
                        }
                    }
                ]
            },
        )

    client = ChatCompletionClient(
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="gem-key",
        model="gemini-2.5-flash",
        timeout_seconds=10,
        provider="gemini",
        transport=httpx.MockTransport(handler),
    )
    reply = client.complete([{"role": "user", "content": "Explain risk"}])
    assert reply == "Final answer."
