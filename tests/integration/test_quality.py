"""Quality assurance must catch broken artifacts."""

from __future__ import annotations

import pytest

from app.agents.quality_assurance import QualityAssuranceAgent
from app.providers.llm.heuristic import HeuristicLLM
from app.schemas import JobInput, QACheck, QAIssue, VideoArtifact

pytestmark = pytest.mark.integration


def _agent(settings) -> QualityAssuranceAgent:
    return QualityAssuranceAgent(settings, HeuristicLLM())


class TestBadVideoDetection:
    def test_missing_file_is_an_error(self, settings, job_input, tmp_path):
        artifact = VideoArtifact(
            kind="long_form",
            path=str(tmp_path / "missing.mp4"),
            width=320,
            height=180,
            fps=10,
            duration_seconds=10,
            size_bytes=0,
        )
        issues: list[QAIssue] = []
        checks: list[QACheck] = []
        _agent(settings)._inspect(
            artifact, job_input=job_input, issues=issues, checks=checks
        )
        assert any(issue.check == "file_present" and issue.severity == "error" for issue in issues)
        assert not any(check.name == "streams" and check.passed for check in checks)

    def test_tiny_file_is_an_error(self, settings, job_input, tmp_path):
        path = tmp_path / "tiny.mp4"
        path.write_bytes(b"not a real video")
        artifact = VideoArtifact(
            kind="long_form",
            path=str(path),
            width=320,
            height=180,
            fps=10,
            duration_seconds=10,
            size_bytes=path.stat().st_size,
        )
        issues: list[QAIssue] = []
        checks: list[QACheck] = []
        _agent(settings)._inspect(
            artifact, job_input=job_input, issues=issues, checks=checks
        )
        assert issues
        assert issues[0].severity == "error"

    def test_wrong_resolution_flagged(self, settings, job_input, tmp_path):
        """A video with the wrong dimensions must fail the resolution check."""
        import subprocess

        path = tmp_path / "wrong.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc=size=640x360:rate=10:duration=3",
                "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(path),
            ],
            check=True,
            timeout=60,
        )
        artifact = VideoArtifact(
            kind="long_form",
            path=str(path),
            width=640,
            height=360,
            fps=10,
            duration_seconds=3.0,
            size_bytes=path.stat().st_size,
        )
        issues: list[QAIssue] = []
        checks: list[QACheck] = []
        _agent(settings)._inspect(
            artifact, job_input=job_input, issues=issues, checks=checks
        )
        assert any(issue.check == "resolution" and issue.severity == "error" for issue in issues)
