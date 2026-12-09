"""LLM provider factory."""

from app.config import Settings
from app.providers.llm.base import BaseLLM
from app.providers.llm.heuristic import HeuristicLLM
from app.providers.llm.openai_compatible import GroqLLM, OpenRouterLLM


def build_llm(settings: Settings) -> BaseLLM:
    provider = settings.effective_llm_provider
    if provider == "openrouter":
        return OpenRouterLLM(settings)
    if provider == "groq":
        return GroqLLM(settings)
    return HeuristicLLM()
