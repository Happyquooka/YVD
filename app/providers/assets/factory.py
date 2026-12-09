"""Asset provider factory."""

from __future__ import annotations

from app.config import Settings
from app.providers.assets.base import BaseAssetProvider, NullAssetProvider
from app.providers.assets.wikimedia import WikimediaAssetProvider


def build_asset_provider(settings: Settings) -> BaseAssetProvider:
    if not settings.enable_assets:
        return NullAssetProvider(settings)
    return WikimediaAssetProvider(settings)
