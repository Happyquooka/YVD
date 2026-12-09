"""Network-free tests for the OpenRouter and Groq HTTP adapters."""

from __future__ import annotations

import pytest

import httpx

from app.config import Settings
from app.providers.llm.openai_compatible import GroqLLM, OpenRouterLLM


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "model": "test-model",
            "choices": [{"message": {"content": '{"ok": true}'}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8},
        }


class FakeAsyncClient:
    last_request = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, *, headers, json):
        type(self).last_request = {"url": url, "headers": headers, "json": json}
        return FakeResponse()


@pytest.mark.asyncio
async def test_openrouter_uses_chat_completions_and_json_mode(monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    llm = OpenRouterLLM(Settings(openrouter_api_key="test-key"))

    content, usage = await llm._invoke(system="system", prompt="prompt", kind="script")

    request = FakeAsyncClient.last_request
    assert request["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["json"]["model"] == "openrouter/free"
    assert request["json"]["response_format"] == {"type": "json_object"}
    assert request["json"]["max_tokens"] == 8192
    assert content == '{"ok": true}'
    assert usage["prompt_tokens"] == 12


@pytest.mark.asyncio
async def test_groq_uses_groq_endpoint_and_compatible_token_fields(monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    llm = GroqLLM(Settings(groq_api_key="test-key"))

    content, usage = await llm._invoke(system="system", prompt="prompt", kind="script")

    request = FakeAsyncClient.last_request
    assert request["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["json"]["model"] == "openai/gpt-oss-120b"
    assert request["json"]["response_format"] == {"type": "json_object"}
    assert request["json"]["max_completion_tokens"] == 8192
    assert request["json"]["reasoning_format"] == "hidden"
    assert "max_tokens" not in request["json"]
    assert content == '{"ok": true}'
    assert usage["output_tokens"] == 8


def test_api_key_is_trimmed_before_building_authorization_header(monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    llm = OpenRouterLLM(Settings(openrouter_api_key="  test-key\n"))
    assert llm.api_key == "test-key"


@pytest.mark.parametrize("bad_key", ["test\nkey", "test key", "clé"])
def test_api_key_with_invalid_header_characters_is_rejected(bad_key):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(openrouter_api_key=bad_key)
