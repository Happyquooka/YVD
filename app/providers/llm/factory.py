"""LLM provider factory."""

from __future__ import annotations

from app.config import Settings
from app.providers.llm.base import BaseLLM
from app.providers.llm.gemini import GeminiLLM
from app.providers.llm.heuristic import HeuristicLLM


def build_llm(settings: Settings) -> BaseLLM:
    provider = settings.effective_llm_provider
    if provider == "gemini":
        return GeminiLLM(settings)
    return HeuristicLLM()
