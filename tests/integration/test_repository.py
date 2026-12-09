"""Repository configuration: workflow YAML and job lifecycle."""

from __future__ import annotations

import pytest
import yaml

from app.services.job_manager import JobManager
from app.utils.retry import DuplicateJobError

pytestmark = pytest.mark.integration

INPUTS = {
    "topic",
    "duration_minutes",
    "content_style",
    "output_format",
    "language",
    "narration_voice",
    "quality_preset",
    "job_id",
}


class TestWorkflowYaml:
    def test_generate_workflow_contract(self, repo_root):
        path = repo_root / ".github/workflows/generate-video.yml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        # PyYAML (YAML 1.1) parses the unquoted key `on` as boolean True.
        triggers = data.get("on", data.get(True))
        assert triggers is not None
        dispatch = triggers["workflow_dispatch"]
        assert set(dispatch["inputs"]) == INPUTS
        assert dispatch["inputs"]["topic"]["required"] is True
        assert dispatch["inputs"]["duration_minutes"]["default"] == "5"

    def test_workflow_safety(self, repo_root):
        data = yaml.safe_load(
            (repo_root / ".github/workflows/generate-video.yml").read_text(encoding="utf-8")
        )
        text = (repo_root / ".github/workflows/generate-video.yml").read_text(encoding="utf-8")
        assert data["permissions"] == {"contents": "read"}
        assert "concurrency" in data
        job = data["jobs"]["generate"]
        assert job["timeout-minutes"] <= 120
        assert "actions/upload-artifact" in text
        assert "if: always()" in text
        assert "${{ secrets.OPENROUTER_API_KEY }}" in text
        assert "${{ secrets.GROQ_API_KEY }}" in text
        # User inputs are passed to shell via environment variables, then quoted.
        assert "INPUT_TOPIC: ${{ github.event.inputs.topic }}" in text
        assert '--topic "${INPUT_TOPIC}"' in text

    def test_ci_workflow_parses(self, repo_root):
        data = yaml.safe_load(
            (repo_root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        )
        assert data["permissions"] == {"contents": "read"}
        assert "test" in data["jobs"]


class TestJobManager:
    def test_prepare_and_lock(self, settings):
        manager = JobManager(settings)
        job_id, workspace, output = manager.prepare("lock-test", "Tides")
        assert job_id == "lock-test"
        assert workspace.exists() and output.exists()
        with manager.lock(job_id):
            with pytest.raises(DuplicateJobError):
                with manager.lock(job_id):
                    pass
        # Lock file is released.
        assert not (workspace / ".job.lock").exists()

    def test_purge_job(self, settings):
        manager = JobManager(settings)
        job_id, workspace, output = manager.prepare("purge-test", "Tides")
        (output / "file.txt").write_text("x")
        removed = manager.purge_job(manager.output_root, manager.workspace_root, job_id)
        assert len(removed) >= 2
        assert not workspace.exists()
        assert not output.exists()

    def test_invalid_job_id(self, settings):
        manager = JobManager(settings)
        with pytest.raises(Exception):
            manager.prepare("../escape", "Tides")
