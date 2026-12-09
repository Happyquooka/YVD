"""Errors and bounded retry helpers.

Retries are always bounded, jittered, and only applied to transient failures.
Validation and security failures are never retried.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

logger = logging.getLogger(__name__)
T = TypeVar("T")


class StudioError(Exception):
    """Base class for classified application failures."""

    category = "application"
    retryable = False

    def __init__(self, message: str, *, stage: str | None = None):
        super().__init__(message)
        self.stage = stage


class ConfigurationError(StudioError):
    category = "configuration"


class ValidationError(StudioError):
    category = "validation"


class NetworkError(StudioError):
    category = "network"
    retryable = True


class QuotaError(StudioError):
    category = "quota"
    retryable = True


class ProviderError(StudioError):
    category = "provider"
    retryable = True


class TTSError(StudioError):
    category = "tts"
    retryable = True


class AssetError(StudioError):
    category = "asset"
    retryable = True


class RenderError(StudioError):
    category = "render"
    retryable = True


class QualityError(StudioError):
    category = "quality"


class DiskSpaceError(StudioError):
    category = "disk"


class DuplicateJobError(StudioError):
    category = "duplicate_job"


class PipelineCancelled(StudioError):
    category = "cancelled"


_TRANSIENT_MARKERS = (
    "timeout",
    "timed out",
    "connection reset",
    "connection aborted",
    "temporary failure",
    "temporarily unavailable",
    "429",
    "500",
    "502",
    "503",
    "504",
    "resource exhausted",
    "quota",
    "rate limit",
    "too many requests",
    "broken pipe",
    "econnreset",
    "network",
)


def classify_exception(exc: BaseException) -> tuple[str, bool]:
    if isinstance(exc, StudioError):
        return exc.category, exc.retryable
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return "timeout", True
    text = f"{type(exc).__name__}: {exc}".lower()
    if "quota" in text or "resource exhausted" in text or "429" in text:
        return "quota", True
    if "api key" in text or "unauthorized" in text or "permission" in text:
        return "configuration", False
    if any(marker in text for marker in _TRANSIENT_MARKERS):
        return "network", True
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return "validation", False
    return "application", False


async def with_retries(
    operation: Callable[[int], Awaitable[T]],
    *,
    attempts: int,
    base_delay: float = 1.5,
    max_delay: float = 25.0,
    stage: str = "unknown",
    on_retry: Callable[[int, BaseException, float], None] | None = None,
) -> T:
    """Run ``operation`` with bounded exponential backoff.

    ``operation`` receives the 1-based attempt number so callers can log it.
    The final exception is re-raised unchanged.
    """
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    last_error: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return await operation(attempt)
        except Exception as exc:  # noqa: BLE001 - classified below
            last_error = exc
            category, retryable = classify_exception(exc)
            if attempt >= attempts or not retryable:
                logger.error(
                    "Stage %s failed (%s, retryable=%s) on attempt %s/%s: %s",
                    stage,
                    category,
                    retryable,
                    attempt,
                    attempts,
                    exc,
                )
                raise
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            delay += random.uniform(0, delay * 0.25)
            logger.warning(
                "Stage %s transient failure (%s) attempt %s/%s; retrying in %.1fs: %s",
                stage,
                category,
                attempt,
                attempts,
                delay,
                exc,
            )
            if on_retry:
                on_retry(attempt, exc, delay)
            await asyncio.sleep(delay)
    assert last_error is not None
    raise last_error
