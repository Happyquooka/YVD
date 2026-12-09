"""Text-to-speech provider interface."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from pathlib import Path

logger = logging.getLogger(__name__)


class BaseTTSProvider(ABC):
    name = "base"
    file_extension = ".wav"

    @abstractmethod
    async def synthesize(
        self, text: str, output_path: Path, *, voice: str, rate: str = "+0%", pitch: str = "+0Hz"
    ) -> float:
        """Create audio for ``text`` and return its duration in seconds."""

    @staticmethod
    def estimate_duration(text: str) -> float:
        words = max(1, len(text.split()))
        return max(1.0, round(words / 2.4, 2))
