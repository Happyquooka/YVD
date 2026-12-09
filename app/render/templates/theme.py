"""Reusable visual theme loaded from JSON."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from PIL import ImageFont

from app.utils.files import find_font

logger = logging.getLogger(__name__)

_FALLBACK = {
    "name": "Default",
    "background_top": "#0B1020",
    "background_bottom": "#111B36",
    "surface": "#16213E",
    "surface_alt": "#1E2A4A",
    "text_primary": "#F5F7FF",
    "text_secondary": "#AEB9D6",
    "accent": "#4CC9F0",
    "accent_secondary": "#F72585",
    "success": "#4ADE80",
    "warning": "#FBBF24",
    "danger": "#F87171",
    "font_regular": "DejaVuSans.ttf",
    "font_bold": "DejaVuSans-Bold.ttf",
    "font_mono": "DejaVuSansMono.ttf",
    "title_ratio": 0.072,
    "heading_ratio": 0.052,
    "body_ratio": 0.034,
    "caption_ratio": 0.022,
    "margin_ratio": 0.065,
    "corner_radius": 28,
    "transition": "fade",
    "transition_seconds": 0.35,
    "brand": "AI YouTube Studio",
    "grid_opacity": 18,
    "vignette_opacity": 80,
}


def hex_rgb(value: str) -> tuple[int, int, int]:
    value = (value or "#FFFFFF").lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    try:
        return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return (255, 255, 255)


@dataclass
class Theme:
    name: str = "Default"
    background_top: str = "#0B1020"
    background_bottom: str = "#111B36"
    surface: str = "#16213E"
    surface_alt: str = "#1E2A4A"
    text_primary: str = "#F5F7FF"
    text_secondary: str = "#AEB9D6"
    accent: str = "#4CC9F0"
    accent_secondary: str = "#F72585"
    success: str = "#4ADE80"
    warning: str = "#FBBF24"
    danger: str = "#F87171"
    font_regular: str = "DejaVuSans.ttf"
    font_bold: str = "DejaVuSans-Bold.ttf"
    font_mono: str = "DejaVuSansMono.ttf"
    title_ratio: float = 0.072
    heading_ratio: float = 0.052
    body_ratio: float = 0.034
    caption_ratio: float = 0.022
    margin_ratio: float = 0.065
    corner_radius: int = 28
    transition: str = "fade"
    transition_seconds: float = 0.35
    brand: str = "AI YouTube Studio"
    grid_opacity: int = 18
    vignette_opacity: int = 80
    _font_cache: dict = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, path: Path) -> "Theme":
        data = dict(_FALLBACK)
        if path.exists():
            try:
                data.update(json.loads(path.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Theme file could not be read (%s); using defaults", exc)
        else:
            logger.warning("Theme file %s not found; using defaults", path)
        known = {field.name for field in cls.__dataclass_fields__.values() if not field.name.startswith("_")}
        return cls(**{key: value for key, value in data.items() if key in known})

    def rgb(self, name: str) -> tuple[int, int, int]:
        return hex_rgb(getattr(self, name, "#FFFFFF"))

    def font(self, size: int, *, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
        size = max(8, int(size))
        key = (size, bold, mono)
        if key in self._font_cache:
            return self._font_cache[key]
        filename = self.font_mono if mono else (self.font_bold if bold else self.font_regular)
        path = find_font(filename) or find_font("DejaVuSans.ttf")
        try:
            font = ImageFont.truetype(path, size) if path else ImageFont.load_default(size=size)
        except OSError:  # pragma: no cover - broken font install
            font = ImageFont.load_default(size=size)
        self._font_cache[key] = font
        return font
