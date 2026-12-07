import os
import subprocess
from typing import Optional

import edge_tts

from app.config import get_settings


class TTSEngine:
    async def synthesize(
        self, text: str, output_path: str, voice: Optional[str] = None
    ) -> float:
        if not text or not text.strip():
            raise ValueError("TTS input text cannot be empty.")

        settings = get_settings()
        selected_voice = voice or settings.tts_voice or "en-US-AriaNeural"
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        # Fail closed: never substitute silence or fabricated MP3 bytes.
        communicate = edge_tts.Communicate(text.strip(), selected_voice)
        await communicate.save(output_path)

        if not os.path.isfile(output_path) or os.path.getsize(output_path) < 256:
            raise RuntimeError(f"Edge TTS did not produce a valid audio file: {output_path}")

        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                output_path,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        try:
            duration = float(result.stdout.strip())
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"Could not read generated audio duration: {output_path}") from exc

        if duration <= 0:
            raise RuntimeError(f"Generated audio has an invalid duration: {output_path}")
        return duration


def get_tts_engine() -> TTSEngine:
    return TTSEngine()
