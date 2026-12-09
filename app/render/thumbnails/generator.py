"""Professional thumbnail composition with Pillow."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from app.render.templates.theme import Theme, hex_rgb
from app.utils.retry import RenderError

logger = logging.getLogger(__name__)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        width = draw.textbbox((0, 0), candidate, font=font)[2]
        if current and width > max_width:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines


def _fit_font(draw, text, theme, start, max_width, max_lines, bold=True, min_size=20):
    size = start
    while size > min_size:
        font = theme.font(size, bold=bold)
        lines = _wrap(draw, text, font, max_width)
        if len(lines) <= max_lines and all(
            draw.textbbox((0, 0), line, font=font)[2] <= max_width for line in lines
        ):
            return font, lines
        size -= 3
    font = theme.font(min_size, bold=bold)
    return font, _wrap(draw, text, font, max_width)[:max_lines]


def _gradient_background(width: int, height: int, top: str, bottom: str) -> Image.Image:
    image = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(image)
    top_rgb, bottom_rgb = hex_rgb(top), hex_rgb(bottom)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(int(top_rgb[i] + (bottom_rgb[i] - top_rgb[i]) * ratio) for i in range(3))
        draw.line([(0, y), (width, y)], fill=color)
    return image


def generate_thumbnail(
    *,
    background: Path | None,
    title: str,
    subtitle: str,
    output: Path,
    width: int,
    height: int,
    theme: Theme,
    brand: str | None = None,
) -> Path:
    if background and background.exists():
        try:
            with Image.open(background) as source:
                image = ImageOps.fit(
                    source.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS
                )
        except Exception as exc:
            logger.warning("Thumbnail background unusable (%s); using gradient", exc)
            image = _gradient_background(
                width, height, theme.background_top, theme.background_bottom
            )
    else:
        image = _gradient_background(width, height, theme.background_top, theme.background_bottom)
    image = image.filter(ImageFilter.GaussianBlur(radius=max(1, width // 500)))
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for x in range(width):
        ratio = x / max(1, width - 1)
        alpha = int(210 * (1 - ratio) ** 0.7)
        draw.line([(x, 0), (x, height)], fill=(3, 6, 18, alpha))
    draw.rectangle([(0, int(height * 0.55)), (width, height)], fill=(3, 6, 18, 110))
    image = Image.alpha_composite(image.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(image)

    margin = int(width * (0.055 if width > height else 0.075))
    accent = theme.rgb("accent")
    accent_secondary = theme.rgb("accent_secondary")
    draw.rectangle([margin, margin, margin + max(6, width // 110), margin + int(height * 0.11)], fill=accent)
    kicker_size = max(18, int(width * 0.022))
    kicker_font = theme.font(kicker_size, bold=True)
    draw.text(
        (margin + max(18, width // 60), margin + int(height * 0.01)),
        "EVIDENCE-FIRST EXPLAINER",
        font=kicker_font,
        fill=accent,
    )

    max_width = width - 2 * margin
    title_size = int(width * (0.075 if width >= height else 0.095))
    title_font, lines = _fit_font(
        draw, title, theme, title_size, max_width, 3 if width >= height else 4, bold=True
    )
    line_height = int(title_font.size * 1.12)
    block_height = line_height * len(lines)
    y = int(height * 0.60) - block_height // 2 if width >= height else int(height * 0.62)
    for line in lines:
        draw.text((margin + 2, y + 3), line, font=title_font, fill=(0, 0, 0), stroke_width=2, stroke_fill=(0, 0, 0))
        draw.text((margin, y), line, font=title_font, fill=theme.rgb("text_primary"))
        y += line_height
    subtitle_size = max(20, int(width * (0.024 if width >= height else 0.030)))
    sub_font = theme.font(subtitle_size)
    subtitle_lines = _wrap(draw, subtitle, sub_font, max_width)[:2]
    y += 12
    for line in subtitle_lines:
        draw.text((margin, y), line, font=sub_font, fill=theme.rgb("text_secondary"))
        y += int(subtitle_size * 1.3)

    bar_height = max(4, height // 160)
    draw.rectangle([0, height - bar_height, width, height], fill=accent)
    draw.rectangle(
        [int(width * 0.72), height - bar_height, width, height], fill=accent_secondary
    )
    footer_font = theme.font(max(16, int(width * 0.016)))
    draw.text(
        (margin, height - int(height * 0.055)),
        (brand or theme.brand)[:80],
        font=footer_font,
        fill=theme.rgb("text_secondary"),
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        image.convert("RGB").save(output, format="JPEG", quality=92, optimize=True)
    except OSError as exc:
        raise RenderError(f"Could not write thumbnail {output}: {exc}") from exc
    return output
