"""Required Manim renderer. Rendering failures are fatal; no alternate renderer is used."""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

from app.config import Settings
from app.render.templates.spec import SceneRenderRequest
from app.render.ffmpeg.probe import probe_video
from app.utils.retry import RenderError

logger = logging.getLogger(__name__)

_QUALITY_FLAGS = {
    "low_quality": "-ql",
    "medium_quality": "-qm",
    "high_quality": "-qh",
    "production_quality": "-qk",
}


def manim_available() -> bool:
    return shutil.which("manim") is not None and importlib.util.find_spec("manim") is not None


class ManimRenderer:
    def __init__(self, settings: Settings, *, quality: str = "medium_quality") -> None:
        self.settings = settings
        self.quality = quality if quality in _QUALITY_FLAGS else "medium_quality"
        self.scene_file = Path(__file__).with_name("generic_scene.py")

    def render(self, request: SceneRenderRequest) -> Path:
        if not manim_available():
            raise RenderError("Manim is required but the Manim executable/package is unavailable", stage="render")
        work = request.output_path.parent / f".manim_{request.scene_id}"
        work.mkdir(parents=True, exist_ok=True)
        spec_path = work / "spec.json"
        spec_path.write_text(
            json.dumps(
                {
                    "scene_id": request.scene_id,
                    "title": request.title_override or request.narration[:80],
                    "duration": request.duration,
                    "aspect": request.aspect,
                    "primitives": [primitive.model_dump(mode="json") for primitive in request.primitives],
                    "background": _hex(request.theme.background_top),
                    "surface": _hex(request.theme.surface),
                    "accent": _hex(request.theme.accent),
                    "accent_secondary": _hex(request.theme.accent_secondary),
                    "text": _hex(request.theme.text_primary),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        media_dir = work / "media"
        command = [
            "manim", _QUALITY_FLAGS[self.quality], "--format=mp4", "--disable_caching",
            "-r", f"{request.width},{request.height}", "--fps", str(request.fps),
            "--media_dir", str(media_dir), "-o", request.scene_id,
            str(self.scene_file), "PrimitiveScene",
        ]
        env = dict(os.environ)
        env["MANIM_SPEC_PATH"] = str(spec_path)
        env.setdefault("PYTHONPATH", str(Path.cwd()))
        logger.info("Rendering scene %s with Manim", request.scene_id)
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=self.settings.manim_timeout_seconds,
                env=env,
                cwd=str(Path.cwd()),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderError(
                f"Manim timed out rendering {request.scene_id} after {self.settings.manim_timeout_seconds}s",
                stage="render",
            ) from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "No Manim diagnostic output")[-1600:]
            raise RenderError(f"Manim failed for {request.scene_id}: {detail}", stage="render")
        candidates = sorted(
            media_dir.rglob(f"{request.scene_id}.mp4"), key=lambda path: path.stat().st_mtime
        )
        if not candidates:
            raise RenderError(f"Manim completed but produced no MP4 for {request.scene_id}", stage="render")
        source = candidates[-1]
        conformed = work / f"{request.scene_id}_conformed.mp4"
        if not self._conform(source, conformed, request):
            raise RenderError(f"Could not conform Manim output for {request.scene_id}", stage="render")
        shutil.copy2(conformed, request.output_path)
        return request.output_path

    def _conform(self, source: Path, output: Path, request: SceneRenderRequest) -> bool:
        command = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(source),
            "-vf",
            (
                f"scale={request.width}:{request.height}:force_original_aspect_ratio=decrease,"
                f"pad={request.width}:{request.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={request.fps}"
            ),
            "-t", f"{request.duration:.3f}", "-an", "-c:v", "libx264",
            "-preset", request.x264_preset, "-crf", str(request.x264_crf),
            "-pix_fmt", "yuv420p", str(output),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=900, check=False)
        if result.returncode != 0 or not output.exists():
            logger.warning("Could not conform Manim output: %s", result.stderr[-400:])
            return False
        info = probe_video(output)
        return info.has_video and info.duration_seconds > 0.2


def _hex(value: str) -> str:
    value = value.lstrip("#")
    return f"#{value}"
