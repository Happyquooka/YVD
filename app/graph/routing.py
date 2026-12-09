"""Deterministic routing for the 15-stage workflow."""

from __future__ import annotations

import logging
from typing import Any, Callable

from app.schemas import JobInput, QAResult, RenderManifest

logger = logging.getLogger(__name__)


def failed(state: dict[str, Any]) -> bool:
    return bool(state.get("failed_stage"))


def next_or_finalize(next_stage: str) -> Callable[[dict[str, Any]], str]:
    def router(state: dict[str, Any]) -> str:
        return "finalize_job" if failed(state) else next_stage

    return router


def route_after_validate(state: dict[str, Any]) -> str:
    return "finalize_job" if failed(state) else "research"


def _render(state: dict[str, Any]) -> RenderManifest | None:
    if not state.get("render_manifest"):
        return None
    try:
        return RenderManifest.model_validate(state["render_manifest"])
    except Exception:  # pragma: no cover - defensive
        return None


def route_after_narration(state: dict[str, Any]) -> str:
    """Enter the correct render stage without running a no-op format stage."""
    if failed(state):
        return "finalize_job"
    try:
        job_input = JobInput.model_validate(state["input"])
    except Exception:  # pragma: no cover - defensive
        return "render_long_form"
    if job_input.output_format == "shorts":
        return "render_shorts"
    return "render_long_form"


def route_after_long_form(state: dict[str, Any]) -> str:
    if failed(state):
        return "finalize_job"
    try:
        job_input = JobInput.model_validate(state["input"])
    except Exception:
        return "quality_check"
    repairs = list(state.get("repair_formats") or [])
    manifest = _render(state)
    if "shorts" in repairs:
        return "render_shorts"
    if not repairs and job_input.wants_shorts and not (manifest and manifest.shorts):
        return "render_shorts"
    return "quality_check"


def route_after_shorts(state: dict[str, Any]) -> str:
    return "finalize_job" if failed(state) else "quality_check"


def route_after_quality(state: dict[str, Any]) -> str:
    if failed(state):
        return "finalize_job"
    if not state.get("qa_results"):
        return "package_outputs"
    try:
        qa = QAResult.model_validate(state["qa_results"])
    except Exception:  # pragma: no cover - defensive
        return "package_outputs"
    if qa.passed or not qa.failed_formats:
        return "package_outputs"
    return "repair_or_retry"


def route_after_repair(state: dict[str, Any]) -> str:
    repairs = list(state.get("repair_formats") or [])
    if "long_form" in repairs:
        return "render_long_form"
    if "shorts" in repairs:
        return "render_shorts"
    return "package_outputs"
