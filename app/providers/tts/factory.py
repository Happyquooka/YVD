"""TTS provider factory."""

from __future__ import annotations

from app.config import Settings
from app.providers.tts.base import BaseTTSProvider
from app.providers.tts.edge import EdgeTTSProvider
from app.providers.tts.mock import MockTTSProvider


def build_tts_provider(settings: Settings) -> BaseTTSProvider:
    if settings.tts_provider == "mock":
        return MockTTSProvider(settings)
    return EdgeTTSProvider(settings)
