"""Pydantic contracts for every agent and artifact.

LLM-facing models use ``extra="forbid"`` and are re-validated after parsing.
Internal artifacts are persisted as JSON and re-validated when loaded.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.utils.validation import sanitize_text, validate_http_url

# ---------------------------------------------------------------------------
# Enums / aliases
# ---------------------------------------------------------------------------
ContentStyle = Literal["educational", "documentary", "cinematic", "technical", "explainer"]
OutputFormat = Literal["long_form", "shorts", "both"]
QualityPreset = Literal["draft", "standard", "ultra"]
ClaimStatus = Literal["supported", "unsupported", "uncertain"]
VisualType = Literal["animation", "diagram", "chart", "illustration", "footage", "typography"]
RendererKind = Literal["programmatic", "manim"]
PrimitiveType = Literal[
    "title", "bullets", "stat", "equation", "bar_chart", "line_chart", "quote", "image", "text"
]
Motion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "static"]
Transition = Literal["fade", "cut", "slide_left", "slide_up", "wipe"]
ArtifactKind = Literal["long_form", "short"]
StageStatus = Literal["pending", "running", "success", "failed", "skipped", "degraded"]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TolerantModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Job input
# ---------------------------------------------------------------------------
class JobInput(StrictModel):
    topic: str = Field(min_length=3, max_length=200)
    duration_minutes: Literal[2, 3, 5, 8, 10, 12] = 5
    content_style: ContentStyle = "educational"
    output_format: OutputFormat = "both"
    language: str = Field(default="en", pattern=r"^[a-z]{2}(-[A-Za-z]{2,4})?$")
    narration_voice: str = Field(default="en-US-AriaNeural", min_length=3, max_length=80)
    quality_preset: QualityPreset = "standard"
    job_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
    fact_check_strict: bool = True
    include_music: bool = False
    notes: str = Field(default="", max_length=1000)

    @field_validator("topic")
    @classmethod
    def _clean_topic(cls, value: str) -> str:
        cleaned = sanitize_text(value, max_length=200)
        if len(cleaned) < 3:
            raise ValueError("topic is too short after sanitization")
        return cleaned

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str) -> str:
        return sanitize_text(value, max_length=1000)

    @property
    def wants_long_form(self) -> bool:
        return self.output_format in {"long_form", "both"}

    @property
    def wants_shorts(self) -> bool:
        return self.output_format in {"shorts", "both"}

    @property
    def target_seconds(self) -> int:
        """Approximate spoken-content budget; Shorts-only jobs stay compact."""
        if self.output_format == "shorts":
            return min(self.duration_minutes * 60, 170)
        return self.duration_minutes * 60


# ---------------------------------------------------------------------------
# Research and fact checking
# ---------------------------------------------------------------------------
class Source(StrictModel):
    id: str
    title: str
    url: str
    snippet: str = ""
    provider: str
    retrieved_at: str = Field(default_factory=_now)
    author: str = ""
    license: str = ""
    license_url: str = ""

    @field_validator("url")
    @classmethod
    def _url_ok(cls, value: str) -> str:
        return validate_http_url(value)

    @field_validator("snippet")
    @classmethod
    def _snippet(cls, value: str) -> str:
        return sanitize_text(value, max_length=800)


class Finding(StrictModel):
    id: str
    statement: str = Field(min_length=8, max_length=400)
    details: str = Field(default="", max_length=1200)
    source_ids: list[str] = Field(default_factory=list, max_length=6)
    importance: Literal["high", "medium", "low"] = "medium"
    numeric: bool = False


class ResearchOutput(StrictModel):
    job_id: str
    topic: str
    summary: str
    findings: list[Finding]
    sources: list[Source]
    uncertainties: list[str] = Field(default_factory=list)
    search_available: bool = True
    provider: str = "unknown"
    warnings: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


class Claim(StrictModel):
    id: str
    statement: str
    finding_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    numeric: bool = False
    status: ClaimStatus
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    rationale: str = ""


class FactCheckOutput(StrictModel):
    job_id: str
    claims: list[Claim]
    supported_count: int = 0
    unsupported_count: int = 0
    unverified_count: int = 0
    notes: list[str] = Field(default_factory=list)
    strict: bool = True
    disclaimer: str = (
        "Confidence values are model-generated prioritisation signals, not proof. "
        "Only claims linked to retrieved sources are treated as supported."
    )
    created_at: str = Field(default_factory=_now)


# ---------------------------------------------------------------------------
# Script and storyboard
# ---------------------------------------------------------------------------
class ScriptSection(StrictModel):
    id: str
    heading: str = Field(min_length=2, max_length=120)
    narration: str = Field(min_length=40, max_length=4000)
    key_points: list[str] = Field(default_factory=list, max_length=6)
    source_ids: list[str] = Field(default_factory=list, max_length=8)
    visual_hint: str = Field(default="", max_length=300)


class ScriptOutput(StrictModel):
    job_id: str
    title: str = Field(min_length=3, max_length=150)
    hook: str = Field(min_length=20, max_length=800)
    sections: list[ScriptSection] = Field(min_length=1, max_length=20)
    conclusion: str = Field(min_length=20, max_length=1200)
    cta: str = Field(default="", max_length=400)
    target_duration_seconds: int
    word_count: int = 0
    verified_claim_ids: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


class StoryboardScene(StrictModel):
    scene_id: str
    section_id: str
    narration: str = Field(min_length=10, max_length=4000)
    duration_seconds: float = Field(ge=4.0, le=60.0)
    visual_description: str = Field(min_length=5, max_length=600)
    animation_notes: str = Field(default="", max_length=400)
    on_screen_text: list[str] = Field(default_factory=list, max_length=6)
    background: str = Field(default="theme", max_length=120)
    asset_queries: list[str] = Field(default_factory=list, max_length=3)
    transition: Transition = "fade"
    source_ids: list[str] = Field(default_factory=list, max_length=8)
    visual_type_hint: VisualType = "typography"

    @field_validator("on_screen_text")
    @classmethod
    def _clean_text(cls, values: list[str]) -> list[str]:
        cleaned = [sanitize_text(v, max_length=90) for v in values]
        return [v for v in cleaned if v][:6]


class Storyboard(StrictModel):
    job_id: str
    title: str
    scenes: list[StoryboardScene] = Field(min_length=1, max_length=80)
    total_duration_seconds: float
    created_at: str = Field(default_factory=_now)


# ---------------------------------------------------------------------------
# Visual plan (allowlisted primitives only)
# ---------------------------------------------------------------------------
class Primitive(StrictModel):
    """A trusted rendering primitive. No executable code is accepted."""

    type: PrimitiveType
    text: str | None = Field(default=None, max_length=300)
    items: list[str] = Field(default_factory=list, max_length=6)
    labels: list[str] = Field(default_factory=list, max_length=8)
    values: list[float] = Field(default_factory=list, max_length=12)
    equation: str | None = Field(default=None, max_length=200)
    image_path: str | None = Field(default=None, max_length=500)
    emphasis: str | None = Field(default=None, max_length=40)

    @field_validator("items")
    @classmethod
    def _items(cls, values: list[str]) -> list[str]:
        return [sanitize_text(v, max_length=110) for v in values if v][:6]

    @field_validator("labels")
    @classmethod
    def _labels(cls, values: list[str]) -> list[str]:
        return [sanitize_text(v, max_length=40) for v in values if v][:8]

    @field_validator("values")
    @classmethod
    def _values(cls, values: list[float]) -> list[float]:
        for value in values:
            if not math.isfinite(float(value)):
                raise ValueError("chart values must be finite numbers")
        return values

    @field_validator("equation")
    @classmethod
    def _equation(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = sanitize_text(value, max_length=200)
        if re.search(r"[;{}]|__|\bimport\b|\bexec\b|\beval\b", value):
            raise ValueError("equation contains forbidden characters")
        return value

    @field_validator("image_path")
    @classmethod
    def _image_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value.startswith("/") or ".." in value or "\\" in value:
            raise ValueError("image_path must be a relative, traversal-free path")
        return value

    @model_validator(mode="after")
    def _shape(self) -> "Primitive":
        if self.type in {"title", "text", "quote", "stat"} and not (self.text or self.equation):
            raise ValueError(f"primitive '{self.type}' requires text")
        if self.type == "bullets" and not self.items:
            raise ValueError("bullets primitive requires items")
        if self.type in {"bar_chart", "line_chart"}:
            if not self.values or len(self.labels) not in {0, len(self.values)}:
                raise ValueError("chart requires values and optional matching labels")
            if len(self.values) > 12:
                raise ValueError("chart supports at most 12 values")
        if self.type == "equation" and not self.equation:
            raise ValueError("equation primitive requires equation text")
        if self.type == "image" and not self.image_path:
            raise ValueError("image primitive requires image_path")
        return self


class VisualScenePlan(StrictModel):
    scene_id: str
    visual_type: VisualType
    renderer: RendererKind = "programmatic"
    primitives: list[Primitive] = Field(min_length=1, max_length=5)
    motion: Motion = "zoom_in"
    asset_query: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=300)


class VisualPlan(StrictModel):
    job_id: str
    theme_name: str = "default"
    scenes: list[VisualScenePlan]
    consistency_notes: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
class AssetRecord(StrictModel):
    id: str
    scene_id: str
    query: str
    source_url: str = ""
    download_url: str = ""
    local_path: str = ""
    mime_type: str = ""
    license: str = "unknown"
    license_url: str = ""
    author: str = ""
    attribution: str = ""
    width: int = 0
    height: int = 0
    bytes: int = 0
    retrieved_at: str = Field(default_factory=_now)
    ok: bool = False
    error: str = ""


class AssetManifest(StrictModel):
    job_id: str
    provider: str
    assets: list[AssetRecord] = Field(default_factory=list)
    missing_queries: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


# ---------------------------------------------------------------------------
# Narration
# ---------------------------------------------------------------------------
class SceneAudio(StrictModel):
    scene_id: str
    path: str
    duration_seconds: float = Field(gt=0)
    text_hash: str
    text: str
    voice: str


class NarrationManifest(StrictModel):
    job_id: str
    scenes: list[SceneAudio]
    total_duration_seconds: float
    combined_path: str = ""
    provider: str
    voice: str
    rate: str = "+0%"
    pitch: str = "+0Hz"
    normalized: bool = False
    created_at: str = Field(default_factory=_now)


# ---------------------------------------------------------------------------
# Rendering and QA
# ---------------------------------------------------------------------------
class VideoMetadata(StrictModel):
    job_id: str
    kind: ArtifactKind
    title: str
    description: str
    tags: list[str] = Field(default_factory=list)
    language: str = "en"
    chapters: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[dict[str, str]] = Field(default_factory=list)
    license_notes: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


class VideoArtifact(StrictModel):
    kind: ArtifactKind
    index: int = 0
    path: str
    width: int
    height: int
    fps: float
    duration_seconds: float
    size_bytes: int
    video_codec: str = ""
    audio_codec: str = ""
    subtitles_path: str = ""
    thumbnail_path: str = ""
    metadata_path: str = ""


class RenderManifest(StrictModel):
    job_id: str
    quality_preset: str
    engine: str
    long_form: VideoArtifact | None = None
    shorts: list[VideoArtifact] = Field(default_factory=list)
    title_clip: str = ""
    outro_clip: str = ""
    scene_clips: list[str] = Field(default_factory=list)
    music_used: bool = False
    warnings: list[str] = Field(default_factory=list)
    failed_formats: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


class QAIssue(StrictModel):
    check: str
    severity: Literal["error", "warning"]
    message: str
    artifact: str = ""
    context: dict[str, Any] = Field(default_factory=dict)


class QACheck(StrictModel):
    name: str
    passed: bool
    detail: str = ""
    artifact: str = ""


class QAResult(StrictModel):
    job_id: str
    passed: bool
    attempts: int = 1
    artifacts: list[str] = Field(default_factory=list)
    issues: list[QAIssue] = Field(default_factory=list)
    checks: list[QACheck] = Field(default_factory=list)
    failed_formats: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


# ---------------------------------------------------------------------------
# Execution reporting
# ---------------------------------------------------------------------------
class UsageEvent(StrictModel):
    stage: str
    provider: str
    model: str = ""
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    note: str = ""


class StageTiming(StrictModel):
    stage: str
    status: StageStatus
    started_at: str
    finished_at: str
    duration_seconds: float
    retry: int = 0
    error_category: str = ""


class ErrorRecord(StrictModel):
    stage: str
    category: str
    message: str
    retryable: bool = False
    occurred_at: str = Field(default_factory=_now)
    context: dict[str, Any] = Field(default_factory=dict)


class ExecutionReport(StrictModel):
    job_id: str
    status: Literal["completed", "partial", "failed", "cancelled"]
    input: dict[str, Any]
    started_at: str
    finished_at: str = ""
    duration_seconds: float = 0.0
    stages: list[StageTiming] = Field(default_factory=list)
    errors: list[ErrorRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    usage: list[UsageEvent] = Field(default_factory=list)
    qa: dict[str, Any] | None = None
    artifacts: dict[str, Any] = Field(default_factory=dict)
    environment: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# LLM-only draft schemas
# ---------------------------------------------------------------------------
class FindingDraft(StrictModel):
    statement: str = Field(min_length=8, max_length=400)
    details: str = Field(default="", max_length=1200)
    source_ids: list[str] = Field(default_factory=list, max_length=6)
    importance: Literal["high", "medium", "low"] = "medium"
    numeric: bool = False


class ResearchSynthesis(StrictModel):
    summary: str = Field(min_length=20, max_length=1500)
    findings: list[FindingDraft] = Field(min_length=1, max_length=12)
    uncertainties: list[str] = Field(default_factory=list, max_length=8)


class ClaimReview(StrictModel):
    claim_id: str
    status: ClaimStatus
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = Field(default="", max_length=500)
    source_ids: list[str] = Field(default_factory=list, max_length=6)


class FactCheckReview(StrictModel):
    claims: list[ClaimReview] = Field(min_length=1, max_length=20)
    notes: list[str] = Field(default_factory=list, max_length=10)


class SectionDraft(StrictModel):
    heading: str = Field(min_length=2, max_length=120)
    narration: str = Field(min_length=40, max_length=4000)
    key_points: list[str] = Field(default_factory=list, max_length=6)
    source_ids: list[str] = Field(default_factory=list, max_length=8)
    visual_hint: str = Field(default="", max_length=300)


class ScriptDraft(StrictModel):
    title: str = Field(min_length=3, max_length=150)
    hook: str = Field(min_length=20, max_length=800)
    sections: list[SectionDraft] = Field(min_length=2, max_length=20)
    conclusion: str = Field(min_length=20, max_length=1200)
    cta: str = Field(default="", max_length=400)


class SceneDraft(TolerantModel):
    section_id: str = ""
    narration: str = Field(min_length=10, max_length=4000)
    duration_seconds: float = Field(default=12.0, ge=3.0, le=60.0)
    visual_description: str = Field(default="", max_length=600)
    animation_notes: str = Field(default="", max_length=400)
    on_screen_text: list[str] = Field(default_factory=list, max_length=8)
    background: str = Field(default="theme", max_length=120)
    asset_queries: list[str] = Field(default_factory=list, max_length=3)
    transition: Transition = "fade"
    source_ids: list[str] = Field(default_factory=list, max_length=8)
    visual_type_hint: VisualType = "typography"


class StoryboardDraft(TolerantModel):
    scenes: list[SceneDraft] = Field(min_length=1, max_length=80)


class VisualPlanItem(StrictModel):
    scene_id: str
    visual_type: VisualType
    renderer: RendererKind = "programmatic"
    primitives: list[Primitive] = Field(min_length=1, max_length=5)
    motion: Motion = "zoom_in"
    asset_query: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=300)


class VisualPlanDraft(StrictModel):
    scenes: list[VisualPlanItem] = Field(min_length=1, max_length=80)
    consistency_notes: list[str] = Field(default_factory=list, max_length=10)


class ShortPlan(StrictModel):
    """Grouping of storyboard scenes into a portrait Short."""

    index: int
    scene_ids: list[str]
    title: str
    hook_text: str = ""
