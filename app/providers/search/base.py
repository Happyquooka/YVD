"""Search provider interface and free-first implementations."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

import httpx

from app.config import Settings
from app.schemas import Source
from app.utils.files import utc_now_iso
from app.utils.retry import ConfigurationError, NetworkError, QuotaError

logger = logging.getLogger(__name__)

USER_AGENT = "AIYouTubeStudio/1.0 (educational video research; GitHub Actions)"


class BaseSearchProvider(ABC):
    name = "base"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._client = client

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.settings.search_timeout_seconds,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @abstractmethod
    async def search(
        self, query: str, *, max_results: int, language: str = "en"
    ) -> list[Source]:
        raise NotImplementedError


class NullSearchProvider(BaseSearchProvider):
    name = "none"

    async def search(self, query: str, *, max_results: int, language: str = "en") -> list[Source]:
        logger.warning("Search provider is disabled; research will be unsourced")
        return []


class WikipediaSearchProvider(BaseSearchProvider):
    """Keyless MediaWiki search.

    Wikipedia text is CC BY-SA. It is useful for definitions and overviews but
    should not be treated as the only source for numerical claims.
    """

    name = "wikipedia"

    async def search(
        self, query: str, *, max_results: int, language: str = "en"
    ) -> list[Source]:
        lang = (language or "en").split("-")[0].lower()
        if len(lang) != 2:
            lang = "en"
        endpoint = f"https://{lang}.wikipedia.org/w/api.php"
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": query[:300],
            "gsrlimit": max(1, min(max_results, 10)),
            "gsrnamespace": 0,
            "prop": "extracts|info",
            "exintro": 1,
            "explaintext": 1,
            "exlimit": "max",
            "inprop": "url",
            "format": "json",
            "formatversion": 2,
            "origin": "*",
        }
        try:
            response = await self._http().get(endpoint, params=params)
        except httpx.TimeoutException as exc:
            raise NetworkError(f"Wikipedia search timed out: {exc}", stage="research") from exc
        except httpx.HTTPError as exc:
            raise NetworkError(f"Wikipedia search failed: {exc}", stage="research") from exc
        if response.status_code == 429:
            raise QuotaError("Wikipedia rate limit reached (HTTP 429)", stage="research")
        if response.status_code >= 500:
            raise NetworkError(
                f"Wikipedia server error HTTP {response.status_code}", stage="research"
            )
        if response.status_code >= 400:
            raise NetworkError(
                f"Wikipedia request rejected HTTP {response.status_code}", stage="research"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise NetworkError("Wikipedia returned non-JSON data", stage="research") from exc
        pages = (payload.get("query") or {}).get("pages") or []
        pages = sorted(pages, key=lambda page: page.get("index", 999))
        sources: list[Source] = []
        for index, page in enumerate(pages, start=1):
            title = page.get("title") or f"Source {index}"
            url = page.get("fullurl") or f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}"
            extract = (page.get("extract") or "").strip()
            if not extract:
                continue
            sources.append(
                Source(
                    id=f"src_{index:02d}",
                    title=title[:200],
                    url=url,
                    snippet=extract[:800],
                    provider=self.name,
                    retrieved_at=utc_now_iso(),
                    author="Wikipedia contributors",
                    license="CC BY-SA 4.0",
                    license_url="https://creativecommons.org/licenses/by-sa/4.0/",
                )
            )
        logger.info("Wikipedia returned %s sources for %r", len(sources), query)
        return sources


class TavilySearchProvider(BaseSearchProvider):
    """Optional Tavily adapter (free tier key). Never used without a key."""

    name = "tavily"

    async def search(
        self, query: str, *, max_results: int, language: str = "en"
    ) -> list[Source]:
        if not self.settings.search_api_key:
            raise ConfigurationError("SEARCH_API_KEY is required for Tavily", stage="research")
        payload = {
            "api_key": self.settings.search_api_key,
            "query": query[:400],
            "max_results": max(1, min(max_results, 10)),
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        try:
            response = await self._http().post("https://api.tavily.com/search", json=payload)
        except httpx.TimeoutException as exc:
            raise NetworkError(f"Tavily search timed out: {exc}", stage="research") from exc
        except httpx.HTTPError as exc:
            raise NetworkError(f"Tavily search failed: {exc}", stage="research") from exc
        if response.status_code in {401, 403}:
            raise ConfigurationError("Tavily rejected the API key", stage="research")
        if response.status_code == 429:
            raise QuotaError("Tavily free-tier quota/rate limit reached", stage="research")
        if response.status_code >= 400:
            raise NetworkError(f"Tavily HTTP {response.status_code}", stage="research")
        results = response.json().get("results") or []
        sources: list[Source] = []
        for index, item in enumerate(results[:max_results], start=1):
            url = item.get("url") or ""
            if not url:
                continue
            sources.append(
                Source(
                    id=f"src_{index:02d}",
                    title=(item.get("title") or f"Source {index}")[:200],
                    url=url,
                    snippet=(item.get("content") or "")[:800],
                    provider=self.name,
                    retrieved_at=utc_now_iso(),
                    license="Unknown - review the source's terms before reuse",
                )
            )
        logger.info("Tavily returned %s sources", len(sources))
        return sources
