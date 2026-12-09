"""Microsoft Edge TTS adapter.

Edge TTS is a free Microsoft service that requires network access. It is not a
guaranteed permanent API; the provider interface keeps it replaceable.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from app.config import Settings
from app.providers.tts.base import BaseTTSProvider
from app.utils.retry import TTSError

logger = logging.getLogger(__name__)


class EdgeTTSProvider(BaseTTSProvider):
    name = "edge"
    file_extension = ".mp3"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def synthesize(
        self, text: str, output_path: Path, *, voice: str, rate: str = "+0%", pitch: str = "+0Hz"
    ) -> float:
        text = (text or "").strip()
        if not text:
            raise TTSError("Cannot synthesize empty narration", stage="narration")
        if len(text) > 5000:
            raise TTSError(
                f"Narration scene is too long for one TTS request ({len(text)} chars)",
                stage="narration",
            )
        try:
            import edge_tts
        except ImportError as exc:  # pragma: no cover
            raise TTSError("edge-tts is not installed. Run: pip install -e .", stage="narration") from exc
        output_path.parent.mkdir(parents=True, exist_ok=True)
        communicate = edge_tts.Communicate(
            text=text,
            voice=voice,
            rate=rate,
            pitch=pitch,
            volume=self.settings.tts_volume,
        )
        try:
            async with asyncio.timeout(self.settings.tts_timeout_seconds):
                await communicate.save(str(output_path))
        except TimeoutError as exc:
            raise TTSError("Edge TTS request timed out", stage="narration") from exc
        except Exception as exc:  # edge-tts raises several transport exceptions
            raise TTSError(f"Edge TTS synthesis failed: {exc}", stage="narration") from exc
        if not output_path.exists() or output_path.stat().st_size < 1000:
            raise TTSError("Edge TTS produced an empty audio file", stage="narration")
        from app.render.ffmpeg.probe import audio_duration

        duration = audio_duration(output_path)
        if duration <= 0:
            raise TTSError("Edge TTS produced audio with zero duration", stage="narration")
        return duration
