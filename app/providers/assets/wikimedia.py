"""Wikimedia Commons asset provider.

Only freely licensed media from Wikimedia Commons is downloaded. The license,
author, and source URL are recorded for every asset. Content is never executed
and SVG/GIF files are rejected; only validated JPEG/PNG/WebP images are used.
"""

from __future__ import annotations

import hashlib
import io
import logging
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image, UnidentifiedImageError

from app.config import Settings
from app.providers.assets.base import BaseAssetProvider, _strip_html
from app.schemas import AssetManifest, AssetRecord
from app.utils.files import ensure_dir, utc_now_iso
from app.utils.retry import AssetError, NetworkError

logger = logging.getLogger(__name__)

ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_HOSTS = ("upload.wikimedia.org", "commons.wikimedia.org")
EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


class WikimediaAssetProvider(BaseAssetProvider):
    name = "wikimedia"

    async def discover(
        self, *, job_id: str, queries: list[dict[str, str]], destination: Path
    ) -> AssetManifest:
        ensure_dir(destination)
        manifest = AssetManifest(job_id=job_id, provider=self.name)
        seen_urls: set[str] = set()
        for item in queries[:30]:
            scene_id = item.get("scene_id", "scene")
            query = (item.get("query") or "").strip()
            if not query:
                continue
            try:
                candidates = await self._search(query)
            except Exception as exc:  # asset failures must not kill the job
                logger.warning("Asset search failed for %r: %s", query, exc)
                manifest.missing_queries.append(query)
                continue
            saved = False
            for candidate in candidates:
                url = candidate["url"]
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                try:
                    record = await self._download(
                        scene_id=scene_id,
                        query=query,
                        candidate=candidate,
                        destination=destination,
                    )
                except Exception as exc:
                    logger.warning("Asset download rejected for %r: %s", url, exc)
                    continue
                if record:
                    manifest.assets.append(record)
                    saved = True
                    break
            if not saved:
                manifest.missing_queries.append(query)
        logger.info(
            "Asset discovery added %s images (%s queries unmatched)",
            len(manifest.assets),
            len(manifest.missing_queries),
        )
        return manifest

    async def _search(self, query: str) -> list[dict]:
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"{query} filetype:bitmap",
            "gsrnamespace": 6,
            "gsrlimit": 4,
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": 1600,
            "format": "json",
            "formatversion": 2,
        }
        try:
            response = await self._http().get("https://commons.wikimedia.org/w/api.php", params=params)
        except httpx.HTTPError as exc:
            raise NetworkError(f"Wikimedia API request failed: {exc}") from exc
        if response.status_code >= 400:
            raise NetworkError(f"Wikimedia API HTTP {response.status_code}")
        pages = (response.json().get("query") or {}).get("pages") or []
        pages = sorted(pages, key=lambda page: page.get("index", 999))
        candidates: list[dict] = []
        for page in pages:
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = (info.get("mime") or "").lower()
            if mime not in ALLOWED_MIME:
                continue
            url = info.get("thumburl") or info.get("url")
            if not url:
                continue
            metadata = info.get("extmetadata") or {}
            license_name = _strip_html(
                (metadata.get("LicenseShortName") or {}).get("value", "Unknown"), 80
            )
            license_url = _strip_html(
                (metadata.get("LicenseUrl") or {}).get("value", ""), 300
            )
            author = _strip_html((metadata.get("Artist") or {}).get("value", "Unknown"), 160)
            candidates.append(
                {
                    "url": url,
                    "page_url": info.get("descriptionurl") or "",
                    "mime": mime,
                    "license": license_name or "Unknown",
                    "license_url": license_url,
                    "author": author or "Unknown",
                    "title": page.get("title", query),
                }
            )
        return candidates

    async def _download(
        self,
        *,
        scene_id: str,
        query: str,
        candidate: dict,
        destination: Path,
    ) -> AssetRecord | None:
        url = candidate["url"]
        host = urlparse(url).hostname or ""
        if not any(host == allowed or host.endswith("." + allowed) for allowed in ALLOWED_HOSTS):
            raise AssetError(f"Refusing non-Wikimedia asset host: {host}")
        max_bytes = self.settings.max_download_mb * 1024 * 1024
        buffer = bytearray()
        async with self._http().stream("GET", url) as response:
            if response.status_code >= 400:
                raise NetworkError(f"Asset HTTP {response.status_code}")
            content_type = (response.headers.get("content-type") or "").split(";")[0].lower()
            if content_type not in ALLOWED_MIME:
                raise AssetError(f"Rejected content-type: {content_type!r}")
            declared = int(response.headers.get("content-length") or 0)
            if declared and declared > max_bytes:
                raise AssetError(f"Asset exceeds {self.settings.max_download_mb} MB limit")
            async for chunk in response.aiter_bytes(64 * 1024):
                buffer.extend(chunk)
                if len(buffer) > max_bytes:
                    raise AssetError(f"Asset exceeded {self.settings.max_download_mb} MB while streaming")
        if len(buffer) < 2048:
            raise AssetError("Downloaded asset is too small to be a real image")
        try:
            with Image.open(io.BytesIO(buffer)) as image:
                image.load()
                width, height = image.size
                image_format = (image.format or "").upper()
        except (UnidentifiedImageError, OSError) as exc:
            raise AssetError(f"Downloaded file is not a valid image: {exc}") from exc
        if image_format not in EXTENSIONS:
            raise AssetError(f"Rejected image format: {image_format}")
        if width < 500 or height < 300:
            raise AssetError(f"Image too small: {width}x{height}")
        if width > 9000 or height > 9000:
            raise AssetError(f"Image dimensions too large: {width}x{height}")
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
        suffix = EXTENSIONS[image_format]
        path = destination / f"{scene_id}_{digest}{suffix}"
        path.write_bytes(bytes(buffer))
        return AssetRecord(
            id=f"asset_{digest}",
            scene_id=scene_id,
            query=query,
            source_url=candidate.get("page_url", ""),
            download_url=url,
            local_path=str(path),
            mime_type=candidate.get("mime", ""),
            license=candidate.get("license", "Unknown"),
            license_url=candidate.get("license_url", ""),
            author=candidate.get("author", "Unknown"),
            attribution=(
                f"{candidate.get('title', query)} - {candidate.get('author', 'Unknown')} - "
                f"{candidate.get('license', 'Unknown')} - {candidate.get('page_url', '')}"
            )[:500],
            width=width,
            height=height,
            bytes=len(buffer),
            retrieved_at=utc_now_iso(),
            ok=True,
        )
