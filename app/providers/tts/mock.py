"""Silent TTS used by offline tests and CI.

It produces a valid WAV track whose duration is estimated from the text, so the
entire rendering/QA pipeline can be exercised without network access.
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

from app.config import Settings
from app.providers.tts.base import BaseTTSProvider


class MockTTSProvider(BaseTTSProvider):
    name = "mock"
    file_extension = ".wav"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def synthesize(
        self, text: str, output_path: Path, *, voice: str, rate: str = "+0%", pitch: str = "+0Hz"
    ) -> float:
        duration = self.estimate_duration(text)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sample_rate = 24000
        frames = int(duration * sample_rate)
        with wave.open(str(output_path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            # A barely-audible low tone avoids "silence detection" while keeping
            # QA audio-level checks meaningful in offline mode.
            amplitude = 220
            for index in range(frames):
                value = int(amplitude * math.sin(2 * math.pi * 220 * index / sample_rate))
                handle.writeframesraw(value.to_bytes(2, "little", signed=True))
        return duration
