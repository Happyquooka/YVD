import os

from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def get_llm(temperature=0.35):
    """Return Groq as the primary chat model and Gemini as an optional fallback.

    Required secret: GROQ_API_KEY.
    Optional fallback secret: GEMINI_API_KEY.
    Model IDs can be overridden with GROQ_MODEL and GEMINI_MODEL.
    """
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not groq_key:
        raise RuntimeError(
            "GROQ_API_KEY is required. Add it to the GitHub Actions "
            "Environment named Prod."
        )

    groq_model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip()
    primary = ChatGroq(
        model=groq_model or DEFAULT_GROQ_MODEL,
        api_key=groq_key,
        temperature=temperature,
        max_retries=2,
        timeout=120,
    )

    # Gemini is strictly optional. A failed Groq call can fall back to Gemini
    # only when a Gemini key is configured; no fake/offline response is used.
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        return primary

    gemini_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    fallback = ChatGoogleGenerativeAI(
        model=gemini_model or DEFAULT_GEMINI_MODEL,
        google_api_key=gemini_key,
        temperature=temperature,
        max_retries=2,
        timeout=120,
    )
    return primary.with_fallbacks([fallback])
