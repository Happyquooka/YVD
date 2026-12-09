"""GitHub Actions client and summary rendering (no network)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.services.github_actions import GitHubActionsClient
from app.utils.retry import ConfigurationError


def _client(settings: Settings, handler) -> tuple[GitHubActionsClient, httpx.AsyncClient]:
    transport = httpx.MockTransport(handler)
    async_client = httpx.AsyncClient(
        base_url=settings.github_api_url, transport=transport, timeout=5.0
    )
    return GitHubActionsClient(settings, client=async_client), async_client


@pytest.mark.asyncio
async def test_dispatch_sends_clean_inputs(settings, monkeypatch):
    settings.github_repository = "octo/demo"
    settings.github_token = "test-token"
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["auth"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content)
        return httpx.Response(204)

    client, http = _client(settings, handler)
    try:
        result = await client.dispatch(
            {
                "topic": "How tides work",
                "duration_minutes": 5,
                "unexpected": "ignored",
                "job_id": None,
            }
        )
    finally:
        await http.aclose()
    assert "octo/demo" in captured["path"]
    assert captured["auth"] == "Bearer test-token"
    assert captured["payload"]["ref"] == settings.github_ref
    assert captured["payload"]["inputs"]["topic"] == "How tides work"
    assert "unexpected" not in captured["payload"]["inputs"]
    assert "job_id" not in captured["payload"]["inputs"]
    assert result["repository"] == "octo/demo"


@pytest.mark.asyncio
async def test_dispatch_requires_token(settings):
    settings.github_token = ""
    client = GitHubActionsClient(settings)
    with pytest.raises(ConfigurationError):
        await client.dispatch({"topic": "Tides"})


@pytest.mark.asyncio
async def test_dispatch_requires_repository(settings):
    settings.github_token = "token"
    settings.github_repository = "owner/repo"
    client = GitHubActionsClient(settings)
    with pytest.raises(ConfigurationError):
        await client.dispatch({"topic": "Tides"})


@pytest.mark.asyncio
async def test_latest_run_parses_response(settings):
    settings.github_repository = "octo/demo"
    settings.github_token = "token"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "workflow_runs": [
                    {
                        "id": 1,
                        "status": "completed",
                        "conclusion": "success",
                        "html_url": "https://example.test/run/1",
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            },
        )

    client, http = _client(settings, handler)
    try:
        run = await client.latest_run()
    finally:
        await http.aclose()
    assert run["conclusion"] == "success"
    assert run["url"].endswith("/run/1")


def test_summary_handles_missing_result(monkeypatch):
    from scripts.render_github_summary import build_summary

    monkeypatch.setenv("INPUT_TOPIC", "How tides work")
    monkeypatch.setenv("JOB_ID", "job-1")
    summary = build_summary(None)
    assert "How tides work" in summary
    assert "No machine-readable result" in summary


def test_summary_renders_result(monkeypatch):
    from scripts.render_github_summary import build_summary

    summary = build_summary(
        {
            "status": "partial",
            "qa_passed": True,
            "failed_stage": None,
            "directory": "/tmp/out/job-1",
            "zip": "/tmp/out/job-1.zip",
            "stage_status": {"research": "success", "render_shorts": "failed"},
            "warnings": ["one warning"],
            "errors": [{"stage": "render_shorts", "category": "render", "message": "boom"}],
        }
    )
    assert "partial" in summary
    assert "render_shorts" in summary
    assert "one warning" in summary
    assert "boom" in summary
