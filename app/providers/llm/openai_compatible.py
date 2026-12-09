"""OpenAI-compatible chat-completions adapter for OpenRouter and Groq."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.config import Settings
from app.providers.llm.base import BaseLLM, usage_dict
from app.utils.retry import ConfigurationError, NetworkError, ProviderError, QuotaError


class OpenAICompatibleLLM(BaseLLM):
    """Small HTTP adapter shared by OpenRouter and Groq."""

    provider = "openai-compatible"
    api_url = ""

    def __init__(self, settings: Settings, *, api_key: str, model: str) -> None:
        api_key = (api_key or "").strip()
        if not api_key:
            raise ConfigurationError(
                f"{self.provider.upper()}_API_KEY is not configured. Add it to .env or repository secrets.",
                stage="llm",
            )
        if any(not 33 <= ord(char) <= 126 for char in api_key):
            raise ConfigurationError(
                f"{self.provider.upper()}_API_KEY contains invalid whitespace or non-ASCII characters. "
                "Re-save the GitHub Secret as a single line without surrounding quotes.",
                stage="llm",
            )
        super().__init__(max_attempts=settings.llm_max_attempts)
        self.settings = settings
        self.api_key = api_key
        self.model = model

    async def _invoke(self, *, system: str, prompt: str, kind: str) -> tuple[str, dict[str, Any]]:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        if self.provider == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/"
            headers["X-Title"] = "AI YouTube Studio"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system + "\nReturn only valid JSON matching the requested schema."},
                {"role": "user", "content": prompt},
            ],
            "temperature": self.settings.llm_temperature,
            "response_format": {"type": "json_object"},
        }
        if self.provider == "groq":
            payload["max_completion_tokens"] = 8192
            payload["reasoning_format"] = "hidden"
        else:
            payload["max_tokens"] = 8192
        try:
            async with asyncio.timeout(self.settings.llm_timeout_seconds):
                async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
                    response = await client.post(self.api_url, headers=headers, json=payload)
                    response.raise_for_status()
                    data = response.json()
        except httpx.TimeoutException as exc:
            raise NetworkError(f"{self.provider} request timed out: {exc}", stage=kind) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            detail = exc.response.text[:1000]
            if status == 429:
                raise QuotaError(f"{self.provider} rate limit/quota reached: {detail}", stage=kind) from exc
            if status in (401, 403):
                raise ConfigurationError(f"{self.provider} authentication failed: {detail}", stage=kind) from exc
            raise ProviderError(f"{self.provider} request failed ({status}): {detail}", stage=kind) from exc
        except (httpx.RequestError, TimeoutError) as exc:
            raise NetworkError(f"{self.provider} network error: {exc}", stage=kind) from exc
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.provider} returned an invalid response: {exc}", stage=kind) from exc

        try:
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, list):
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty message content")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderError(f"{self.provider} returned no usable message content", stage=kind) from exc
        usage = data.get("usage") or {}
        return content, usage_dict(
            provider=self.provider,
            model=data.get("model", self.model),
            prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
            output_tokens=int(usage.get("completion_tokens", 0) or 0),
            note=f"{self.provider}:{kind}",
        )


class OpenRouterLLM(OpenAICompatibleLLM):
    provider = "openrouter"
    api_url = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings, api_key=settings.openrouter_api_key, model=settings.openrouter_model)


class GroqLLM(OpenAICompatibleLLM):
    provider = "groq"
    api_url = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings, api_key=settings.groq_api_key, model=settings.groq_model)
