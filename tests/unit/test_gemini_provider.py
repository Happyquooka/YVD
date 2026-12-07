import pytest

import app.providers.llm.gemini as gemini


def test_get_llm_uses_supported_default_model(monkeypatch):
    captured = {}

    class FakeChatGoogleGenerativeAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(
        gemini, "ChatGoogleGenerativeAI", FakeChatGoogleGenerativeAI
    )
    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    gemini.get_llm(temperature=0.1)

    assert captured["model"] == "gemini-3.5-flash-lite"
    assert captured["google_api_key"] == "unit-test-key"
    assert captured["temperature"] == 0.1


def test_get_llm_respects_model_override(monkeypatch):
    captured = {}

    class FakeChatGoogleGenerativeAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(
        gemini, "ChatGoogleGenerativeAI", FakeChatGoogleGenerativeAI
    )
    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")

    gemini.get_llm()

    assert captured["model"] == "gemini-test-model"


def test_get_llm_rejects_missing_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is required"):
        gemini.get_llm()
