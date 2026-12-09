"""Time and stage-timing helpers."""

from __future__ import annotations

import time
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Iterator


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_now() -> str:
    return utc_now().isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


@contextmanager
def timer() -> Iterator[dict]:
    started = time.perf_counter()
    box: dict = {"started": started}
    try:
        yield box
    finally:
        box["duration_seconds"] = round(time.perf_counter() - started, 3)


def elapsed_seconds(started_iso: str) -> float:
    try:
        return round((utc_now() - parse_iso(started_iso)).total_seconds(), 3)
    except (ValueError, TypeError):
        return 0.0
