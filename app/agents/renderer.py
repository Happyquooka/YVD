"""Animation and Rendering Agent.

Orchestrates trusted scene renderers (Manim + programmatic), audio muxing,
subtitles, music, thumbnails, and metadata for long-form and Shorts outputs.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import Any

from app.agents.base import BaseAgent
from app.config import Settings
from app.providers.llm.base import BaseLLM
from app.render.ffmpeg.composer import (
    concat_clips,
    finalize_video,
    mux_bookend,
    mux_scene,
)
from app.render.ffmpeg.probe import extract_frame, probe_video
from app.render.frames import render_scene
from app.render.manim.renderer import ManimRenderer, manim_available
from app.render.subtitles.generator import (
    SceneTiming,
    captions_for_timeline,
    validate_srt,
    write_srt,
)
from app.render.templates.spec import (
    SceneRenderRequest,
    build_bookend_request,
    build_scene_requests,
)
from app.render.templates.theme import Theme
from app.render.thumbnails.generator import generate_thumbnail
from app.schemas import (
    AssetManifest,
    JobInput,
    NarrationManifest,
    RenderManifest,
    ResearchOutput,
    ScriptOutput,
    Storyboard,
    VideoArtifact,
    VideoMetadata,
    VisualPlan,
)
from app.utils.files import ensure_dir, safe_rmtree, utc_now_iso
from app.utils.retry import RenderError, ValidationError

logger = logging.getLogger(__name__)


def _format_timecode(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _tags(*parts: str) -> list[str]:
    seen: list[str] = []
    for part in parts:
        for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.-]{1,30}", part):
            lowered = word.lower()
            if lowered not in seen:
                seen.append(lowered)
    return seen[:15]


class RendererAgent(BaseAgent):
    name = "renderer"

    def __init__(self, settings: Settings, llm: BaseLLM) -> None:
        super().__init__(settings, llm)

    async def run(
        self, state: dict[str, Any], formats: set[str] | None = None
    ) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        requested = formats if formats is not None else {
            name
            for name, wanted in (
                ("long_form", job_input.wants_long_form),
                ("shorts", job_input.wants_shorts),
            )
            if wanted
        }
        for key in ("storyboard", "visual_plan", "narration", "script"):
            if not state.get(key):
                raise ValidationError(f"Missing {key} artifact for rendering", stage="render")
        storyboard = Storyboard.model_validate(state["storyboard"])
        visual_plan = VisualPlan.model_validate(state["visual_plan"])
        narration = NarrationManifest.model_validate(state["narration"])
        script = ScriptOutput.model_validate(state["script"])
        assets = (
            AssetManifest.model_validate(state["asset_manifest"])
            if state.get("asset_manifest")
            else None
        )
        research = (
            ResearchOutput.model_validate(state["research"]) if state.get("research") else None
        )
        preset = self.settings.render_preset(job_input.quality_preset)
        theme = Theme.load(self.settings.theme_path)
        existing = (
            RenderManifest.model_validate(state["render_manifest"])
            if state.get("render_manifest")
            else None
        )
        manifest = existing or RenderManifest(
            job_id=state["job_id"],
            quality_preset=job_input.quality_preset,
            engine="manim+programmatic" if manim_available() else "programmatic",
        )
        manifest.quality_preset = job_input.quality_preset
        warnings: list[str] = []
        failed: list[str] = []
        workspace = self._workspace(state)

        if "long_form" in requested:
            try:
                artifact = await asyncio.to_thread(
                    self._render_long_form,
                    state=state,
                    job_input=job_input,
                    storyboard=storyboard,
                    visual_plan=visual_plan,
                    narration=narration,
                    script=script,
                    assets=assets,
                    research=research,
                    theme=theme,
                    preset=preset,
                    warnings=warnings,
                )
                manifest.long_form = artifact
                logger.info("Long-form render complete: %s", artifact.path)
            except Exception as exc:
                logger.exception("Long-form rendering failed")
                if manifest.long_form and Path(manifest.long_form.path).exists():
                    warnings.append(
                        f"Long-form re-render failed ({type(exc).__name__}); preserving the "
                        "previous successful artifact."
                    )
                else:
                    failed.append("long_form")
                    warnings.append(f"Long-form rendering failed: {type(exc).__name__}: {exc}")
        elif "long_form" in requested and manifest.long_form is None:
            failed.append("long_form")

        if "shorts" in requested:
            try:
                shorts, short_errors = await asyncio.to_thread(
                    self._render_shorts,
                    state=state,
                    job_input=job_input,
                    storyboard=storyboard,
                    visual_plan=visual_plan,
                    narration=narration,
                    script=script,
                    assets=assets,
                    research=research,
                    theme=theme,
                    preset=preset,
                    warnings=warnings,
                )
                manifest.shorts = shorts
                if short_errors:
                    failed.append("shorts")
                    warnings.extend(short_errors)
                logger.info("Shorts render complete: %s clip(s)", len(shorts))
            except Exception as exc:
                logger.exception("Shorts rendering failed")
                if manifest.shorts:
                    warnings.append(
                        f"Shorts re-render failed ({type(exc).__name__}); preserving previous "
                        "successful Shorts."
                    )
                else:
                    failed.append("shorts")
                    warnings.append(f"Shorts rendering failed: {type(exc).__name__}: {exc}")
        elif "shorts" in requested and not manifest.shorts:
            failed.append("shorts")

        manifest.failed_formats = failed
        manifest.music_used = bool(
            job_input.include_music
            and self.settings.background_music_path
            and Path(self.settings.background_music_path).exists()
            and (manifest.long_form is not None or manifest.shorts)
        )
        manifest.warnings = list(dict.fromkeys(manifest.warnings + warnings))
        self.save_artifact(state, "production", "render_manifest.json", manifest.model_dump(mode="json"))
        # Remove orphaned render dirs is intentionally avoided: partial outputs
        # are preserved for diagnostics and packaging.
        _ = workspace
        return {
            "render_manifest": manifest.model_dump(mode="json"),
            "warnings": warnings,
        }

    # ------------------------------------------------------------------
    def _dimensions(self, job_input: JobInput, preset: dict, *, shorts: bool) -> tuple[int, int, int]:
        if shorts:
            width = self.settings.shorts_width_override or int(preset["shorts_width"])
            height = self.settings.shorts_height_override or int(preset["shorts_height"])
        else:
            width = self.settings.render_width_override or int(preset["long_width"])
            height = self.settings.render_height_override or int(preset["long_height"])
        fps = self.settings.fps_override or int(preset["fps"])
        return width, height, fps

    def _render_long_form(
        self,
        *,
        state: dict[str, Any],
        job_input: JobInput,
        storyboard: Storyboard,
        visual_plan: VisualPlan,
        narration: NarrationManifest,
        script: ScriptOutput,
        assets: AssetManifest | None,
        research: ResearchOutput | None,
        theme: Theme,
        preset: dict,
        warnings: list[str],
    ) -> VideoArtifact:
        width, height, fps = self._dimensions(job_input, preset, shorts=False)
        workspace = self._workspace(state)
        base = workspace / "render" / "long_form"
        ensure_dir(base)
        ensure_dir(base / "scenes")
        clips_dir = workspace / "clips" / "long_form"
        if clips_dir.exists():
            safe_rmtree(clips_dir, workspace)
        ensure_dir(clips_dir)
        audio_by_scene = {audio.scene_id: Path(audio.path) for audio in narration.scenes}
        requests = build_scene_requests(
            storyboard=storyboard,
            visual_plan=visual_plan,
            narration=narration,
            assets=assets,
            theme=theme,
            output_dir=base / "scenes",
            workspace=workspace,
            aspect="landscape",
            width=width,
            height=height,
            fps=fps,
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
        )
        title_duration = 0.9 if self.settings.test_mode else 3.2
        outro_duration = 0.7 if self.settings.test_mode else 2.8
        title_request = build_bookend_request(
            title=script.title,
            subtitle=f"{job_input.content_style.title()}  \u00b7  {job_input.duration_minutes} min  \u00b7  {job_input.language.upper()}",
            duration=title_duration,
            aspect="landscape",
            width=width,
            height=height,
            fps=fps,
            output_path=clips_dir / "_title_raw.mp4",
            theme=theme,
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
        )
        title_clip = self._render_bookend(title_request, clips_dir / "title.mp4", warnings, preset)
        outro_request = build_bookend_request(
            title="Thanks for watching",
            subtitle="Sources, licences, and production metadata are included in the package.",
            duration=outro_duration,
            aspect="landscape",
            width=width,
            height=height,
            fps=fps,
            output_path=clips_dir / "_outro_raw.mp4",
            theme=theme,
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
            is_outro=True,
        )
        outro_clip = self._render_bookend(outro_request, clips_dir / "outro.mp4", warnings, preset)

        clips: list[Path] = [title_clip]
        scene_clip_paths: list[Path] = []
        for request in requests:
            audio_path = audio_by_scene.get(request.scene_id)
            if audio_path is None:
                raise RenderError(f"Missing audio for {request.scene_id}", stage="render")
            clip = self._render_scene_clip(request, audio_path, clips_dir, warnings, preset)
            clips.append(clip)
            scene_clip_paths.append(clip)
        clips.append(outro_clip)
        timeline = concat_clips(
            clips,
            base / "timeline.mp4",
            width=width,
            height=height,
            fps=fps,
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
            audio_bitrate=str(preset["audio_bitrate"]),
        )
        scene_timings: list[SceneTiming] = []
        cursor = probe_video(title_clip).duration_seconds
        for request, clip in zip(requests, scene_clip_paths, strict=True):
            duration = probe_video(clip).duration_seconds
            scene_timings.append(
                SceneTiming(
                    scene_id=request.scene_id,
                    text=request.narration,
                    start=cursor,
                    duration=duration,
                )
            )
            cursor += duration
        subtitles = base / "subtitles.srt"
        captions = captions_for_timeline(scene_timings, max_chars=46, max_words=13)
        if not captions:
            raise RenderError("No subtitle cues were generated", stage="render")
        write_srt(captions, subtitles)
        ok, detail = validate_srt(subtitles)
        if not ok:
            raise RenderError(f"Generated subtitles are invalid: {detail}", stage="render")

        music = self._music_path(job_input, warnings)
        final_path = base / "final_video.mp4"
        burn = bool(self.settings.burn_subtitles and preset.get("burn_subtitles", True))
        finalize_video(
            timeline,
            final_path,
            subtitles=subtitles,
            burn_subtitles=burn,
            music=music,
            music_volume=self.settings.music_volume,
            normalize_audio=bool(preset.get("normalize_audio", True)),
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
            audio_bitrate=str(preset["audio_bitrate"]),
            fps=fps,
            width=width,
            height=height,
            subtitle_font_size=20,
        )
        info = probe_video(final_path)
        if not info.has_video or not info.has_audio:
            raise RenderError("Long-form final file is missing video or audio streams", stage="render")
        thumbnail = self._make_thumbnail(
            final_path,
            base / "thumbnail.jpg",
            script.title,
            f"{job_input.duration_minutes} minute {job_input.content_style} explainer",
            theme,
            width=1280,
            height=720,
        )
        chapters = self._chapters(
            script,
            storyboard,
            scene_timings,
            probe_video(title_clip).duration_seconds,
            info.duration_seconds,
        )
        metadata = VideoMetadata(
            job_id=state["job_id"],
            kind="long_form",
            title=script.title,
            description=self._description(script, research, chapters),
            tags=_tags(
                job_input.topic,
                script.title,
                job_input.content_style,
                "explainer",
                "education",
                job_input.language,
            ),
            language=job_input.language,
            chapters=chapters,
            sources=[
                {"title": source.title, "url": source.url, "license": source.license}
                for source in (research.sources if research else [])
            ],
            license_notes=self._license_notes(assets, music is not None),
        )
        metadata_path = base / "metadata.json"
        metadata_path.write_text(
            json.dumps(metadata.model_dump(mode="json"), indent=2), encoding="utf-8"
        )
        return VideoArtifact(
            kind="long_form",
            index=0,
            path=str(final_path),
            width=info.width,
            height=info.height,
            fps=round(info.fps, 2),
            duration_seconds=round(info.duration_seconds, 2),
            size_bytes=final_path.stat().st_size,
            video_codec=info.video_codec,
            audio_codec=info.audio_codec,
            subtitles_path=str(subtitles),
            thumbnail_path=str(thumbnail),
            metadata_path=str(metadata_path),
        )

    # ------------------------------------------------------------------
    def _render_shorts(
        self,
        *,
        state: dict[str, Any],
        job_input: JobInput,
        storyboard: Storyboard,
        visual_plan: VisualPlan,
        narration: NarrationManifest,
        script: ScriptOutput,
        assets: AssetManifest | None,
        research: ResearchOutput | None,
        theme: Theme,
        preset: dict,
        warnings: list[str],
    ) -> tuple[list[VideoArtifact], list[str]]:
        width, height, fps = self._dimensions(job_input, preset, shorts=True)
        workspace = self._workspace(state)
        base = workspace / "render" / "shorts"
        ensure_dir(base)
        audio_by_scene = {audio.scene_id: audio for audio in narration.scenes}
        target = float(self.settings.shorts_target_seconds)
        groups: list[list] = []
        current: list = []
        current_duration = 0.0
        for scene in storyboard.scenes:
            audio = audio_by_scene.get(scene.scene_id)
            duration = (audio.duration_seconds + 0.45) if audio else scene.duration_seconds
            if current and current_duration + duration > target:
                groups.append(current)
                current = []
                current_duration = 0.0
                if len(groups) >= self.settings.shorts_max_count:
                    break
            current.append(scene)
            current_duration += duration
        if current and len(groups) < self.settings.shorts_max_count:
            groups.append(current)
        if not groups:
            groups = [storyboard.scenes[:1]]
        shorts: list[VideoArtifact] = []
        errors: list[str] = []
        for index, group in enumerate(groups[: self.settings.shorts_max_count], start=1):
            label = f"short_{index:02d}"
            try:
                artifact = self._render_one_short(
                    index=index,
                    label=label,
                    group=group,
                    state=state,
                    job_input=job_input,
                    storyboard=storyboard,
                    visual_plan=visual_plan,
                    narration=narration,
                    script=script,
                    assets=assets,
                    research=research,
                    theme=theme,
                    preset=preset,
                    width=width,
                    height=height,
                    fps=fps,
                    warnings=warnings,
                )
                shorts.append(artifact)
            except Exception as exc:
                logger.exception("Short %s failed", label)
                errors.append(f"{label} failed: {type(exc).__name__}: {exc}")
        return shorts, errors

    def _render_one_short(
        self,
        *,
        index: int,
        label: str,
        group: list,
        state: dict[str, Any],
        job_input: JobInput,
        storyboard: Storyboard,
        visual_plan: VisualPlan,
        narration: NarrationManifest,
        script: ScriptOutput,
        assets: AssetManifest | None,
        research: ResearchOutput | None,
        theme: Theme,
        preset: dict,
        width: int,
        height: int,
        fps: int,
        warnings: list[str],
    ) -> VideoArtifact:
        workspace = self._workspace(state)
        base = workspace / "render" / "shorts" / label
        ensure_dir(base)
        clips_dir = workspace / "clips" / "shorts" / label
        if clips_dir.exists():
            safe_rmtree(clips_dir, workspace)
        ensure_dir(clips_dir)
        audio_by_scene = {audio.scene_id: Path(audio.path) for audio in narration.scenes}
        requests = build_scene_requests(
            storyboard=storyboard,
            visual_plan=visual_plan,
            narration=narration,
            assets=assets,
            theme=theme,
            output_dir=base / "scenes",
            workspace=workspace,
            aspect="portrait",
            width=width,
            height=height,
            fps=fps,
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
            scene_ids=[scene.scene_id for scene in group],
        )
        clips: list[Path] = []
        for request in requests:
            audio_path = audio_by_scene.get(request.scene_id)
            if audio_path is None:
                raise RenderError(f"Missing audio for {request.scene_id}", stage="render")
            clips.append(self._render_scene_clip(request, audio_path, clips_dir, warnings, preset))
        timeline = concat_clips(
            clips,
            base / "timeline.mp4",
            width=width,
            height=height,
            fps=fps,
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
            audio_bitrate=str(preset["audio_bitrate"]),
        )
        timings: list[SceneTiming] = []
        cursor = 0.0
        for request, clip in zip(requests, clips, strict=True):
            duration = probe_video(clip).duration_seconds
            timings.append(
                SceneTiming(
                    scene_id=request.scene_id,
                    text=request.narration,
                    start=cursor,
                    duration=duration,
                )
            )
            cursor += duration
        subtitles = base / "subtitles.srt"
        write_srt(captions_for_timeline(timings, max_chars=30, max_words=8), subtitles)
        ok, detail = validate_srt(subtitles)
        if not ok:
            raise RenderError(f"Short subtitles are invalid: {detail}", stage="render")
        music = self._music_path(job_input, warnings)
        final_path = base / "final_video.mp4"
        finalize_video(
            timeline,
            final_path,
            subtitles=subtitles,
            burn_subtitles=bool(self.settings.burn_subtitles and preset.get("burn_subtitles", True)),
            music=music,
            music_volume=self.settings.music_volume,
            normalize_audio=bool(preset.get("normalize_audio", True)),
            x264_preset=str(preset["x264_preset"]),
            x264_crf=int(preset["x264_crf"]),
            audio_bitrate=str(preset["audio_bitrate"]),
            fps=fps,
            width=width,
            height=height,
            subtitle_font_size=30,
        )
        info = probe_video(final_path)
        if not info.has_video or not info.has_audio:
            raise RenderError(f"{label} is missing video/audio streams", stage="render")
        title = f"{script.title[:80]} - Part {index}"
        subtitle = (group[0].on_screen_text[0] if group[0].on_screen_text else script.title)[:100]
        thumbnail = self._make_thumbnail(
            final_path,
            base / "thumbnail.jpg",
            title,
            subtitle,
            theme,
            width=1080,
            height=1920,
        )
        metadata = VideoMetadata(
            job_id=state["job_id"],
            kind="short",
            title=title,
            description=(
                f"{script.hook[:600]}\n\n"
                f"Part {index} of {len(script.sections)}. Full sources and licences are in the "
                "long-form metadata when included.\n\n"
                "Generated with AI assistance. Verify important claims before publishing."
            ),
            tags=_tags(job_input.topic, script.title, "shorts", job_input.content_style),
            language=job_input.language,
            sources=[
                {"title": source.title, "url": source.url, "license": source.license}
                for source in (research.sources if research else [])
            ],
            license_notes=self._license_notes(assets, music is not None),
        )
        metadata_path = base / "metadata.json"
        metadata_path.write_text(
            json.dumps(metadata.model_dump(mode="json"), indent=2), encoding="utf-8"
        )
        return VideoArtifact(
            kind="short",
            index=index,
            path=str(final_path),
            width=info.width,
            height=info.height,
            fps=round(info.fps, 2),
            duration_seconds=round(info.duration_seconds, 2),
            size_bytes=final_path.stat().st_size,
            video_codec=info.video_codec,
            audio_codec=info.audio_codec,
            subtitles_path=str(subtitles),
            thumbnail_path=str(thumbnail),
            metadata_path=str(metadata_path),
        )

    # ------------------------------------------------------------------
    def _render_scene_clip(
        self,
        request: SceneRenderRequest,
        audio_path: Path,
        clips_dir: Path,
        warnings: list[str],
        preset: dict,
    ) -> Path:
        raw = clips_dir / f"_{request.scene_id}_raw.mp4"
        request.output_path = raw
        renderer_used = "programmatic"
        if (
            self.settings.enable_manim
            and not self.settings.test_mode
            and request.renderer == "manim"
            and manim_available()
        ):
            manim = ManimRenderer(self.settings, quality=str(preset["manim_quality"]))
            rendered = manim.render(request)
            if rendered is not None:
                renderer_used = "manim"
            else:
                warnings.append(
                    f"Manim failed for {request.scene_id}; used the programmatic renderer instead."
                )
        if renderer_used == "programmatic":
            render_scene(request)
        clip = clips_dir / f"{request.scene_id}.mp4"
        mux_scene(
            raw,
            audio_path,
            clip,
            audio_bitrate=str(preset["audio_bitrate"]),
        )
        raw.unlink(missing_ok=True)
        return clip

    def _render_bookend(
        self,
        request: SceneRenderRequest,
        clip_path: Path,
        warnings: list[str],
        preset: dict,
    ) -> Path:
        render_scene(request)
        mux_bookend(
            request.output_path,
            clip_path,
            duration=request.duration,
            audio_bitrate=str(preset["audio_bitrate"]),
        )
        request.output_path.unlink(missing_ok=True)
        _ = warnings
        return clip_path

    def _music_path(self, job_input: JobInput, warnings: list[str]) -> Path | None:
        if not job_input.include_music:
            return None
        if not self.settings.background_music_path:
            warnings.append(
                "Music was requested but BACKGROUND_MUSIC_PATH is not configured; continuing "
                "without music."
            )
            return None
        path = Path(self.settings.background_music_path)
        if not path.exists():
            warnings.append(f"Background music file not found ({path}); continuing without music.")
            return None
        return path

    def _make_thumbnail(
        self,
        video: Path,
        output: Path,
        title: str,
        subtitle: str,
        theme: Theme,
        *,
        width: int,
        height: int,
    ) -> Path:
        duration = probe_video(video).duration_seconds
        timestamp = min(max(0.2, duration * 0.2), 8.0)
        poster = output.with_name("poster_frame.jpg")
        extract_frame(video, poster, timestamp)
        generate_thumbnail(
            background=poster,
            title=title,
            subtitle=subtitle,
            output=output,
            width=width,
            height=height,
            theme=theme,
        )
        return output

    def _chapters(
        self,
        script: ScriptOutput,
        storyboard: Storyboard,
        timings: list[SceneTiming],
        title_duration: float,
        duration: float,
    ) -> list[dict[str, str]]:
        heading_by_section = {section.id: section.heading for section in script.sections}
        section_by_scene = {scene.scene_id: scene.section_id for scene in storyboard.scenes}
        first_start = {timing.scene_id: timing.start for timing in timings}
        chapters: list[dict[str, str]] = [{"start": "0:00", "title": "Introduction"}]
        seen: set[str] = set()
        for scene in storyboard.scenes:
            section_id = section_by_scene.get(scene.scene_id, "")
            heading = heading_by_section.get(section_id)
            if not heading or heading in seen:
                continue
            seen.add(heading)
            start = min(first_start.get(scene.scene_id, title_duration), max(0.0, duration - 5))
            chapters.append({"start": _format_timecode(start), "title": heading[:90]})
        if len(timings) < 3 or len(chapters) < 4:
            return []
        return chapters

    @staticmethod
    def _description(
        script: ScriptOutput, research: ResearchOutput | None, chapters: list[dict[str, str]]
    ) -> str:
        parts = [script.hook.strip(), ""]
        if research and research.summary:
            parts.append(research.summary.strip()[:900])
            parts.append("")
        if chapters:
            parts.append("Chapters")
            parts.extend(f"{chapter['start']}  {chapter['title']}" for chapter in chapters)
            parts.append("")
        if research and research.sources:
            parts.append("Sources")
            parts.extend(
                f"- {source.title}: {source.url}" for source in research.sources[:12]
            )
            parts.append("")
        parts.append(
            "Educational video generated with an agentic pipeline. Facts were source-checked "
            "where possible; always verify important claims before publishing."
        )
        return "\n".join(parts)[:4900]

    @staticmethod
    def _license_notes(assets: AssetManifest | None, music_used: bool) -> list[str]:
        notes = [
            "Narration was synthesized with Microsoft Edge TTS; review the service terms.",
            "Research snippets may be CC BY-SA (for example Wikipedia); attribution is listed "
            "with each source.",
        ]
        if assets and assets.assets:
            for asset in assets.assets[:20]:
                notes.append(
                    f"Asset {asset.id}: {asset.author} / {asset.license} / {asset.source_url}"
                )
        if music_used:
            notes.append(
                "Background music was supplied by the operator; the operator is responsible for "
                "its licence."
            )
        return notes
