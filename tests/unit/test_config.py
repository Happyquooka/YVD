"""Configuration resolution, presets, and secret redaction."""

from __future__ import annotations

import pytest

from app.config import ConfigError, Settings


class TestProviderResolution:
    def test_auto_without_key_uses_heuristic(self):
        settings = Settings(llm_provider="auto", gemini_api_key="")
        assert settings.effective_llm_provider == "heuristic"

    def test_auto_with_key_uses_gemini(self):
        settings = Settings(llm_provider="auto", gemini_api_key="abc123")
        assert settings.effective_llm_provider == "gemini"

    def test_explicit_heuristic_never_uses_key(self):
        settings = Settings(llm_provider="heuristic", gemini_api_key="abc123")
        assert settings.effective_llm_provider == "heuristic"


class TestPresets:
    @pytest.mark.parametrize("name", ["draft", "standard", "ultra"])
    def test_all_presets_load(self, settings, name):
        preset = settings.render_preset(name)
        assert preset["name"] == name
        assert preset["long_width"] > 0
        assert preset["long_height"] > 0
        assert preset["shorts_width"] > 0
        assert preset["shorts_height"] > 0
        assert preset["fps"] > 0

    def test_unknown_preset_raises(self, settings):
        with pytest.raises(ConfigError):
            settings.render_preset("imax")

    def test_shorts_preset_is_portrait(self, settings):
        preset = settings.render_preset("standard")
        assert preset["shorts_height"] > preset["shorts_width"]
        assert preset["long_width"] > preset["long_height"]


class TestRedaction:
    def test_secrets_are_masked(self):
        settings = Settings(gemini_api_key="super-secret", search_api_key="tavily-secret")
        redacted = settings.redacted()
        assert redacted["gemini_api_key"] == "***"
        assert redacted["search_api_key"] == "***"
        assert "super-secret" not in str(redacted)


class TestValidation:
    def test_scene_target_must_exceed_minimum(self):
        with pytest.raises(Exception):
            Settings(scene_min_seconds=10, scene_target_seconds=5)
