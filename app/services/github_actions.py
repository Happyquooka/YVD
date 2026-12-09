"""GitHub Actions API client used by the local trigger utility.

The workflow itself is the primary entry point; this module only starts it and
optionally reports the run URL. It never embeds secrets in URLs or logs.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import Settings
from app.utils.retry import ConfigurationError, NetworkError

logger = logging.getLogger(__name__)

WORKFLOW_INPUTS = (
    "topic",
    "duration_minutes",
    "content_style",
    "output_format",
    "language",
    "narration_voice",
    "quality_preset",
    "job_id",
)


class GitHubActionsClient:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._client = client

    def _auth_headers(self) -> dict[str, str]:
        if not self.settings.github_token:
            raise ConfigurationError("GITHUB_TOKEN is required to dispatch a workflow")
        return {
            "Authorization": f"Bearer {self.settings.github_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "AIYouTubeStudio/1.0",
        }

    def _http(self) -> httpx.AsyncClient:
        headers = self._auth_headers()
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.settings.github_api_url.rstrip("/"),
                timeout=30.0,
                headers=headers,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def dispatch(self, inputs: dict[str, Any], *, ref: str | None = None) -> dict[str, Any]:
        clean = {key: str(value) for key, value in inputs.items() if key in WORKFLOW_INPUTS and value is not None}
        missing = [key for key in ("topic",) if not clean.get(key)]
        if missing:
            raise ConfigurationError(f"Workflow input(s) missing: {', '.join(missing)}")
        repository = self.settings.github_repository
        if repository == "owner/repo" or "/" not in repository:
            raise ConfigurationError(
                "Set GITHUB_REPOSITORY to owner/repository before dispatching"
            )
        url = (
            f"/repos/{repository}/actions/workflows/"
            f"{self.settings.github_workflow_file}/dispatches"
        )
        payload = {"ref": ref or self.settings.github_ref, "inputs": clean}
        try:
            response = await self._http().post(
                url, json=payload, headers=self._auth_headers()
            )
        except httpx.HTTPError as exc:
            raise NetworkError(f"Could not reach GitHub Actions: {exc}") from exc
        if response.status_code == 422:
            raise ConfigurationError(
                "GitHub rejected the workflow inputs (check the workflow's input names)"
            )
        if response.status_code in {401, 403}:
            raise ConfigurationError(
                "GitHub rejected the token. It needs the 'actions:write' permission."
            )
        if response.status_code == 404:
            raise ConfigurationError(
                f"Workflow '{self.settings.github_workflow_file}' was not found on branch "
                f"'{payload['ref']}' in {repository}"
            )
        if response.status_code >= 400:
            raise NetworkError(
                f"GitHub returned HTTP {response.status_code}: {response.text[:300]}"
            )
        logger.info("Dispatched %s on %s@%s", self.settings.github_workflow_file, repository, payload["ref"])
        return {
            "repository": repository,
            "workflow": self.settings.github_workflow_file,
            "ref": payload["ref"],
            "inputs": clean,
            "status_code": response.status_code,
            "run_url": f"https://github.com/{repository}/actions",
        }

    async def latest_run(self) -> dict[str, Any]:
        repository = self.settings.github_repository
        url = f"/repos/{repository}/actions/workflows/{self.settings.github_workflow_file}/runs"
        try:
            response = await self._http().get(
                url, params={"per_page": 1}, headers=self._auth_headers()
            )
        except httpx.HTTPError as exc:
            raise NetworkError(f"Could not reach GitHub Actions: {exc}") from exc
        if response.status_code >= 400:
            raise NetworkError(f"GitHub returned HTTP {response.status_code}")
        runs = response.json().get("workflow_runs") or []
        if not runs:
            return {}
        run = runs[0]
        return {
            "id": run.get("id"),
            "status": run.get("status"),
            "conclusion": run.get("conclusion"),
            "url": run.get("html_url"),
            "created_at": run.get("created_at"),
        }
