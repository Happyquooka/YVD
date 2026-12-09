"""Centralised, checkpoint-safe LangGraph workflow state.

Models are stored as JSON-compatible dictionaries so that the state can be
serialised by any LangGraph checkpointer (memory, SQLite, or a future backend).
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from app.config import Settings
from app.schemas import JobInput
from app.utils.timing import iso_now

ListAdd = Annotated[list, operator.add]


class StudioState(TypedDict, total=False):
    # identity / lifecycle
    job_id: str
    input: dict[str, Any]
    status: str
    current_stage: str
    stage_status: dict[str, str]
    started_at: str
    finished_at: str
    failed_stage: str | None
    failure: dict[str, Any] | None

    # paths
    output_dir: str
    workspace_dir: str
    summary_path: str

    # pipeline artifacts (validated Pydantic dumps)
    research: dict[str, Any] | None
    fact_check: dict[str, Any] | None
    script: dict[str, Any] | None
    storyboard: dict[str, Any] | None
    visual_plan: dict[str, Any] | None
    asset_manifest: dict[str, Any] | None
    narration: dict[str, Any] | None
    render_manifest: dict[str, Any] | None
    qa_results: dict[str, Any] | None
    package: dict[str, Any] | None
    artifacts: dict[str, Any]

    # observability (reducers append)
    errors: ListAdd
    warnings: ListAdd
    usage: ListAdd
    timings: ListAdd

    # retries / repair
    retry_counts: dict[str, int]
    repair_formats: list[str]

    # settings snapshot (redacted, safe to persist)
    settings_snapshot: dict[str, Any]


def new_state(
    *,
    job_id: str,
    job_input: JobInput,
    settings: Settings,
    output_dir: str,
    workspace_dir: str,
) -> StudioState:
    return StudioState(
        job_id=job_id,
        input=job_input.model_dump(mode="json"),
        status="initialized",
        current_stage="initialize_job",
        stage_status={},
        started_at=iso_now(),
        finished_at="",
        failed_stage=None,
        failure=None,
        output_dir=output_dir,
        workspace_dir=workspace_dir,
        summary_path="",
        research=None,
        fact_check=None,
        script=None,
        storyboard=None,
        visual_plan=None,
        asset_manifest=None,
        narration=None,
        render_manifest=None,
        qa_results=None,
        package=None,
        artifacts={},
        errors=[],
        warnings=[],
        usage=[],
        timings=[],
        retry_counts={},
        repair_formats=[],
        settings_snapshot=settings.redacted(),
    )


def merge_stage_status(state: StudioState, stage: str, status: str) -> dict[str, str]:
    merged = dict(state.get("stage_status") or {})
    merged[stage] = status
    return merged
