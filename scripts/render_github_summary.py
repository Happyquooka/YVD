#!/usr/bin/env python3
"""Render a GitHub Actions job summary from the pipeline's JSON output.

Reads the first available result file and writes Markdown to
``$GITHUB_STEP_SUMMARY``. It is safe to run when no result exists; it then
produces a minimal failure summary instead of crashing.
"""

from __future__ import annotations

import glob
import json
import os
from pathlib import Path
from typing import Any


def _load_result() -> dict[str, Any] | None:
    for pattern in ("artifacts/result-*.json", "result-*.json"):
        for name in sorted(glob.glob(pattern)):
            try:
                data = json.loads(Path(name).read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, json.JSONDecodeError):
                continue
    return None


def _escape(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def build_summary(result: dict[str, Any] | None) -> str:
    topic = os.getenv("INPUT_TOPIC", "(unknown topic)")
    duration = os.getenv("INPUT_DURATION", "?")
    output_format = os.getenv("INPUT_FORMAT", "?")
    quality = os.getenv("INPUT_QUALITY", "?")
    exit_code = os.getenv("PIPELINE_EXIT", "")
    job_id = os.getenv("JOB_ID", "(unknown)")

    lines = [
        "## AI YouTube Studio run",
        "",
        f"**Topic:** {topic}  ",
        f"**Job:** `{job_id}`  ",
        f"**Format:** {output_format} · **Duration:** {duration} min · **Quality:** {quality}",
        "",
    ]
    if result is None:
        lines += [
            "> No machine-readable result was produced. The pipeline likely failed "
            "before the first stage completed.",
            "",
            f"Pipeline exit code: `{exit_code or 'unknown'}`",
        ]
        return "\n".join(lines) + "\n"

    status = result.get("status", "unknown")
    qa = result.get("qa_passed")
    lines += [
        "| Field | Value |",
        "| --- | --- |",
        f"| Status | `{_escape(status)}` |",
        f"| QA passed | `{qa}` |",
        f"| Failed stage | `{_escape(result.get('failed_stage') or 'none')}` |",
        f"| Package | `{_escape(result.get('directory') or 'n/a')}` |",
        f"| ZIP | `{_escape(result.get('zip') or 'n/a')}` |",
        "",
    ]
    stage_status = result.get("stage_status") or {}
    if stage_status:
        lines += ["### Stages", "", "| Stage | Status |", "| --- | --- |"]
        for stage, value in stage_status.items():
            lines.append(f"| {_escape(stage)} | `{_escape(value)}` |")
        lines.append("")
    warnings = list(dict.fromkeys(result.get("warnings") or []))
    if warnings:
        lines += ["### Warnings", ""]
        lines += [f"- {_escape(item)}" for item in warnings[:25]]
        if len(warnings) > 25:
            lines.append(f"- …and {len(warnings) - 25} more (see execution_report.json)")
        lines.append("")
    errors = result.get("errors") or []
    if errors:
        lines += ["### Errors", ""]
        for error in errors[:15]:
            lines.append(
                f"- **{_escape(error.get('stage'))}** "
                f"({_escape(error.get('category'))}): {_escape(error.get('message'))}"
            )
        lines.append("")
    lines.append(
        "Download the `video-*` artifact from this run for the MP4(s), subtitles, "
        "thumbnails, metadata, sources, and execution report."
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    summary = build_summary(_load_result())
    destination = os.getenv("GITHUB_STEP_SUMMARY")
    if destination:
        with open(destination, "a", encoding="utf-8") as handle:
            handle.write(summary)
        print("Wrote job summary.")
    else:
        print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
