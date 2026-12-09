"""LangGraph stage implementations.

Every node is a thin, observable wrapper around one specialised agent. Nodes
record stage timing, retries, and classified failures; routing decides whether
to continue, repair, or finalise. No node executes generated code.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.agents.asset_discovery import AssetDiscoveryAgent
from app.agents.base import BaseAgent
from app.agents.fact_checker import FactCheckerAgent
from app.agents.narration import NarrationAgent
from app.agents.packaging import PackagingAgent
from app.agents.quality_assurance import QualityAssuranceAgent
from app.agents.renderer import RendererAgent
from app.agents.research import ResearchAgent
from app.agents.script_writer import ScriptWriterAgent
from app.agents.storyboard import StoryboardAgent
from app.agents.visual_planner import VisualPlannerAgent
from app.config import Settings
from app.providers.assets.base import BaseAssetProvider
from app.providers.llm.base import BaseLLM
from app.providers.search.base import BaseSearchProvider
from app.providers.tts.base import BaseTTSProvider
from app.schemas import (
    ErrorRecord,
    ExecutionReport,
    JobInput,
    QAResult,
    RenderManifest,
    StageTiming,
)
from app.utils.files import atomic_write_json, ensure_dir, free_disk_mb, utc_now_iso
from app.utils.retry import (
    DiskSpaceError,
    PipelineCancelled,
    ValidationError,
    classify_exception,
)
from app.utils.timing import elapsed_seconds, iso_now

logger = logging.getLogger(__name__)

StageHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class PipelineNodes:
    """Owns providers/agents and exposes one coroutine per graph stage."""

    def __init__(
        self,
        *,
        settings: Settings,
        llm: BaseLLM,
        search: BaseSearchProvider,
        tts: BaseTTSProvider,
        assets: BaseAssetProvider,
    ) -> None:
        self.settings = settings
        self.research = ResearchAgent(settings, llm, search)
        self.fact_check = FactCheckerAgent(settings, llm)
        self.script = ScriptWriterAgent(settings, llm)
        self.storyboard = StoryboardAgent(settings, llm)
        self.visual_plan = VisualPlannerAgent(settings, llm)
        self.asset_discovery = AssetDiscoveryAgent(settings, llm, assets)
        self.narration = NarrationAgent(settings, llm, tts)
        self.renderer = RendererAgent(settings, llm)
        self.qa = QualityAssuranceAgent(settings, llm)
        self.packaging = PackagingAgent(settings, llm)
        self._agents: list[BaseAgent] = [
            self.research,
            self.fact_check,
            self.script,
            self.storyboard,
            self.visual_plan,
            self.asset_discovery,
            self.narration,
            self.renderer,
            self.qa,
            self.packaging,
        ]

    async def aclose(self) -> None:
        search = getattr(self.research, "search", None)
        if search is not None and hasattr(search, "close"):
            await search.close()
        provider = getattr(self.asset_discovery, "provider", None)
        if provider is not None and hasattr(provider, "close"):
            await provider.close()

    # ------------------------------------------------------------------
    # Lifecycle stages
    # ------------------------------------------------------------------
    async def initialize_job(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        workspace = Path(state["workspace_dir"])
        ensure_dir(workspace)
        atomic_write_json(workspace / "job_input.json", job_input.model_dump(mode="json"))
        free_mb = free_disk_mb(workspace)
        if free_mb < self.settings.min_free_disk_mb:
            raise DiskSpaceError(
                f"Only {free_mb} MB free; MIN_FREE_DISK_MB={self.settings.min_free_disk_mb}"
            )
        return {"status": "running"}

    async def validate_input(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not job_input.topic.strip():
            raise ValidationError("Topic is empty", stage="validate_input")
        if job_input.output_format in {"long_form", "both"} and job_input.duration_minutes < 2:
            raise ValidationError("Long-form output needs at least 2 minutes", stage="validate_input")
        return {
            "input": job_input.model_dump(mode="json"),
            "status": "running",
        }

    # ------------------------------------------------------------------
    # Production stages
    # ------------------------------------------------------------------
    async def research_stage(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.research.run(state)

    async def verify_facts(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.fact_check.run(state)

    async def write_script(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.script.run(state)

    async def create_storyboard(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.storyboard.run(state)

    async def plan_visuals(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.visual_plan.run(state)

    async def discover_assets(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.asset_discovery.run(state)

    async def generate_narration(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.narration.run(state)

    # ------------------------------------------------------------------
    # Rendering stages (format-isolated so one failure never destroys the other)
    # ------------------------------------------------------------------
    async def render_long_form(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not job_input.wants_long_form:
            return {}
        repairs = list(state.get("repair_formats") or [])
        try:
            partial = await self.renderer.run(state, formats={"long_form"})
        except Exception as exc:
            logger.exception("Long-form stage failed")
            partial = self._render_failure(state, "long_form", exc)
        partial["repair_formats"] = [item for item in repairs if item != "long_form"]
        return partial

    async def render_shorts(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not job_input.wants_shorts:
            return {}
        repairs = list(state.get("repair_formats") or [])
        try:
            partial = await self.renderer.run(state, formats={"shorts"})
        except Exception as exc:
            logger.exception("Shorts stage failed")
            partial = self._render_failure(state, "shorts", exc)
        partial["repair_formats"] = [item for item in repairs if item != "shorts"]
        return partial

    def _render_failure(self, state: dict[str, Any], fmt: str, exc: Exception) -> dict[str, Any]:
        category, retryable = classify_exception(exc)
        existing = (
            RenderManifest.model_validate(state["render_manifest"])
            if state.get("render_manifest")
            else RenderManifest(job_id=state["job_id"], quality_preset="standard", engine="programmatic")
        )
        failed = list(dict.fromkeys(existing.failed_formats + [fmt]))
        message = f"{fmt} rendering failed: {type(exc).__name__}: {exc}"
        return {
            "render_manifest": existing.model_copy(
                update={
                    "failed_formats": failed,
                    "warnings": list(dict.fromkeys(existing.warnings + [message])),
                }
            ).model_dump(mode="json"),
            "warnings": [message],
            "errors": [
                ErrorRecord(
                    stage="render",
                    category=category,
                    message=message[:500],
                    retryable=retryable,
                ).model_dump(mode="json")
            ],
        }

    # ------------------------------------------------------------------
    # Quality and repair
    # ------------------------------------------------------------------
    async def quality_check(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.qa.run(state)

    async def repair_or_retry(self, state: dict[str, Any]) -> dict[str, Any]:
        if not state.get("qa_results"):
            raise ValidationError("QA results are missing", stage="repair_or_retry")
        qa = QAResult.model_validate(state["qa_results"])
        repairs = [
            fmt
            for fmt in qa.failed_formats
            if fmt in {"long_form", "shorts"}
            and (
                (fmt == "long_form" and JobInput.model_validate(state["input"]).wants_long_form)
                or (fmt == "shorts" and JobInput.model_validate(state["input"]).wants_shorts)
            )
        ]
        counts = dict(state.get("retry_counts") or {})
        attempts = int(counts.get("quality_repair", 0))
        if not repairs or attempts >= self.settings.max_quality_repairs:
            if repairs:
                logger.warning(
                    "Repair budget exhausted (%s/%s); packaging best available outputs",
                    attempts,
                    self.settings.max_quality_repairs,
                )
            return {
                "repair_formats": [],
                "retry_counts": counts,
                "warnings": [
                    "Quality repair budget exhausted; packaging current outputs."
                ]
                if repairs
                else [],
            }
        counts["quality_repair"] = attempts + 1
        logger.info(
            "Repair attempt %s/%s for formats: %s",
            attempts + 1,
            self.settings.max_quality_repairs,
            ", ".join(repairs),
        )
        return {
            "repair_formats": repairs,
            "retry_counts": counts,
            "warnings": [
                f"Quality repair attempt {attempts + 1}: re-rendering "
                + ", ".join(repairs)
            ],
        }

    # ------------------------------------------------------------------
    # Packaging and finalisation
    # ------------------------------------------------------------------
    async def package_outputs(self, state: dict[str, Any]) -> dict[str, Any]:
        return await self.packaging.run(state)

    async def finalize_job(self, state: dict[str, Any]) -> dict[str, Any]:
        finished_at = utc_now_iso()
        duration = elapsed_seconds(state.get("started_at", finished_at))
        render = (
            RenderManifest.model_validate(state["render_manifest"])
            if state.get("render_manifest")
            else None
        )
        qa = QAResult.model_validate(state["qa_results"]) if state.get("qa_results") else None
        produced = bool(render and (render.long_form is not None or render.shorts))
        failed_stage = state.get("failed_stage")
        if failed_stage or not produced:
            status = "failed"
        elif qa is not None and not qa.passed:
            status = "partial"
        elif render and render.failed_formats:
            status = "partial"
        else:
            status = "completed"
        report = ExecutionReport(
            job_id=state["job_id"],
            status=status,
            input=state.get("input") or {},
            started_at=state.get("started_at") or finished_at,
            finished_at=finished_at,
            duration_seconds=duration,
            stages=[StageTiming.model_validate(item) for item in state.get("timings") or []]
            + [
                StageTiming(
                    stage="finalize_job",
                    status="success",
                    started_at=state.get("_stage_started_at") or finished_at,
                    finished_at=finished_at,
                    duration_seconds=elapsed_seconds(
                        state.get("_stage_started_at") or finished_at
                    ),
                )
            ],
            errors=[ErrorRecord.model_validate(item) for item in state.get("errors") or []],
            warnings=list(dict.fromkeys(state.get("warnings") or [])),
            usage=list(state.get("usage") or []),
            qa=qa.model_dump(mode="json") if qa else None,
            artifacts={
                "render_manifest": render.model_dump(mode="json") if render else None,
                "package": state.get("package"),
            },
            environment={
                "app_env": self.settings.app_env,
                "llm": self.settings.effective_llm_provider,
                "tts": self.settings.tts_provider,
                "search": self.settings.search_provider,
                "quality_preset": (state.get("input") or {}).get("quality_preset"),
            },
            limitations=self._limitations(state, render),
        )
        workspace = Path(state["workspace_dir"])
        atomic_write_json(workspace / "production" / "execution_report.json", report.model_dump(mode="json"))
        partial: dict[str, Any] = {
            "finished_at": finished_at,
            "status": status,
            "summary_path": str(Path(state["output_dir"]).parent / f"{state['job_id']}.zip"),
        }
        if produced:
            try:
                refreshed = self.packaging.finalize_package(
                    state, execution_report=report.model_dump(mode="json")
                )
                package = dict(state.get("package") or {})
                package.update(refreshed)
                package["status"] = status
                package["execution_report"] = report.model_dump(mode="json")
                partial["package"] = package
            except Exception as exc:
                logger.exception("Packaging finalisation failed")
                partial["warnings"] = [
                    f"Could not finalise the package archive: {type(exc).__name__}: {exc}"
                ]
                status = "partial" if produced else "failed"
                partial["status"] = status
                report = report.model_copy(update={"status": status})
                atomic_write_json(
                    workspace / "production" / "execution_report.json",
                    report.model_dump(mode="json"),
                )
        return partial

    def _limitations(self, state: dict[str, Any], render: RenderManifest | None) -> list[str]:
        limitations = [
            "Facts are source-checked where sources were available, but automated verification "
            "is not a substitute for editorial review.",
            "No automatic upload to YouTube is performed; publishing remains manual.",
        ]
        if self.settings.effective_llm_provider == "heuristic":
            limitations.append("Offline deterministic writer used; output is not production copy.")
        if self.settings.tts_provider == "mock":
            limitations.append("Narration is a synthetic test tone (TTS_PROVIDER=mock).")
        if render and render.failed_formats:
            limitations.append("Failed formats: " + ", ".join(render.failed_formats))
        if state.get("warnings"):
            limitations.append(
                f"{len(dict.fromkeys(state.get('warnings') or []))} warning(s) recorded; "
                "see execution_report.json."
            )
        return limitations

    # ------------------------------------------------------------------
    # Observable node wrapper
    # ------------------------------------------------------------------
    def stage(self, name: str, handler: StageHandler, *, fatal: bool = True) -> StageHandler:
        async def node(state: dict[str, Any]) -> dict[str, Any]:
            started_at = iso_now()
            start = time.perf_counter()
            retries = int((state.get("retry_counts") or {}).get(name, 0))
            attempts = 0
            last_error: Exception | None = None
            while attempts <= self.settings.max_retries:
                attempts += 1
                try:
                    logger.info("Stage %s starting (attempt %s)", name, attempts)
                    partial = await handler({**state, "_stage_started_at": started_at})
                    duration = round(time.perf_counter() - start, 3)
                    status = "success"
                    if partial.get("status") == "partial":
                        status = "degraded"
                    timings = [
                        StageTiming(
                            stage=name,
                            status=status,  # type: ignore[arg-type]
                            started_at=started_at,
                            finished_at=iso_now(),
                            duration_seconds=duration,
                            retry=attempts - 1,
                        ).model_dump(mode="json")
                    ]
                    merged_status = dict(state.get("stage_status") or {})
                    merged_status[name] = status
                    result = {
                        **partial,
                        "current_stage": name,
                        "stage_status": merged_status,
                        "timings": timings,
                    }
                    if retries:
                        counts = dict(state.get("retry_counts") or {})
                        counts[name] = retries
                        result["retry_counts"] = counts
                    return result
                except PipelineCancelled:
                    raise
                except Exception as exc:  # noqa: BLE001 - classified
                    last_error = exc
                    category, retryable = classify_exception(exc)
                    if retryable and attempts <= self.settings.max_retries:
                        delay = min(20.0, 1.5 * (2 ** (attempts - 1)))
                        delay += random.uniform(0, delay * 0.2)
                        logger.warning(
                            "Stage %s transient failure (%s); retrying in %.1fs: %s",
                            name,
                            category,
                            delay,
                            exc,
                        )
                        await asyncio.sleep(delay)
                        continue
                    logger.error("Stage %s failed (category=%s): %s", name, category, exc)
                    duration = round(time.perf_counter() - start, 3)
                    merged_status = dict(state.get("stage_status") or {})
                    merged_status[name] = "failed"
                    counts = dict(state.get("retry_counts") or {})
                    counts[name] = attempts - 1
                    error = ErrorRecord(
                        stage=name,
                        category=category,
                        message=f"{type(exc).__name__}: {exc}"[:800],
                        retryable=retryable,
                    )
                    result = {
                        "current_stage": name,
                        "stage_status": merged_status,
                        "timings": [
                            StageTiming(
                                stage=name,
                                status="failed",
                                started_at=started_at,
                                finished_at=iso_now(),
                                duration_seconds=duration,
                                retry=attempts - 1,
                                error_category=category,
                            ).model_dump(mode="json")
                        ],
                        "errors": [error.model_dump(mode="json")],
                        "retry_counts": counts,
                    }
                    if fatal:
                        result["failed_stage"] = name
                        result["failure"] = error.model_dump(mode="json")
                        result["status"] = "failed"
                    return result
            raise AssertionError(f"unreachable stage failure state for {name}: {last_error}")

        return node
