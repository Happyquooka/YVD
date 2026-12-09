"""Command-line entry point for the AI YouTube Studio pipeline.

Examples:
    python -m app.main --topic "How tides work" --duration 5 --format both
    python -m app.main --topic "Photosynthesis" --test-mode --format long_form
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

from app.config import ConfigError, Settings
from app.graph.checkpointing import thread_config
from app.graph.nodes import PipelineNodes
from app.graph.workflow import build_workflow
from app.logging_config import configure_logging
from app.providers.assets.factory import build_asset_provider
from app.providers.llm.factory import build_llm
from app.providers.search.factory import build_search_provider
from app.providers.tts.factory import build_tts_provider
from app.schemas import JobInput
from app.services.job_manager import JobManager
from app.state import new_state
from app.utils.retry import PipelineCancelled, StudioError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger(__name__)


def _resolve_paths(settings: Settings, root: Path) -> None:
    for name in (
        "output_dir",
        "workspace_dir",
        "theme_path",
        "rendering_presets_path",
        "prompts_dir",
    ):
        value = getattr(settings, name)
        path = Path(value)
        if not path.is_absolute():
            setattr(settings, name, root / path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-youtube-studio",
        description="Generate a researched, narrated video and dedicated Shorts.",
    )
    parser.add_argument("--topic", required=True, help="Video topic (3-200 characters)")
    parser.add_argument(
        "--duration",
        type=int,
        default=5,
        choices=[2, 3, 5, 8, 10, 12],
        help="Requested duration in minutes (default: 5)",
    )
    parser.add_argument(
        "--style",
        default="educational",
        choices=["educational", "documentary", "cinematic", "technical", "explainer"],
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        default="both",
        choices=["long_form", "shorts", "both"],
    )
    parser.add_argument("--language", default="en", help="BCP-47-ish language code, e.g. en")
    parser.add_argument("--voice", default="en-US-AriaNeural", help="Edge TTS voice id")
    parser.add_argument(
        "--quality", default="standard", choices=["draft", "standard", "ultra"]
    )
    parser.add_argument("--job-id", default=None)
    parser.add_argument("--notes", default="", help="Optional direction for the writer")
    parser.add_argument("--music", action="store_true", help="Mix configured background music")
    parser.add_argument(
        "--llm", default=None, choices=["auto", "openrouter", "groq", "heuristic"], help="Override LLM provider"
    )
    parser.add_argument(
        "--search", default=None, choices=["wikipedia", "tavily", "none"], help="Override search"
    )
    parser.add_argument("--tts", default=None, choices=["edge", "mock"], help="Override TTS")
    parser.add_argument(
        "--assets", dest="assets", action="store_true", default=None, help="Enable asset discovery"
    )
    parser.add_argument(
        "--no-assets", dest="assets", action="store_false", help="Disable asset discovery"
    )
    parser.add_argument(
        "--test-mode",
        action="store_true",
        help="Fast, low-resolution offline validation (mock TTS, no assets, no burned captions)",
    )
    parser.add_argument("--json", dest="json_output", action="store_true", help="Print JSON only")
    parser.add_argument("--log-level", default=None)
    return parser


def _settings_from_args(args: argparse.Namespace) -> Settings:
    settings = Settings()
    _resolve_paths(settings, PROJECT_ROOT)
    if args.llm:
        settings.llm_provider = args.llm
    if args.search:
        settings.search_provider = args.search
    if args.tts:
        settings.tts_provider = args.tts
    if args.assets is not None:
        settings.enable_assets = args.assets
    if args.log_level:
        settings.log_level = args.log_level.upper()
    if args.test_mode:
        settings.test_mode = True
        settings.render_width_override = 640
        settings.render_height_override = 360
        settings.shorts_width_override = 360
        settings.shorts_height_override = 640
        settings.fps_override = 12
        settings.burn_subtitles = False
        settings.max_quality_repairs = 0
        if not args.tts:
            settings.tts_provider = "mock"
        if args.assets is None:
            settings.enable_assets = False
        if not args.search:
            settings.search_provider = "none"
    return settings


async def run_pipeline(settings: Settings, job_input: JobInput, *, use_lock: bool = True) -> dict[str, Any]:
    settings.validate_runtime(require_media_tools=True)
    manager = JobManager(settings)
    job_id, workspace, output = manager.prepare(job_input.job_id, job_input.topic)
    job_input = job_input.model_copy(update={"job_id": job_id})
    state = new_state(
        job_id=job_id,
        job_input=job_input,
        settings=settings,
        output_dir=str(output),
        workspace_dir=str(workspace),
    )
    llm = build_llm(settings)
    search = build_search_provider(settings)
    tts = build_tts_provider(settings)
    assets = build_asset_provider(settings)
    nodes = PipelineNodes(settings=settings, llm=llm, search=search, tts=tts, assets=assets)
    graph = build_workflow(settings, nodes)
    lock = manager.lock(job_id) if use_lock else None
    locked = False
    try:
        if lock is not None:
            lock.__enter__()
            locked = True
        logger.info(
            "Starting job %s (llm=%s, tts=%s, search=%s, assets=%s)",
            job_id,
            settings.effective_llm_provider,
            settings.tts_provider,
            settings.search_provider,
            settings.enable_assets,
        )
        result = await graph.ainvoke(state, config=thread_config(job_id))
        return result
    except asyncio.CancelledError as exc:
        raise PipelineCancelled("Pipeline was cancelled", stage="run") from exc
    finally:
        if lock is not None and locked:
            lock.__exit__(None, None, None)
        await nodes.aclose()


def _print_result(result: dict[str, Any], *, json_only: bool) -> None:
    package = result.get("package") or {}
    status = result.get("status", "unknown")
    payload = {
        "job_id": result.get("job_id"),
        "status": status,
        "stage_status": result.get("stage_status"),
        "failed_stage": result.get("failed_stage"),
        "zip": package.get("zip_path"),
        "directory": package.get("directory"),
        "warnings": list(dict.fromkeys(result.get("warnings") or [])),
        "errors": result.get("errors") or [],
        "qa_passed": (result.get("qa_results") or {}).get("passed"),
    }
    if json_only:
        print(json.dumps(payload, indent=2, default=str))
        return
    print("")
    print("=" * 68)
    print(f"  Job:    {payload['job_id']}")
    print(f"  Status: {status.upper()}")
    print(f"  Output: {package.get('directory') or 'n/a'}")
    print(f"  ZIP:    {package.get('zip_path') or 'n/a'}")
    print(f"  QA:     {'passed' if payload['qa_passed'] else 'not passed / not run'}")
    if payload["failed_stage"]:
        print(f"  Failed stage: {payload['failed_stage']}")
    if payload["warnings"]:
        print("  Warnings:")
        for warning in payload["warnings"][:12]:
            print(f"    - {warning}")
    if payload["errors"]:
        print("  Errors:")
        for error in payload["errors"][:8]:
            print(f"    - [{error.get('stage')}] {error.get('message')}")
    print("=" * 68)


async def async_main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        settings = _settings_from_args(args)
    except Exception as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    try:
        job_input = JobInput(
            topic=args.topic,
            duration_minutes=args.duration,
            content_style=args.style,
            output_format=args.output_format,
            language=args.language,
            narration_voice=args.voice,
            quality_preset=args.quality,
            job_id=args.job_id,
            include_music=args.music,
            notes=args.notes,
        )
    except Exception as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 2
    try:
        result = await run_pipeline(settings, job_input)
    except (ConfigError, StudioError) as exc:
        logger.error("Pipeline could not start: %s", exc)
        print(f"Pipeline could not start: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        return 130
    _print_result(result, json_only=args.json_output)
    status = result.get("status")
    return 0 if status == "completed" else 2 if status == "partial" else 1


def main() -> None:
    raise SystemExit(asyncio.run(async_main()))


if __name__ == "__main__":
    main()
