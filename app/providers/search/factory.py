"""Search provider factory with graceful degradation."""

from __future__ import annotations

import logging

from app.config import Settings
from app.providers.search.base import (
    BaseSearchProvider,
    NullSearchProvider,
    TavilySearchProvider,
    WikipediaSearchProvider,
)

logger = logging.getLogger(__name__)


def build_search_provider(settings: Settings) -> BaseSearchProvider:
    if settings.search_provider == "none":
        return NullSearchProvider(settings)
    if settings.search_provider == "tavily":
        if not settings.search_api_key:
            logger.warning(
                "SEARCH_PROVIDER=tavily without SEARCH_API_KEY; using keyless Wikipedia instead"
            )
            return WikipediaSearchProvider(settings)
        return TavilySearchProvider(settings)
    return WikipediaSearchProvider(settings)
