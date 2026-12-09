"""Provider behaviour: offline LLM, TTS selection, and content-free defaults."""

from __future__ import annotations

import json

import pytest

from app.providers.assets.factory import build_asset_provider
from app.providers.llm.base import extract_json
from app.providers.llm.factory import build_llm
from app.providers.llm.heuristic import HeuristicLLM
from app.providers.llm.openai_compatible import GroqLLM, OpenRouterLLM
from app.providers.search.base import NullSearchProvider
from app.providers.search.factory import build_search_provider
from app.providers.tts.factory import build_tts_provider
from app.providers.tts.mock import MockTTSProvider
from app.schemas import FactCheckReview, ScriptDraft


class TestExtractJson:
    def test_plain_object(self):
        assert extract_json('{"a": 1}') == {"a": 1}

    def test_code_fence(self):
        assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}

    def test_surrounding_prose(self):
        assert extract_json('Here you go:\n{"a": 1}\nDone.') == {"a": 1}

    def test_non_object_rejected(self):
        with pytest.raises(Exception):
            extract_json("[1, 2, 3]")


class TestHeuristicLLM:
    @pytest.mark.asyncio
    async def test_script_contract(self):
        llm = HeuristicLLM()
        context = {
            "topic": "How tides work",
            "target_seconds": 120,
            "claims": [
                {
                    "id": "c1",
                    "statement": "Tides are caused by the gravitational pull of the Moon.",
                    "details": "The Moon's gravity creates bulges in the ocean.",
                    "source_ids": ["src_01"],
                    "numeric": False,
                    "status": "supported",
                }
            ],
        }
        result = await llm.generate_json(
            kind="script",
            system="test",
            prompt="CONTEXT_JSON:\n" + json.dumps(context),
            schema=ScriptDraft,
            stage="script",
            context=context,
        )
        assert result.provider == "heuristic"
        assert result.data["title"]
        assert len(result.data["sections"]) >= 2
        assert result.usage["estimated_cost_usd"] == 0.0

    @pytest.mark.asyncio
    async def test_fact_check_contract(self):
        llm = HeuristicLLM()
        context = {
            "claims": [
                {"id": "c1", "statement": "A sourced claim.", "source_ids": ["s1"], "numeric": False},
                {"id": "c2", "statement": "An unsourced number: 42%.", "source_ids": [], "numeric": True},
            ]
        }
        result = await llm.generate_json(
            kind="fact_check",
            system="test",
            prompt="CONTEXT_JSON:\n" + json.dumps(context),
            schema=FactCheckReview,
            stage="fact_check",
            context=context,
        )
        statuses = {item["claim_id"]: item["status"] for item in result.data["claims"]}
        assert statuses["c1"] == "supported"
        assert statuses["c2"] == "unsupported"

    @pytest.mark.asyncio
    async def test_unknown_kind_fails(self):
        llm = HeuristicLLM()
        with pytest.raises(ValueError):
            await llm.generate_json(
                kind="unknown",
                system="test",
                prompt="CONTEXT_JSON:\n{}",
                schema=ScriptDraft,
                stage="x",
            )


class TestFactories:
    def test_llm_factory_auto_is_offline_without_key(self, settings):
        settings.llm_provider = "auto"
        settings.openrouter_api_key = ""
        settings.groq_api_key = ""
        assert isinstance(build_llm(settings), HeuristicLLM)

    def test_llm_factory_selects_openrouter_and_groq(self, settings):
        settings.llm_provider = "openrouter"
        settings.openrouter_api_key = "test"
        assert isinstance(build_llm(settings), OpenRouterLLM)
        settings.llm_provider = "groq"
        settings.groq_api_key = "test"
        assert isinstance(build_llm(settings), GroqLLM)

    def test_tts_factory_selects_mock(self, settings):
        settings.tts_provider = "mock"
        assert isinstance(build_tts_provider(settings), MockTTSProvider)

    def test_search_factory_none(self, settings):
        settings.search_provider = "none"
        assert isinstance(build_search_provider(settings), NullSearchProvider)

    def test_asset_factory_disabled_returns_null(self, settings):
        settings.enable_assets = False
        assert build_asset_provider(settings).name == "none"

    @pytest.mark.asyncio
    async def test_mock_tts_writes_playable_wav(self, settings, tmp_path):
        provider = MockTTSProvider(settings)
        path = tmp_path / "sample.wav"
        duration = await provider.synthesize(
            "This is a short test sentence for narration.",
            path,
            voice="en-US-AriaNeural",
        )
        assert duration > 0
        assert path.exists() and path.stat().st_size > 1000
        assert path.read_bytes()[:4] == b"RIFF"
