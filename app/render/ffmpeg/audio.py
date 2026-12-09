"""Audio normalization, concatenation, and silence helpers."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from app.render.ffmpeg.probe import audio_duration
from app.utils.retry import RenderError

logger = logging.getLogger(__name__)


def _run(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def normalize_audio(
    source: Path,
    output: Path,
    *,
    trim_silence: bool = True,
    loudnorm: bool = True,
) -> Path:
    """Trim leading/trailing silence and normalise to about -16 LUFS."""
    output.parent.mkdir(parents=True, exist_ok=True)
    filters: list[str] = []
    if trim_silence:
        filters.append(
            "silenceremove=start_periods=1:start_duration=0.08:start_threshold=-45dB:"
            "stop_periods=-1:stop_duration=0.12:stop_threshold=-45dB"
        )
    if loudnorm:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    codec = ["-c:a", "aac", "-b:a", "192k"] if output.suffix.lower() in {".m4a", ".mp4"} else ["-c:a", "pcm_s16le"]
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(source),
        "-af", ",".join(filters) if filters else "anull",
        "-ar", "48000", "-ac", "2", *codec, str(output),
    ]
    result = _run(cmd)
    if result.returncode != 0 or not output.exists() or output.stat().st_size < 1000:
        logger.warning("Audio normalization failed (%s); using original audio", result.stderr[:300])
        output.unlink(missing_ok=True)
        if source.suffix == output.suffix:
            return source
        fallback = output.with_suffix(source.suffix)
        fallback.write_bytes(source.read_bytes())
        return fallback
    if audio_duration(output) <= 0.05:
        output.unlink(missing_ok=True)
        raise RenderError(f"Normalized audio has no duration: {source}")
    return output


def concat_audio(paths: list[Path], output: Path) -> Path:
    if not paths:
        raise RenderError("No audio files to concatenate")
    output.parent.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = []
    for path in paths:
        inputs.extend(["-i", str(path)])
    streams = "".join(f"[{index}:a]" for index in range(len(paths)))
    filter_complex = f"{streams}concat=n={len(paths)}:v=0:a=1[a]"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs,
        "-filter_complex", filter_complex, "-map", "[a]", "-ar", "48000", "-ac", "2",
        "-c:a", "aac", "-b:a", "192k", str(output),
    ]
    result = _run(cmd, timeout=600)
    if result.returncode != 0 or not output.exists():
        raise RenderError(f"Audio concatenation failed: {result.stderr[:400]}")
    return output


def make_silence(output: Path, duration: float, sample_rate: int = 48000) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
            "-i", f"anullsrc=r={sample_rate}:cl=stereo", "-t", f"{max(0.1, duration):.3f}",
            "-c:a", "pcm_s16le", str(output),
        ],
        timeout=120,
    )
    if result.returncode != 0 or not output.exists():
        raise RenderError(f"Could not create silence: {result.stderr[:300]}")
    return output
