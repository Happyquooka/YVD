import pytest

import app.providers.llm.gemini as llm_provider


def test_groq_is_primary_and_uses_configured_model(monkeypatch):
    captured = {}

    class FakeGroq:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(llm_provider, "ChatGroq", FakeGroq)
    monkeypatch.setenv("GROQ_API_KEY", "groq-test-key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    model = llm_provider.get_llm(temperature=0.1)

    assert isinstance(model, FakeGroq)
    assert captured["model"] == "openai/gpt-oss-120b"
    assert captured["api_key"] == "groq-test-key"
    assert captured["temperature"] == 0.1


def test_gemini_is_optional_fallback(monkeypatch):
    captured = {}

    class FakeGemini:
        def __init__(self, **kwargs):
            captured["gemini"] = kwargs

    class FakeGroq:
        def __init__(self, **kwargs):
            captured["groq"] = kwargs

        def with_fallbacks(self, fallbacks):
            captured["fallbacks"] = fallbacks
            return self

    monkeypatch.setattr(llm_provider, "ChatGroq", FakeGroq)
    monkeypatch.setattr(llm_provider, "ChatGoogleGenerativeAI", FakeGemini)
    monkeypatch.setenv("GROQ_API_KEY", "groq-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    model = llm_provider.get_llm()

    assert isinstance(model, FakeGroq)
    assert captured["groq"]["model"] == "openai/gpt-oss-120b"
    assert captured["gemini"]["model"] == "gemini-3.5-flash-lite"
    assert len(captured["fallbacks"]) == 1


def test_missing_groq_key_fails_clearly(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="GROQ_API_KEY is required"):
        llm_provider.get_llm()
