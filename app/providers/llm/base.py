"""LLM provider interface with JSON parsing, schema validation, and retries."""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from app.utils.retry import ProviderError

logger = logging.getLogger(__name__)


@dataclass
class LLMResult:
    data: dict[str, Any]
    text: str
    provider: str
    model: str
    usage: dict[str, Any] = field(default_factory=dict)


def extract_json(text: str) -> dict[str, Any]:
    """Extract a JSON object from a model response, tolerating code fences."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ProviderError("LLM response did not contain a JSON object")
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ProviderError("LLM response JSON must be an object")
    return parsed


class BaseLLM(ABC):
    provider = "base"
    model = "unknown"

    def __init__(self, max_attempts: int = 3) -> None:
        self.max_attempts = max_attempts

    @abstractmethod
    async def _invoke(self, *, system: str, prompt: str, kind: str) -> tuple[str, dict[str, Any]]:
        """Return raw text and usage metadata."""

    async def generate_json(
        self,
        *,
        kind: str,
        system: str,
        prompt: str,
        schema: type[BaseModel],
        stage: str,
        context: dict[str, Any] | None = None,
    ) -> LLMResult:
        attempts = max(1, self.max_attempts)
        feedback = ""
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            full_prompt = prompt if not feedback else f"{prompt}\n\n{feedback}"
            try:
                text, usage = await self._invoke(system=system, prompt=full_prompt, kind=kind)
            except Exception:
                raise
            try:
                payload = extract_json(text)
                validated = schema.model_validate(payload)
            except (ValidationError, ProviderError, json.JSONDecodeError) as exc:
                last_error = exc
                logger.warning(
                    "LLM JSON validation failed for %s (attempt %s/%s): %s",
                    kind,
                    attempt,
                    attempts,
                    str(exc)[:500],
                )
                feedback = (
                    "Your previous response failed validation. Return ONLY corrected JSON "
                    "matching the requested schema. Validation errors:\n"
                    f"{str(exc)[:1200]}"
                )
                continue
            usage = dict(usage or {})
            usage.setdefault("stage", stage)
            usage.setdefault("provider", self.provider)
            usage.setdefault("model", self.model)
            return LLMResult(
                data=validated.model_dump(mode="json"),
                text=text,
                provider=self.provider,
                model=self.model,
                usage=usage,
            )
        raise ProviderError(
            f"LLM output for '{kind}' failed schema validation after {attempts} attempts: "
            f"{last_error}"
        )


def usage_dict(
    *, provider: str, model: str, prompt_tokens: int = 0, output_tokens: int = 0, note: str = ""
) -> dict[str, Any]:
    total = prompt_tokens + output_tokens
    return {
        "provider": provider,
        "model": model,
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total,
        "estimated_cost_usd": 0.0,
        "note": note,
    }
