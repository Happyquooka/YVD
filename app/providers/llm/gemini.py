import os

from langchain_google_genai import ChatGoogleGenerativeAI

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def get_llm(temperature=0.35):
    """Create the configured Gemini chat model.

    GEMINI_MODEL can override the default for accounts with a different
    model allowlist. The default follows Google's replacement for the
    retired gemini-2.5-flash model.
    """
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is required; no mock fallback.")

    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    if not model:
        model = DEFAULT_GEMINI_MODEL

    return ChatGoogleGenerativeAI(
        model=model,
        google_api_key=key,
        temperature=temperature,
        max_retries=2,
        timeout=120,
    )
