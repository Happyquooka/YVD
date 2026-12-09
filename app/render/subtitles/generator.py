"""Subtitle generation and validation (SRT)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class Caption:
    index: int
    start: float
    end: float
    text: str


@dataclass
class SceneTiming:
    scene_id: str
    text: str
    start: float
    duration: float


def format_srt_time(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def chunk_text(text: str, *, max_chars: int = 44, max_words: int = 12) -> list[str]:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    for sentence in sentences:
        words = sentence.split()
        if not words:
            continue
        current: list[str] = []
        for word in words:
            candidate = " ".join(current + [word])
            if current and (len(candidate) > max_chars or len(current) + 1 > max_words):
                chunks.append(" ".join(current))
                current = [word]
            else:
                current.append(word)
        if current:
            chunks.append(" ".join(current))
    # Merge very short trailing chunks into the previous caption.
    merged: list[str] = []
    for chunk in chunks:
        if merged and len(chunk.split()) <= 2 and len(merged[-1]) + len(chunk) + 1 <= max_chars + 12:
            merged[-1] = f"{merged[-1]} {chunk}"
        else:
            merged.append(chunk)
    return [chunk for chunk in merged if chunk.strip()]


def captions_for_timeline(
    timings: list[SceneTiming],
    *,
    max_chars: int = 44,
    max_words: int = 12,
) -> list[Caption]:
    captions: list[Caption] = []
    index = 1
    for scene in timings:
        if scene.duration <= 0:
            continue
        chunks = chunk_text(scene.text, max_chars=max_chars, max_words=max_words)
        if not chunks:
            continue
        weights = [max(1, len(chunk.replace(" ", ""))) for chunk in chunks]
        total_weight = sum(weights)
        cursor = scene.start
        for position, (chunk, weight) in enumerate(zip(chunks, weights, strict=True)):
            share = scene.duration * weight / total_weight
            start = cursor
            end = cursor + share
            if position == len(chunks) - 1:
                end = scene.start + scene.duration
            end = max(end, start + 0.6)
            if end > scene.start + scene.duration:
                end = scene.start + scene.duration
                start = min(start, max(scene.start, end - 0.6))
            captions.append(Caption(index=index, start=start, end=end, text=chunk))
            index += 1
            cursor = end
    return captions


def write_srt(captions: list[Caption], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for caption in captions:
        lines.extend(
            [
                str(caption.index),
                f"{format_srt_time(caption.start)} --> {format_srt_time(caption.end)}",
                caption.text,
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


_SRT_TIME = re.compile(
    r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})$"
)


def parse_srt(path: Path) -> list[Caption]:
    if not path.exists():
        return []
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return []
    blocks = re.split(r"\n\s*\n", content)
    captions: list[Caption] = []
    for block in blocks:
        lines = [line for line in block.splitlines() if line.strip()]
        if len(lines) < 3:
            continue
        try:
            index = int(lines[0].strip())
        except ValueError:
            continue
        match = _SRT_TIME.match(lines[1].strip())
        if not match:
            continue
        h1, m1, s1, ms1, h2, m2, s2, ms2 = (int(group) for group in match.groups())
        start = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000
        end = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000
        captions.append(Caption(index, start, end, " ".join(lines[2:]).strip()))
    return captions


def validate_srt(path: Path) -> tuple[bool, str]:
    if not path.exists() or path.stat().st_size == 0:
        return False, "subtitle file is missing or empty"
    captions = parse_srt(path)
    if not captions:
        return False, "subtitle file contains no valid cues"
    previous_end = -1.0
    for caption in captions:
        if caption.start < 0 or caption.end <= caption.start:
            return False, f"cue {caption.index} has an invalid time range"
        if caption.start < previous_end - 0.01:
            return False, f"cue {caption.index} overlaps or is out of order"
        if not caption.text.strip():
            return False, f"cue {caption.index} has no text"
        previous_end = caption.end
    return True, f"{len(captions)} valid cues"
