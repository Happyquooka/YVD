"""FFprobe / FFmpeg inspection helpers used by rendering and QA."""

from __future__ import annotations

import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.utils.retry import RenderError

logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    path: str
    exists: bool
    size_bytes: int = 0
    duration_seconds: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_codec: str = ""
    audio_codec: str = ""
    has_video: bool = False
    has_audio: bool = False
    format_name: str = ""


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def ffprobe_json(path: Path, timeout: int = 60) -> dict:
    if not path.exists():
        raise RenderError(f"Media file does not exist: {path}")
    result = _run(
        [
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ],
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RenderError(f"ffprobe failed for {path}: {result.stderr.strip()[:400]}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RenderError(f"ffprobe returned invalid JSON for {path}") from exc


def _fraction(value: str | None) -> float:
    if not value:
        return 0.0
    try:
        if "/" in value:
            numerator, denominator = value.split("/", 1)
            return float(numerator) / float(denominator) if float(denominator) else 0.0
        return float(value)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_video(path: Path) -> VideoInfo:
    info = VideoInfo(
        path=str(path),
        exists=path.exists() and path.is_file(),
        size_bytes=path.stat().st_size if path.exists() else 0,
    )
    if not info.exists:
        return info
    try:
        payload = ffprobe_json(path)
    except RenderError:
        return info
    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}
    info.duration_seconds = float(fmt.get("duration") or 0.0)
    info.format_name = str(fmt.get("format_name") or "")
    for stream in streams:
        codec_type = stream.get("codec_type")
        if codec_type == "video" and not info.has_video:
            info.has_video = True
            info.video_codec = str(stream.get("codec_name") or "")
            info.width = int(stream.get("width") or 0)
            info.height = int(stream.get("height") or 0)
            info.fps = _fraction(stream.get("avg_frame_rate")) or _fraction(
                stream.get("r_frame_rate")
            )
            if not info.duration_seconds:
                info.duration_seconds = float(stream.get("duration") or 0.0)
        elif codec_type == "audio" and not info.has_audio:
            info.has_audio = True
            info.audio_codec = str(stream.get("codec_name") or "")
    return info


def audio_duration(path: Path) -> float:
    try:
        return probe_video(path).duration_seconds
    except Exception:
        return 0.0


def measure_volume(path: Path) -> dict[str, float]:
    result = _run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        timeout=180,
    )
    output = result.stderr or ""
    mean = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?) dB", output)
    peak = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?) dB", output)
    return {
        "mean_volume_db": float(mean.group(1)) if mean else -99.0,
        "max_volume_db": float(peak.group(1)) if peak else -99.0,
    }


def detect_black_frames(path: Path, min_duration: float = 0.4) -> list[dict[str, float]]:
    result = _run(
        [
            "ffmpeg", "-hide_banner", "-i", str(path), "-vf",
            f"blackdetect=d={min_duration}:pix_th=0.08", "-an", "-f", "null", "-",
        ],
        timeout=300,
    )
    segments: list[dict[str, float]] = []
    for match in re.finditer(
        r"black_start:(\d+(?:\.\d+)?)\s+black_end:(\d+(?:\.\d+)?)\s+black_duration:(\d+(?:\.\d+)?)",
        result.stderr or "",
    ):
        segments.append(
            {
                "start": float(match.group(1)),
                "end": float(match.group(2)),
                "duration": float(match.group(3)),
            }
        )
    return segments


def extract_frame(path: Path, output: Path, timestamp: float = 2.0) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss",
            f"{max(0.0, timestamp):.3f}", "-i", str(path), "-frames:v", "1",
            "-q:v", "2", str(output),
        ],
        timeout=120,
    )
    if result.returncode != 0 or not output.exists():
        raise RenderError(f"Could not extract a frame from {path}: {result.stderr[:300]}")
    return output
