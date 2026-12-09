"""End-to-end offline pipeline tests.

These run the real 15-stage LangGraph workflow, real FFmpeg, real Pillow, and
the real packaging code, but with the deterministic heuristic writer and mock
TTS. They are deliberately small (test resolution, 2 minute request) so they
finish in well under a minute on CI.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from app.main import run_pipeline
from app.render.ffmpeg.probe import probe_video
from app.render.subtitles.generator import validate_srt

pytestmark = pytest.mark.e2e


async def _run(settings, job_input, job_id: str, output_format: str):
    settings.test_mode = True
    settings.burn_subtitles = False
    job = job_input.model_copy(update={"job_id": job_id, "output_format": output_format})
    result = await run_pipeline(settings, job)
    return result


class TestBothFormats:
    @pytest.mark.asyncio
    async def test_both_formats_complete_and_package(self, settings, job_input):
        result = await _run(settings, job_input, "e2e-both", "both")
        assert result["status"] == "completed", result.get("errors")
        assert result.get("failed_stage") is None
        assert result["qa_results"]["passed"] is True

        package = result["package"]
        root = Path(package["directory"])
        zip_path = Path(package["zip_path"])
        assert root.exists() and zip_path.exists()
        # Documented layout: output/<job_id>/ plus output/<job_id>.zip.
        assert root.name == "e2e-both"
        assert root.parent.name == "output"
        assert zip_path == root.parent / "e2e-both.zip"

        # Required long-form artifacts.
        long_video = root / "long_form/video.mp4"
        assert long_video.exists() and long_video.stat().st_size > 10_000
        info = probe_video(long_video)
        assert info.has_video and info.has_audio
        assert (info.width, info.height) == (320, 180)
        assert info.duration_seconds > 4
        assert (root / "long_form/subtitles.srt").exists()
        assert (root / "long_form/thumbnail.jpg").exists()
        assert (root / "long_form/metadata.json").exists()

        # Dedicated portrait Shorts, not cropped landscape.
        shorts = sorted((root / "shorts").glob("short_*/video.mp4"))
        assert shorts, "expected at least one Short"
        for short in shorts:
            short_info = probe_video(short)
            assert short_info.height > short_info.width
            assert (short_info.width, short_info.height) == (180, 320)
            assert validate_srt(short.with_name("subtitles.srt"))[0]

        # Production artifacts and human-facing documentation.
        for relative in (
            "production/research.json",
            "production/fact_check.json",
            "production/script.json",
            "production/storyboard.json",
            "production/visual_plan.json",
            "production/narration.json",
            "production/render_manifest.json",
            "production/qa.json",
            "sources.md",
            "summary.md",
            "README.txt",
            "checksums.sha256",
            "package_manifest.json",
            "execution_report.json",
        ):
            assert (root / relative).exists(), f"missing {relative}"

        report = json.loads((root / "execution_report.json").read_text())
        assert report["status"] == "completed"
        assert report["environment"]["llm"] == "heuristic"
        stages = {item["stage"] for item in report["stages"]}
        assert {"research", "render_long_form", "quality_check", "finalize_job"} <= stages

        with zipfile.ZipFile(zip_path) as archive:
            names = set(archive.namelist())
        assert "e2e-both/long_form/video.mp4" in names
        assert any(name.startswith("e2e-both/shorts/") for name in names)


class TestShortsOnly:
    @pytest.mark.asyncio
    async def test_shorts_only_skips_long_form(self, settings, job_input):
        result = await _run(settings, job_input, "e2e-shorts", "shorts")
        assert result["status"] == "completed", result.get("errors")
        assert result["qa_results"]["passed"] is True
        root = Path(result["package"]["directory"])
        assert not (root / "long_form").exists()
        shorts = sorted((root / "shorts").glob("short_*/video.mp4"))
        assert shorts
        assert "render_long_form" not in result["stage_status"]
        assert "render_shorts" in result["stage_status"]
        report = json.loads((root / "execution_report.json").read_text())
        assert report["status"] == "completed"


class TestLongFormOnly:
    @pytest.mark.asyncio
    async def test_long_form_only_skips_shorts(self, settings, job_input):
        result = await _run(settings, job_input, "e2e-long", "long_form")
        assert result["status"] == "completed", result.get("errors")
        root = Path(result["package"]["directory"])
        assert (root / "long_form/video.mp4").exists()
        assert not (root / "shorts").exists()
        assert "render_shorts" not in result["stage_status"]


class TestFailureIsolation:
    @pytest.mark.asyncio
    async def test_shorts_failure_preserves_long_form(
        self, settings, job_input, monkeypatch
    ):
        """A failing Shorts render must not destroy a successful long-form video."""
        from app.agents.renderer import RendererAgent

        def boom(*args, **kwargs):
            raise RuntimeError("simulated Shorts renderer outage")

        monkeypatch.setattr(RendererAgent, "_render_shorts", boom)
        result = await _run(settings, job_input, "e2e-isolation", "both")
        assert result["status"] == "partial", result.get("errors")
        root = Path(result["package"]["directory"])
        assert (root / "long_form/video.mp4").exists()
        assert not list((root / "shorts").glob("short_*/video.mp4"))
        manifest = json.loads((root / "production/render_manifest.json").read_text())
        assert "shorts" in manifest["failed_formats"]
        report = json.loads((root / "execution_report.json").read_text())
        assert report["status"] == "partial"
        assert Path(result["package"]["zip_path"]).exists()
