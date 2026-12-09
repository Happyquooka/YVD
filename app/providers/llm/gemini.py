"""Google Gemini adapter (free-tier-first) via the official AI Studio SDK."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.config import Settings
from app.providers.llm.base import BaseLLM, usage_dict
from app.utils.retry import ConfigurationError, NetworkError, ProviderError, QuotaError

logger = logging.getLogger(__name__)


class GeminiLLM(BaseLLM):
    provider = "gemini"

    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured. Set it in .env or repository secrets.",
                stage="llm",
            )
        super().__init__(max_attempts=settings.llm_max_attempts)
        self.settings = settings
        self.model = settings.gemini_model
        self._genai: Any | None = None

    def _load(self) -> Any:
        if self._genai is None:
            try:
                import google.generativeai as genai
            except ImportError as exc:  # pragma: no cover
                raise ConfigurationError(
                    "google-generativeai is not installed. Run: pip install -e ."
                ) from exc
            genai.configure(api_key=self.settings.gemini_api_key)
            self._genai = genai
        return self._genai

    async def _invoke(self, *, system: str, prompt: str, kind: str) -> tuple[str, dict[str, Any]]:
        genai = self._load()
        generation_config = {
            "temperature": self.settings.gemini_temperature,
            "response_mime_type": "application/json",
            "max_output_tokens": 8192,
        }
        model = genai.GenerativeModel(
            model_name=self.settings.gemini_model,
            system_instruction=system,
            generation_config=generation_config,
        )
        try:
            async with asyncio.timeout(self.settings.llm_timeout_seconds):
                response = await model.generate_content_async(prompt)
        except Exception as exc:  # map SDK exceptions to our categories
            name = type(exc).__name__.lower()
            text = str(exc).lower()
            if "resourceexhausted" in name or "quota" in text or "429" in text:
                raise QuotaError(f"Gemini quota exhausted: {exc}", stage=kind) from exc
            if "deadline" in name or "timeout" in text:
                raise NetworkError(f"Gemini request timed out: {exc}", stage=kind) from exc
            if "unauthenticated" in name or "permission" in name or "api key" in text:
                raise ConfigurationError(f"Gemini authentication failed: {exc}", stage=kind) from exc
            raise ProviderError(f"Gemini request failed: {exc}", stage=kind) from exc

        try:
            text = response.text
        except Exception as exc:  # blocked / empty candidate
            raise ProviderError(
                f"Gemini returned no usable text (safety block or empty response): {exc}",
                stage=kind,
            ) from exc
        usage = getattr(response, "usage_metadata", None)
        payload = usage_dict(
            provider=self.provider,
            model=self.settings.gemini_model,
            prompt_tokens=int(getattr(usage, "prompt_token_count", 0) or 0),
            output_tokens=int(getattr(usage, "candidates_token_count", 0) or 0),
            note=f"gemini:{kind}",
        )
        return text, payload
