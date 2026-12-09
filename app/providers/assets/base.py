"""Asset discovery interface.

Assets are optional. A provider outage removes external imagery, while the
Manim renderer still creates visuals from the validated scene primitives.
"""

from __future__ import annotations

import html
import logging
import re
from abc import ABC, abstractmethod
from pathlib import Path

import httpx

from app.config import Settings
from app.schemas import AssetManifest

logger = logging.getLogger(__name__)

USER_AGENT = "AIYouTubeStudio/1.0 (educational video production; GitHub Actions)"


def _strip_html(value: str, limit: int = 200) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return text[:limit]


class BaseAssetProvider(ABC):
    name = "base"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._client = client

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.settings.request_timeout_seconds,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @abstractmethod
    async def discover(
        self, *, job_id: str, queries: list[dict[str, str]], destination: Path
    ) -> AssetManifest:
        raise NotImplementedError


class NullAssetProvider(BaseAssetProvider):
    name = "none"

    async def discover(
        self, *, job_id: str, queries: list[dict[str, str]], destination: Path
    ) -> AssetManifest:
        return AssetManifest(
            job_id=job_id,
            provider=self.name,
            assets=[],
            missing_queries=[q.get("query", "") for q in queries],
        )
