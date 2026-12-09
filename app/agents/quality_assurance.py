"""Quality Assurance Agent.

Inspects every rendered artifact with objective media checks (streams,
resolution, duration, fps, black frames, loudness, subtitles, thumbnails,
metadata) and reports precise, actionable issues. It never re-renders; the
graph routes failing formats to the repair stage.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from PIL import Image

from app.agents.base import BaseAgent
from app.config import Settings
from app.providers.llm.base import BaseLLM
from app.render.ffmpeg.probe import detect_black_frames, measure_volume, probe_video
from app.render.subtitles.generator import validate_srt
from app.schemas import (
    JobInput,
    QACheck,
    QAIssue,
    QAResult,
    RenderManifest,
    VideoArtifact,
)
from app.utils.retry import ValidationError

logger = logging.getLogger(__name__)

_MIN_LONG_FORM_SECONDS = 8.0
_MAX_SHORT_SECONDS = 185.0


class QualityAssuranceAgent(BaseAgent):
    name = "quality_assurance"

    # ------------------------------------------------------------------
    def _expected_dimensions(self, job_input: JobInput, *, shorts: bool) -> tuple[int, int, int]:
        preset = self.settings.render_preset(job_input.quality_preset)
        if shorts:
            width = self.settings.shorts_width_override or int(preset["shorts_width"])
            height = self.settings.shorts_height_override or int(preset["shorts_height"])
        else:
            width = self.settings.render_width_override or int(preset["long_width"])
            height = self.settings.render_height_override or int(preset["long_height"])
        fps = self.settings.fps_override or int(preset["fps"])
        return width, height, fps

    # ------------------------------------------------------------------
    def _inspect(
        self,
        artifact: VideoArtifact,
        *,
        job_input: JobInput,
        issues: list[QAIssue],
        checks: list[QACheck],
    ) -> None:
        kind = artifact.kind
        label = "long-form" if kind == "long_form" else f"short {artifact.index:02d}"
        prefix = f"{kind}:{artifact.index}"
        expected_w, expected_h, expected_fps = self._expected_dimensions(
            job_input, shorts=kind == "short"
        )
        path = Path(artifact.path)
        if not path.exists() or path.stat().st_size < 10_000:
            issues.append(
                QAIssue(
                    check="file_present",
                    severity="error",
                    message=f"{label} video is missing or implausibly small",
                    artifact=str(path),
                )
            )
            checks.append(QACheck(name="file_present", passed=False, detail="missing", artifact=prefix))
            return
        checks.append(
            QACheck(
                name="file_present",
                passed=True,
                detail=f"{path.stat().st_size / (1024 * 1024):.2f} MB",
                artifact=prefix,
            )
        )
        info = probe_video(path)
        streams_ok = info.has_video and info.has_audio and info.duration_seconds > 0.5
        if not streams_ok:
            issues.append(
                QAIssue(
                    check="streams",
                    severity="error",
                    message=(
                        f"{label} is missing a usable video/audio stream "
                        f"(video={info.has_video}, audio={info.has_audio}, "
                        f"duration={info.duration_seconds:.2f}s)"
                    ),
                    artifact=str(path),
                )
            )
        checks.append(
            QACheck(
                name="streams",
                passed=streams_ok,
                detail=(
                    f"video={info.video_codec or 'none'} audio={info.audio_codec or 'none'} "
                    f"duration={info.duration_seconds:.2f}s"
                ),
                artifact=prefix,
            )
        )
        if not streams_ok:
            return

        resolution_ok = (info.width, info.height) == (expected_w, expected_h)
        if not resolution_ok:
            issues.append(
                QAIssue(
                    check="resolution",
                    severity="error",
                    message=(
                        f"{label} is {info.width}x{info.height}; expected "
                        f"{expected_w}x{expected_h}"
                    ),
                    artifact=str(path),
                )
            )
        checks.append(
            QACheck(
                name="resolution",
                passed=resolution_ok,
                detail=f"{info.width}x{info.height}",
                artifact=prefix,
            )
        )

        fps_ok = abs(info.fps - expected_fps) <= 0.6
        if not fps_ok:
            issues.append(
                QAIssue(
                    check="fps",
                    severity="warning",
                    message=f"{label} runs at {info.fps:.2f} fps; expected ~{expected_fps}",
                    artifact=str(path),
                )
            )
        checks.append(
            QACheck(name="fps", passed=fps_ok, detail=f"{info.fps:.2f}", artifact=prefix)
        )

        if kind == "long_form":
            duration_ok = info.duration_seconds >= _MIN_LONG_FORM_SECONDS
            if not duration_ok:
                issues.append(
                    QAIssue(
                        check="duration",
                        severity="error",
                        message=f"{label} is only {info.duration_seconds:.1f}s long",
                        artifact=str(path),
                    )
                )
        else:
            duration_ok = 4.0 <= info.duration_seconds <= _MAX_SHORT_SECONDS
            if not duration_ok:
                issues.append(
                    QAIssue(
                        check="duration",
                        severity="error",
                        message=(
                            f"{label} duration {info.duration_seconds:.1f}s is outside the "
                            f"4-{_MAX_SHORT_SECONDS:.0f}s Shorts window"
                        ),
                        artifact=str(path),
                    )
                )
        checks.append(
            QACheck(
                name="duration",
                passed=duration_ok,
                detail=f"{info.duration_seconds:.2f}s",
                artifact=prefix,
            )
        )

        try:
            black = detect_black_frames(path)
            black_seconds = sum(segment["duration"] for segment in black)
        except Exception as exc:  # pragma: no cover - ffmpeg edge case
            logger.warning("Black-frame detection failed for %s: %s", path, exc)
            black_seconds = 0.0
        ratio = black_seconds / max(0.1, info.duration_seconds)
        black_ok = ratio < 0.30
        if ratio >= 0.10:
            issues.append(
                QAIssue(
                    check="black_frames",
                    severity="error" if ratio >= 0.30 else "warning",
                    message=(
                        f"{label} contains {black_seconds:.1f}s of black frames "
                        f"({ratio * 100:.0f}% of runtime)"
                    ),
                    artifact=str(path),
                )
            )
        checks.append(
            QACheck(
                name="black_frames",
                passed=black_ok,
                detail=f"{black_seconds:.2f}s black ({ratio * 100:.1f}%)",
                artifact=prefix,
            )
        )

        try:
            volume = measure_volume(path)
        except Exception as exc:  # pragma: no cover
            logger.warning("Volume measurement failed for %s: %s", path, exc)
            volume = {"mean_volume_db": -99.0, "max_volume_db": -99.0}
        silent = volume["max_volume_db"] < -55.0
        if silent:
            issues.append(
                QAIssue(
                    check="audio_level",
                    severity="error",
                    message=(
                        f"{label} audio is effectively silent "
                        f"(peak {volume['max_volume_db']:.1f} dB)"
                    ),
                    artifact=str(path),
                )
            )
        elif volume["mean_volume_db"] < -45.0:
            issues.append(
                QAIssue(
                    check="audio_level",
                    severity="warning",
                    message=(
                        f"{label} audio is quiet (mean {volume['mean_volume_db']:.1f} dB)"
                    ),
                    artifact=str(path),
                )
            )
        checks.append(
            QACheck(
                name="audio_level",
                passed=not silent,
                detail=(
                    f"mean={volume['mean_volume_db']:.1f}dB "
                    f"peak={volume['max_volume_db']:.1f}dB"
                ),
                artifact=prefix,
            )
        )

        if artifact.subtitles_path:
            subtitles_ok, detail = validate_srt(Path(artifact.subtitles_path))
        else:
            subtitles_ok, detail = False, "no subtitle path recorded"
        if not subtitles_ok:
            issues.append(
                QAIssue(
                    check="subtitles",
                    severity="warning",
                    message=f"{label} subtitles: {detail}",
                    artifact=artifact.subtitles_path,
                )
            )
        checks.append(
            QACheck(name="subtitles", passed=subtitles_ok, detail=detail, artifact=prefix)
        )

        if artifact.thumbnail_path and Path(artifact.thumbnail_path).exists():
            try:
                with Image.open(artifact.thumbnail_path) as image:
                    image.verify()
                with Image.open(artifact.thumbnail_path) as image:
                    size = image.size
                thumbnail_ok = size[0] >= 640 and size[1] >= 360
                detail = f"{size[0]}x{size[1]}"
            except Exception as exc:
                thumbnail_ok, detail = False, f"unreadable: {exc}"
        else:
            thumbnail_ok, detail = False, "missing thumbnail"
        if not thumbnail_ok:
            issues.append(
                QAIssue(
                    check="thumbnail",
                    severity="warning",
                    message=f"{label} thumbnail: {detail}",
                    artifact=artifact.thumbnail_path,
                )
            )
        checks.append(
            QACheck(name="thumbnail", passed=thumbnail_ok, detail=detail, artifact=prefix)
        )

        metadata_ok = False
        metadata_detail = "missing metadata file"
        if artifact.metadata_path and Path(artifact.metadata_path).exists():
            try:
                payload = json.loads(Path(artifact.metadata_path).read_text(encoding="utf-8"))
                metadata_ok = bool(payload.get("title")) and bool(payload.get("description"))
                metadata_detail = "title and description present" if metadata_ok else "title/description missing"
            except (json.JSONDecodeError, OSError) as exc:
                metadata_detail = f"invalid: {exc}"
        if not metadata_ok:
            issues.append(
                QAIssue(
                    check="metadata",
                    severity="warning",
                    message=f"{label} metadata: {metadata_detail}",
                    artifact=artifact.metadata_path,
                )
            )
        checks.append(
            QACheck(name="metadata", passed=metadata_ok, detail=metadata_detail, artifact=prefix)
        )

    # ------------------------------------------------------------------
    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not state.get("render_manifest"):
            raise ValidationError("Render manifest is missing", stage="quality_assurance")
        manifest = RenderManifest.model_validate(state["render_manifest"])
        issues: list[QAIssue] = []
        checks: list[QACheck] = []
        artifacts: list[VideoArtifact] = []
        if manifest.long_form is not None:
            artifacts.append(manifest.long_form)
        artifacts.extend(manifest.shorts)
        if not artifacts:
            issues.append(
                QAIssue(
                    check="outputs",
                    severity="error",
                    message="No video artifacts were produced for any requested format",
                    artifact="",
                )
            )

        failed_formats: set[str] = set()
        for artifact in artifacts:
            before = len([issue for issue in issues if issue.severity == "error"])
            self._inspect(artifact, job_input=job_input, issues=issues, checks=checks)
            after = len([issue for issue in issues if issue.severity == "error"])
            if after > before:
                failed_formats.add("long_form" if artifact.kind == "long_form" else "shorts")

        if job_input.wants_long_form and manifest.long_form is None:
            issues.append(
                QAIssue(
                    check="requested_format",
                    severity="error",
                    message="Long-form output was requested but is missing",
                    artifact="long_form",
                )
            )
            failed_formats.add("long_form")
        if job_input.wants_shorts and not manifest.shorts:
            issues.append(
                QAIssue(
                    check="requested_format",
                    severity="error",
                    message="Shorts output was requested but none were produced",
                    artifact="shorts",
                )
            )
            failed_formats.add("shorts")

        errors = [issue for issue in issues if issue.severity == "error"]
        passed = not errors
        if manifest.failed_formats:
            issues.append(
                QAIssue(
                    check="renderer_failures",
                    severity="warning",
                    message=(
                        "Renderer reported failed formats: "
                        + ", ".join(manifest.failed_formats)
                    ),
                    artifact="",
                )
            )
        result = QAResult(
            job_id=state["job_id"],
            passed=passed,
            attempts=int((state.get("retry_counts") or {}).get("quality_repair", 0)) + 1,
            artifacts=[artifact.path for artifact in artifacts],
            issues=issues,
            checks=checks,
            failed_formats=sorted(failed_formats),
        )
        self.save_artifact(state, "production", "qa.json", result.model_dump(mode="json"))
        logger.info(
            "QA complete: passed=%s, %s error(s), %s warning(s), failed formats=%s",
            passed,
            len(errors),
            len([issue for issue in issues if issue.severity == "warning"]),
            result.failed_formats,
        )
        return {"qa_results": result.model_dump(mode="json")}
