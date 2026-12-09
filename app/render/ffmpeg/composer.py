"""FFmpeg composition: muxing, concatenation, music, subtitles, loudness."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

from app.render.ffmpeg.audio import make_silence
from app.utils.retry import RenderError

logger = logging.getLogger(__name__)


def _run(command: list[str], *, timeout: int = 1800) -> subprocess.CompletedProcess:
    logger.debug("ffmpeg: %s", " ".join(command))
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def _escape_subtitle_path(path: Path) -> str:
    value = path.resolve().as_posix()
    value = value.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return value


def mux_scene(
    video: Path,
    audio: Path,
    output: Path,
    *,
    audio_bitrate: str = "192k",
) -> Path:
    if not video.exists():
        raise RenderError(f"Scene video missing: {video}")
    if not audio.exists():
        raise RenderError(f"Scene audio missing: {audio}")
    output.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(video), "-i", str(audio),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-af", "apad=pad_dur=0.7", "-c:a", "aac",
            "-b:a", audio_bitrate, "-ar", "48000", "-ac", "2",
            "-shortest", "-movflags", "+faststart", str(output),
        ]
    )
    if result.returncode != 0 or not output.exists():
        raise RenderError(f"Could not mux scene {video.name}: {result.stderr[-500:]}")
    return output


def mux_bookend(
    video: Path,
    output: Path,
    *,
    duration: float,
    audio_bitrate: str = "192k",
) -> Path:
    silence = output.parent / f".{output.stem}_silence.wav"
    make_silence(silence, duration)
    try:
        return mux_scene(video, silence, output, audio_bitrate=audio_bitrate)
    finally:
        silence.unlink(missing_ok=True)


def concat_clips(
    clips: list[Path],
    output: Path,
    *,
    width: int,
    height: int,
    fps: int,
    x264_preset: str = "medium",
    x264_crf: int = 20,
    audio_bitrate: str = "192k",
) -> Path:
    if not clips:
        raise RenderError("No clips to concatenate")
    for clip in clips:
        if not clip.exists() or clip.stat().st_size < 1000:
            raise RenderError(f"Clip is missing or empty: {clip}")
    output.parent.mkdir(parents=True, exist_ok=True)
    list_file = output.parent / f".{output.stem}_concat.txt"
    list_file.write_text(
        "\n".join(f"file '{clip.resolve().as_posix()}'" for clip in clips) + "\n",
        encoding="utf-8",
    )
    base = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(list_file)]
    fast = [*base, "-c", "copy", "-movflags", "+faststart", str(output)]
    result = _run(fast)
    if result.returncode != 0 or not output.exists():
        logger.warning("Stream-copy concat failed; re-encoding the timeline")
        reencode = [
            *base, "-c:v", "libx264", "-preset", x264_preset, "-crf", str(x264_crf),
            "-r", str(fps), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a",
            audio_bitrate, "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(output),
        ]
        result = _run(reencode)
    list_file.unlink(missing_ok=True)
    if result.returncode != 0 or not output.exists():
        raise RenderError(f"Timeline concatenation failed: {result.stderr[-600:]}")
    return output


def finalize_video(
    video: Path,
    output: Path,
    *,
    subtitles: Path | None = None,
    burn_subtitles: bool = False,
    music: Path | None = None,
    music_volume: float = 0.12,
    normalize_audio: bool = True,
    x264_preset: str = "medium",
    x264_crf: int = 20,
    audio_bitrate: str = "192k",
    fps: int = 30,
    width: int = 1920,
    height: int = 1080,
    subtitle_font_size: int = 18,
) -> Path:
    if not video.exists():
        raise RenderError(f"Timeline missing: {video}")
    if music is not None and (not music.exists() or music.stat().st_size == 0):
        logger.warning("Background music file is missing; continuing without music")
        music = None
    if burn_subtitles and (subtitles is None or not subtitles.exists()):
        logger.warning("Subtitles requested but missing; continuing without burned captions")
        burn_subtitles = False

    output.parent.mkdir(parents=True, exist_ok=True)
    filters: list[str] = []
    maps: list[str] = []
    video_reencode = False
    audio_reencode = False

    if burn_subtitles and subtitles is not None:
        style = (
            f"FontName=DejaVu Sans,FontSize={subtitle_font_size},PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H90000000,BorderStyle=1,Outline=1,Shadow=0,MarginV=36,Alignment=2"
        )
        filters.append(f"[0:v]subtitles='{_escape_subtitle_path(subtitles)}':force_style='{style}'[v]")
        maps.extend(["-map", "[v]"])
        video_reencode = True
    else:
        maps.extend(["-map", "0:v:0"])

    audio_label = "0:a:0"
    if normalize_audio or music is not None:
        parts: list[str] = []
        current = "[0:a]"
        if normalize_audio:
            parts.append(f"{current}loudnorm=I=-16:TP=-1.5:LRA=11[a_norm]")
            current = "[a_norm]"
        if music is not None:
            parts.append(f"[1:a]volume={max(0.0, min(1.0, music_volume))}[bg]")
            parts.append(f"{current}[bg]amix=inputs=2:duration=first:dropout_transition=2[a_mix]")
            current = "[a_mix]"
        filters.extend(parts)
        audio_label = current
        audio_reencode = True
    maps.extend(["-map", audio_label])

    if not filters:
        result = _run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
                "-c", "copy", "-movflags", "+faststart", str(output),
            ]
        )
        if result.returncode != 0 or not output.exists():
            raise RenderError(f"Final copy failed: {result.stderr[-500:]}")
        return output

    command = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video)]
    if music is not None:
        command.extend(["-stream_loop", "-1", "-i", str(music)])
    command.extend(["-filter_complex", ";".join(filters), *maps])
    if video_reencode:
        command.extend(
            [
                "-c:v", "libx264", "-preset", x264_preset, "-crf", str(x264_crf),
                "-r", str(fps), "-pix_fmt", "yuv420p", "-s", f"{width}x{height}",
            ]
        )
    else:
        command.extend(["-c:v", "copy"])
    if audio_reencode:
        command.extend(["-c:a", "aac", "-b:a", audio_bitrate, "-ar", "48000", "-ac", "2"])
    else:
        command.extend(["-c:a", "copy"])
    command.extend(["-movflags", "+faststart", str(output)])
    result = _run(command)
    if result.returncode != 0 or not output.exists() or output.stat().st_size < 1000:
        raise RenderError(f"Final composition failed: {result.stderr[-800:]}")
    return output
