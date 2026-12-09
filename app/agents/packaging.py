"""Packaging Agent: human-friendly output tree, manifest, checksums, and ZIP."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from app.agents.base import BaseAgent
from app.schemas import (
    FactCheckOutput,
    JobInput,
    NarrationManifest,
    QAResult,
    RenderManifest,
    ResearchOutput,
    ScriptOutput,
    Storyboard,
    VisualPlan,
)
from app.services.artifact_manager import (
    PackagingError,
    copy_into,
    iter_files,
    safe_clean,
    sha256_file,
    write_checksums,
    zip_directory,
)
from app.utils.files import ensure_dir, human_size, utc_now_iso
from app.utils.retry import ValidationError

logger = logging.getLogger(__name__)


class PackagingAgent(BaseAgent):
    name = "packaging"

    # ------------------------------------------------------------------
    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        for key in ("script", "storyboard", "render_manifest"):
            if not state.get(key):
                raise ValidationError(f"{key} is missing; cannot package", stage="packaging")
        script = ScriptOutput.model_validate(state["script"])
        storyboard = Storyboard.model_validate(state["storyboard"])
        render = RenderManifest.model_validate(state["render_manifest"])
        research = (
            ResearchOutput.model_validate(state["research"]) if state.get("research") else None
        )
        fact_check = (
            FactCheckOutput.model_validate(state["fact_check"]) if state.get("fact_check") else None
        )
        narration = (
            NarrationManifest.model_validate(state["narration"]) if state.get("narration") else None
        )
        visual_plan = (
            VisualPlan.model_validate(state["visual_plan"]) if state.get("visual_plan") else None
        )
        qa = QAResult.model_validate(state["qa_results"]) if state.get("qa_results") else None

        output_root = self._package_root(state)
        if output_root.exists():
            # Replace only this job's generated output directory.
            safe_clean(output_root, output_root.parent)
        ensure_dir(output_root)

        files: list[dict[str, Any]] = []

        def record(source: Path, relative: str, kind: str) -> Path:
            destination = copy_into(Path(source), output_root / relative)
            files.append(
                {
                    "path": relative,
                    "kind": kind,
                    "size_bytes": destination.stat().st_size,
                    "sha256": sha256_file(destination),
                }
            )
            return destination

        # Videos ---------------------------------------------------------
        if render.long_form is not None:
            artifact = render.long_form
            record(Path(artifact.path), "long_form/video.mp4", "video")
            if artifact.thumbnail_path:
                record(Path(artifact.thumbnail_path), "long_form/thumbnail.jpg", "thumbnail")
            if artifact.subtitles_path:
                record(Path(artifact.subtitles_path), "long_form/subtitles.srt", "subtitles")
            if artifact.metadata_path:
                record(Path(artifact.metadata_path), "long_form/metadata.json", "metadata")
        for artifact in render.shorts:
            base = f"shorts/short_{artifact.index:02d}"
            record(Path(artifact.path), f"{base}/video.mp4", "video")
            if artifact.thumbnail_path:
                record(Path(artifact.thumbnail_path), f"{base}/thumbnail.jpg", "thumbnail")
            if artifact.subtitles_path:
                record(Path(artifact.subtitles_path), f"{base}/subtitles.srt", "subtitles")
            if artifact.metadata_path:
                record(Path(artifact.metadata_path), f"{base}/metadata.json", "metadata")

        # Production artifacts ------------------------------------------
        production_map = {
            "research/research.json": ("research.json", "research"),
            "research/sources.json": ("sources.json", "sources"),
            "research/fact_check.json": ("fact_check.json", "fact_check"),
            "production/script.json": ("script.json", "script"),
            "production/storyboard.json": ("storyboard.json", "storyboard"),
            "production/visual_plan.json": ("visual_plan.json", "visual_plan"),
            "production/asset_manifest.json": ("asset_manifest.json", "assets"),
            "production/narration.json": ("narration.json", "narration"),
            "production/render_manifest.json": ("render_manifest.json", "render_manifest"),
        }
        workspace = Path(state["workspace_dir"]).resolve()
        for source_rel, (target_name, kind) in production_map.items():
            source = workspace / source_rel
            if source.exists():
                record(source, f"production/{target_name}", kind)
        if qa is not None:
            record(workspace / "production" / "qa.json", "production/qa.json", "qa")

        # Human-readable documentation ----------------------------------
        self._write_text(
            output_root / "summary.md",
            self._summary(state, job_input, script, storyboard, render, qa),
        )
        self._write_text(
            output_root / "sources.md", self._sources_markdown(research, fact_check, narration)
        )
        self._write_text(output_root / "README.txt", self._readme(state, job_input, script))
        files.extend(
            [
                self._describe(output_root / "summary.md", "summary.md", "documentation"),
                self._describe(output_root / "sources.md", "sources.md", "documentation"),
                self._describe(output_root / "README.txt", "README.txt", "documentation"),
            ]
        )

        # Manifest, checksums, ZIP --------------------------------------
        manifest = {
            "job_id": state["job_id"],
            "generated_at": utc_now_iso(),
            "topic": job_input.topic,
            "title": script.title,
            "input": job_input.model_dump(mode="json"),
            "formats": {
                "long_form": render.long_form is not None,
                "shorts": len(render.shorts),
            },
            "qa_passed": qa.passed if qa else None,
            "files": sorted(files, key=lambda item: item["path"]),
            "total_bytes": sum(item["size_bytes"] for item in files),
            "limitations": self._limitations(state, job_input, render),
        }
        (output_root / "package_manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        files.append(
            self._describe(output_root / "package_manifest.json", "package_manifest.json", "manifest")
        )
        write_checksums(output_root, output_root / "checksums.sha256")

        zip_path = output_root.parent / f"{state['job_id']}.zip"
        zip_directory(output_root, zip_path, arc_root=state["job_id"])
        logger.info(
            "Package complete: %s files, %s, zip=%s",
            len(files),
            human_size(manifest["total_bytes"]),
            zip_path,
        )
        self.save_artifact(state, "production", "package.json", manifest)
        return {
            "package": {
                **manifest,
                "directory": str(output_root),
                "zip_path": str(zip_path),
                "zip_size_bytes": zip_path.stat().st_size,
                "checksums_path": str(output_root / "checksums.sha256"),
            }
        }

    # ------------------------------------------------------------------
    def finalize_package(self, state: dict[str, Any], *, execution_report: dict[str, Any]) -> dict[str, Any]:
        """Add the final execution report and refresh the manifest/checksums/ZIP."""
        output_root = self._package_root(state)
        if not output_root.exists():
            raise PackagingError(f"Package directory disappeared: {output_root}")
        report_path = output_root / "execution_report.json"
        report_path.write_text(
            json.dumps(execution_report, indent=2, default=str), encoding="utf-8"
        )
        summary_path = output_root / "summary.md"
        if summary_path.exists():
            with summary_path.open("a", encoding="utf-8") as handle:
                handle.write(
                    "\n## Run report\n\n"
                    f"- Status: **{execution_report.get('status')}**\n"
                    f"- Duration: {execution_report.get('duration_seconds', 0):.1f}s\n"
                    f"- Warnings: {len(execution_report.get('warnings') or [])}\n"
                    f"- Errors: {len(execution_report.get('errors') or [])}\n"
                )
        manifest_path = output_root / "package_manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        else:
            manifest = {"job_id": state["job_id"]}
        entries = []
        for path in iter_files(output_root):
            relative = path.relative_to(output_root).as_posix()
            if relative in {"package_manifest.json", "checksums.sha256"}:
                continue
            entries.append(
                {
                    "path": relative,
                    "kind": "report" if relative == "execution_report.json" else "artifact",
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                }
            )
        manifest["files"] = sorted(entries, key=lambda item: item["path"])
        manifest["total_bytes"] = sum(item["size_bytes"] for item in entries)
        manifest["finalized_at"] = utc_now_iso()
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        write_checksums(output_root, output_root / "checksums.sha256")
        zip_path = output_root.parent / f"{state['job_id']}.zip"
        zip_directory(output_root, zip_path, arc_root=state["job_id"])
        return {
            "zip_path": str(zip_path),
            "zip_size_bytes": zip_path.stat().st_size,
            "execution_report_path": str(report_path),
        }

    # ------------------------------------------------------------------
    @staticmethod
    def _package_root(state: dict[str, Any]) -> Path:
        output_root = Path(state["output_dir"]).resolve()
        if output_root.name != state["job_id"]:
            raise PackagingError(
                f"Output directory {output_root} does not match job id {state['job_id']}"
            )
        return output_root

    @staticmethod
    def _write_text(path: Path, text: str) -> None:
        ensure_dir(path.parent)
        path.write_text(text, encoding="utf-8")

    @staticmethod
    def _describe(path: Path, relative: str, kind: str) -> dict[str, Any]:
        if not path.exists():
            raise PackagingError(f"Packaging output is missing: {path}")
        return {
            "path": relative,
            "kind": kind,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }

    def _summary(
        self,
        state: dict[str, Any],
        job_input: JobInput,
        script: ScriptOutput,
        storyboard: Storyboard,
        render: RenderManifest,
        qa: QAResult | None,
    ) -> str:
        lines = [
            f"# {script.title}",
            "",
            f"- **Job ID:** `{state['job_id']}`",
            f"- **Topic:** {job_input.topic}",
            f"- **Style:** {job_input.content_style}",
            f"- **Requested length:** {job_input.duration_minutes} minutes",
            f"- **Language:** {job_input.language}",
            f"- **Quality preset:** {job_input.quality_preset}",
            f"- **Scenes:** {len(storyboard.scenes)}",
            f"- **Formats:** {job_input.output_format}",
            f"- **QA:** {'passed' if qa and qa.passed else 'issues detected'} "
            f"({len(qa.issues) if qa else 'n/a'} issue(s))",
            "",
            "## Hook",
            "",
            script.hook,
            "",
        ]
        if render.long_form is not None:
            video = render.long_form
            lines.extend(
                [
                    "## Long-form video",
                    "",
                    f"- File: `long_form/video.mp4`",
                    f"- Duration: {video.duration_seconds:.1f}s",
                    f"- Resolution: {video.width}x{video.height} @ {video.fps:.2f} fps",
                    f"- Size: {human_size(video.size_bytes)}",
                    "",
                ]
            )
        if render.shorts:
            lines.extend(["## Shorts", ""])
            for artifact in render.shorts:
                lines.append(
                    f"- `shorts/short_{artifact.index:02d}/video.mp4` - "
                    f"{artifact.duration_seconds:.1f}s, {artifact.width}x{artifact.height}"
                )
            lines.append("")
        if qa and qa.issues:
            lines.extend(["## QA findings", ""])
            for issue in qa.issues[:20]:
                emoji = "ERROR" if issue.severity == "error" else "WARN"
                lines.append(f"- **{emoji}** `{issue.check}`: {issue.message}")
            lines.append("")
        lines.extend(
            [
                "## Contents",
                "",
                "- `long_form/` - final MP4, thumbnail, subtitles, upload metadata",
                "- `shorts/` - dedicated portrait MP4s with their own captions and metadata",
                "- `production/` - research, sources, fact check, script, storyboard,",
                "  visual plan, narration and QA records",
                "- `package_manifest.json` - every file with size and SHA-256",
                "- `checksums.sha256` - integrity list",
                "",
                "> Generated with AI assistance. Review facts, rights, and platform policies",
                "> before publishing.",
            ]
        )
        return "\n".join(lines) + "\n"

    @staticmethod
    def _sources_markdown(
        research: ResearchOutput | None,
        fact_check: FactCheckOutput | None,
        narration: NarrationManifest | None,
    ) -> str:
        lines = ["# Sources and production record", ""]
        if research and research.sources:
            lines.extend(["## Retrieved sources", ""])
            for source in research.sources:
                lines.append(f"- [{source.title}]({source.url}) - {source.provider}")
                if source.license:
                    lines.append(f"  - Licence: {source.license}")
                if source.retrieved_at:
                    lines.append(f"  - Retrieved: {source.retrieved_at}")
            lines.append("")
        else:
            lines.extend(
                [
                    "## Retrieved sources",
                    "",
                    "No live sources were retrieved for this job. The script is conceptual and",
                    "must not be treated as fact-checked.",
                    "",
                ]
            )
        if fact_check and fact_check.claims:
            lines.extend(["## Claim review", ""])
            for claim in fact_check.claims[:40]:
                lines.append(f"- **{claim.status}** ({claim.confidence:.2f}) - {claim.statement}")
                if claim.rationale:
                    lines.append(f"  - {claim.rationale}")
            lines.append("")
        if narration:
            lines.extend(
                [
                    "## Narration",
                    "",
                    f"- Provider: {narration.provider}",
                    f"- Voice: {narration.voice}",
                    f"- Rate: {narration.rate}, pitch: {narration.pitch}",
                    f"- Duration: {narration.total_duration_seconds:.1f}s",
                    "",
                ]
            )
        return "\n".join(lines) + "\n"

    @staticmethod
    def _readme(state: dict[str, Any], job_input: JobInput, script: ScriptOutput) -> str:
        return (
            f"{script.title}\n"
            f"{'=' * len(script.title)}\n\n"
            f"Job: {state['job_id']}\n"
            f"Topic: {job_input.topic}\n"
            f"Format: {job_input.output_format}\n"
            f"Language: {job_input.language}\n\n"
            "This package is self-contained. Video files are H.264/AAC MP4. Subtitles are\n"
            "SRT. Upload metadata is JSON. Research and fact-check records are included for\n"
            "transparency, together with licence and attribution notes.\n\n"
            "Checklist before publishing:\n"
            "1. Watch the final video end to end.\n"
            "2. Verify all factual and numerical claims against the listed sources.\n"
            "3. Confirm the licence of every downloaded asset and any supplied music.\n"
            "4. Add your own branding, end screen, and platform-specific metadata.\n"
            "5. Disclose synthetic narration and AI assistance where required.\n"
        )

    @staticmethod
    def _limitations(
        state: dict[str, Any], job_input: JobInput, render: RenderManifest
    ) -> list[str]:
        limitations = [
            "QA checks are automated and cannot judge factual accuracy or editorial quality.",
            "Edge TTS is a free external service without a stability guarantee.",
            "Downloaded assets are limited to Wikimedia Commons and require attribution.",
            "Automated YouTube upload is intentionally not implemented; publish manually "
            "after review.",
        ]
        snapshot = state.get("settings_snapshot") or {}
        provider = snapshot.get("llm_provider", "auto")
        if provider == "heuristic" or (provider == "auto" and not snapshot.get("openrouter_api_key") and not snapshot.get("groq_api_key")):
            limitations.append(
                "This job used the offline deterministic writer, not a language model."
            )
        if render.failed_formats:
            limitations.append(
                "These formats failed and are absent: " + ", ".join(render.failed_formats)
            )
        if job_input.output_format == "shorts":
            limitations.append(
                "Shorts-only jobs still reuse the same research and narration pipeline; "
                "long-form video is not produced."
            )
        return limitations
