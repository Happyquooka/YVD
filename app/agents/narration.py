"""Narration Agent: scene-by-scene TTS, normalisation, combined audio."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from app.agents.base import BaseAgent
from app.config import Settings
from app.providers.llm.base import BaseLLM
from app.providers.tts.base import BaseTTSProvider
from app.render.ffmpeg.audio import concat_audio, normalize_audio
from app.render.ffmpeg.probe import audio_duration
from app.schemas import (
    JobInput,
    NarrationManifest,
    SceneAudio,
    Storyboard,
)
from app.utils.files import hash_text
from app.utils.retry import TTSError, ValidationError, with_retries

logger = logging.getLogger(__name__)


class NarrationAgent(BaseAgent):
    name = "narration"

    def __init__(self, settings: Settings, llm: BaseLLM, tts: BaseTTSProvider) -> None:
        super().__init__(settings, llm)
        self.tts = tts

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not state.get("storyboard"):
            raise ValidationError("Storyboard artifact is missing", stage="narration")
        storyboard = Storyboard.model_validate(state["storyboard"])
        preset = self.settings.render_preset(job_input.quality_preset)
        normalize = bool(preset.get("normalize_audio", True))
        voice = job_input.narration_voice
        rate = self.settings.tts_rate
        pitch = self.settings.tts_pitch
        workspace = self._workspace(state)
        raw_dir = workspace / "audio" / "raw"
        final_dir = workspace / "audio"
        raw_dir.mkdir(parents=True, exist_ok=True)
        final_dir.mkdir(parents=True, exist_ok=True)
        semaphore = asyncio.Semaphore(3)
        warnings: list[str] = []

        async def synthesize_scene(scene) -> SceneAudio:
            text = scene.narration.strip()
            text_hash = hash_text(f"{text}|{voice}|{rate}|{pitch}|v1")
            final_suffix = ".m4a" if normalize else self.tts.file_extension
            final_path = final_dir / f"{scene.scene_id}_{text_hash}{final_suffix}"
            if final_path.exists() and audio_duration(final_path) > 0.1:
                logger.info("Reusing cached narration for %s", scene.scene_id)
                return SceneAudio(
                    scene_id=scene.scene_id,
                    path=str(final_path),
                    duration_seconds=round(audio_duration(final_path), 3),
                    text_hash=text_hash,
                    text=text,
                    voice=voice,
                )
            raw_path = raw_dir / f"{scene.scene_id}_{text_hash}{self.tts.file_extension}"
            async with semaphore:

                async def do_tts(attempt: int) -> float:
                    logger.info("Synthesizing %s (attempt %s)", scene.scene_id, attempt)
                    return await self.tts.synthesize(
                        text, raw_path, voice=voice, rate=rate, pitch=pitch
                    )

                await with_retries(do_tts, attempts=2, stage="narration")
            produced = raw_path
            if normalize:
                produced = normalize_audio(raw_path, final_path, trim_silence=True, loudnorm=True)
            elif produced != final_path:
                final_path.write_bytes(produced.read_bytes())
                produced = final_path
            duration = audio_duration(produced)
            if duration <= 0.1:
                raise TTSError(
                    f"Narration audio for {scene.scene_id} has no measurable duration",
                    stage="narration",
                )
            return SceneAudio(
                scene_id=scene.scene_id,
                path=str(produced),
                duration_seconds=round(duration, 3),
                text_hash=text_hash,
                text=text,
                voice=voice,
            )

        scenes = await asyncio.gather(*(synthesize_scene(scene) for scene in storyboard.scenes))
        combined = final_dir / "combined_narration.m4a"
        try:
            concat_audio([Path(scene.path) for scene in scenes], combined)
        except Exception as exc:
            logger.warning("Combined narration could not be created: %s", exc)
            warnings.append("Combined narration file could not be created; scene audio is intact.")
            combined = None
        total = round(sum(scene.duration_seconds for scene in scenes), 3)
        output = NarrationManifest(
            job_id=state["job_id"],
            scenes=list(scenes),
            total_duration_seconds=total,
            combined_path=str(combined) if combined else "",
            provider=self.tts.name,
            voice=voice,
            rate=rate,
            pitch=pitch,
            normalized=normalize,
        )
        self.save_artifact(state, "production", "narration.json", output.model_dump(mode="json"))
        if self.tts.name == "mock":
            warnings.append(
                "Narration provider is 'mock': the audio is a test tone, not speech. "
                "Use TTS_PROVIDER=edge for real videos."
            )
        logger.info("Narration complete: %s scenes, %.1fs", len(scenes), total)
        return {
            "narration": output.model_dump(mode="json"),
            "warnings": warnings,
        }
