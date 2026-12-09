"""Programmatic motion-graphics renderer.

Frames are drawn with Pillow (animated gradients, typography, charts, pan/zoom
imagery) and streamed directly into FFmpeg. This renderer is deterministic, has
no external service dependency, and is used whenever Manim is unavailable or a
scene does not require mathematical animation.
"""

from __future__ import annotations

import logging
import math
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from app.render.templates.theme import Theme
from app.render.templates.spec import SceneRenderRequest
from app.utils.retry import RenderError, ValidationError

logger = logging.getLogger(__name__)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _smoothstep(value: float) -> float:
    value = _clamp(value)
    return value * value * (3 - 2 * value)


def _blend(fg: tuple[int, int, int], bg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    alpha = _clamp(alpha)
    return tuple(int(bg[i] + (fg[i] - bg[i]) * alpha) for i in range(3))  # type: ignore[return-value]


def _wrap(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int = 6,
) -> list[str]:
    words = (text or "").split()
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(" ".join(current))
            current = [word]
            if len(lines) >= max_lines:
                break
        else:
            current.append(word)
    if current and len(lines) < max_lines:
        lines.append(" ".join(current))
    if len(lines) == max_lines and words:
        overflow = " ".join(lines[-1].split()[:-1])
        if overflow:
            lines[-1] = overflow + " \u2026"
    return lines or [""]


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    theme: Theme,
    start_size: int,
    max_width: int,
    max_lines: int,
    *,
    min_size: int = 22,
    bold: bool = True,
    mono: bool = False,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    size = max(min_size, int(start_size))
    while size > min_size:
        font = theme.font(size, bold=bold, mono=mono)
        lines = _wrap(draw, text, font, max_width, max_lines)
        widths_ok = all(draw.textbbox((0, 0), line, font=font)[2] <= max_width for line in lines)
        if widths_ok and len(lines) <= max_lines:
            return font, lines
        size = int(size * 0.92)
    font = theme.font(min_size, bold=bold, mono=mono)
    return font, _wrap(draw, text, font, max_width, max_lines)


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255
    )
    return mask


class _ScenePainter:
    def __init__(self, request: SceneRenderRequest) -> None:
        self.request = request
        self.theme = request.theme
        self.width = request.width
        self.height = request.height
        self.portrait = request.aspect == "portrait"
        self.margin = int(self.width * (0.058 if not self.portrait else 0.075))
        self._draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        self.background = self._make_background()
        self.blobs = self._make_blobs()
        self.title_text, self.subtitle_text, self.body = self._extract_content()
        self.title_font, self.title_lines = _fit_font(
            self._draw,
            self.title_text,
            self.theme,
            int(self.width * (0.082 if self.portrait else 0.060)),
            self.width - 2 * self.margin,
            3,
            min_size=30,
        )
        self.asset = None
        self.body_font, self.bullets = self._prepare_bullets()
        self.asset = self._prepare_asset()
        self.footer_font = self.theme.font(max(14, int(self.width * 0.014)), bold=True)
        self.kicker_font = self.theme.font(max(16, int(self.width * 0.017)), bold=True)
        self.caption_font = self.theme.font(max(15, int(self.width * 0.015)))

    # -- preparation ---------------------------------------------------
    def _make_background(self) -> Image.Image:
        top = self.theme.rgb("background_top")
        bottom = self.theme.rgb("background_bottom")
        image = Image.new("RGB", (self.width, self.height), top)
        draw = ImageDraw.Draw(image)
        for y in range(self.height):
            ratio = y / max(1, self.height - 1)
            draw.line([(0, y), (self.width, y)], fill=_blend(bottom, top, ratio))
        grid = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(grid)
        step = max(60, self.width // 20)
        alpha = max(6, self.theme.grid_opacity)
        for x in range(0, self.width, step):
            gdraw.line([(x, 0), (x, self.height)], fill=(255, 255, 255, alpha))
        for y in range(0, self.height, step):
            gdraw.line([(0, y), (self.width, y)], fill=(255, 255, 255, alpha))
        image = Image.alpha_composite(image.convert("RGBA"), grid)
        # Legibility gradients at the top and bottom.
        shade = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shade)
        for y in range(int(self.height * 0.22)):
            sdraw.line(
                [(0, y), (self.width, y)],
                fill=(2, 5, 16, int(55 * (1 - y / (self.height * 0.22)))),
            )
        for y in range(int(self.height * 0.72), self.height):
            ratio = (y - self.height * 0.72) / (self.height * 0.28)
            sdraw.line(
                [(0, y), (self.width, y)], fill=(2, 5, 16, int(90 * ratio))
            )
        return Image.alpha_composite(image, shade)

    def _make_blobs(self) -> list[tuple[Image.Image, float, float, float, float]]:
        blobs = []
        colors = [self.theme.rgb("accent"), self.theme.rgb("accent_secondary")]
        for index, color in enumerate(colors):
            size = int(self.width * (0.55 if self.portrait else 0.42))
            base = Image.radial_gradient("L").resize((size, size), Image.Resampling.BILINEAR)
            alpha = ImageOps.invert(base).point(lambda value: int(value * 0.22))
            blob = Image.new("RGBA", (size, size), (*color, 0))
            blob.putalpha(alpha)
            blobs.append(
                (
                    blob,
                    self.width * (0.18 if index == 0 else 0.82),
                    self.height * (0.24 if index == 0 else 0.72),
                    0.5 + index * 0.8,
                    float(size),
                )
            )
        return blobs

    def _extract_content(self) -> tuple[str, str, list]:
        title = ""
        subtitle = ""
        body = []
        for primitive in self.request.primitives:
            if primitive.type == "title" and not title:
                title = primitive.text or ""
            elif primitive.type == "text" and self.request.is_bookend and not subtitle:
                subtitle = primitive.text or ""
            else:
                body.append(primitive)
        if not title:
            title = self.request.title_override or " ".join(self.request.narration.split()[:9])
        return title.strip() or "Video", subtitle.strip(), body

    def _content_width(self) -> int:
        if not self.portrait and self.asset is not None:
            return int(self.width * 0.40)
        return self.width - 2 * self.margin

    def _prepare_bullets(self) -> tuple[ImageFont.FreeTypeFont, list[list[str]]]:
        items: list[str] = []
        for primitive in self.body:
            if primitive.type == "bullets":
                items.extend(primitive.items)
            elif primitive.type in {"quote", "stat"} and primitive.text:
                items.append(primitive.text)
            if len(items) >= 3:
                break
        items = items[:3]
        available = self._content_width()
        base_size = int(self.width * (0.040 if self.portrait else 0.0245))
        size = base_size
        while size >= 20:
            font = self.theme.font(size)
            wrapped = [_wrap(self._draw, item, font, available - int(self.width * 0.03), 2) for item in items]
            line_count = sum(len(lines) for lines in wrapped)
            if line_count <= 7:
                return font, wrapped
            size = int(size * 0.92)
        font = self.theme.font(20)
        return font, [_wrap(self._draw, item, font, available, 2) for item in items]

    def _prepare_asset(self) -> Image.Image | None:
        if not self.request.asset_path or not self.request.asset_path.exists():
            return None
        try:
            with Image.open(self.request.asset_path) as source:
                image = source.convert("RGB")
                box = self._asset_box()
                overscan = 1.25
                target = (int(box[2] * overscan), int(box[3] * overscan))
                cover = ImageOps.fit(image, target, method=Image.Resampling.LANCZOS)
                return cover
        except Exception as exc:
            logger.warning("Skipping unusable asset %s: %s", self.request.asset_path, exc)
            return None

    def _asset_box(self) -> tuple[int, int, int, int]:
        if self.portrait:
            box_width = int(self.width * 0.86)
            box_height = int(self.height * 0.25)
            return (int((self.width - box_width) / 2), int(self.height * 0.30), box_width, box_height)
        box_width = int(self.width * 0.40)
        box_height = int(self.height * 0.56)
        return (int(self.width * 0.54), int(self.height * 0.23), box_width, box_height)

    # -- drawing -------------------------------------------------------
    def draw(self, frame_index: int, frame_count: int) -> Image.Image:
        progress = _clamp(frame_index / max(1, frame_count - 1))
        t = progress * self.request.duration
        base = self.background.copy()
        for blob, base_x, base_y, phase, size in self.blobs:
            offset_x = math.sin(t * 0.35 + phase) * self.width * 0.035
            offset_y = math.cos(t * 0.28 + phase) * self.height * 0.028
            x = int(base_x + offset_x - size / 2)
            y = int(base_y + offset_y - size / 2)
            base.alpha_composite(blob, (x, y))
        overlay = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        self._draw_chrome(draw, progress)
        if self.request.is_bookend:
            self._draw_bookend(draw, progress)
        else:
            self._draw_title(draw, progress)
            if self.asset is not None:
                self._draw_asset(base, progress)
            self._draw_body(draw, progress)
        base = Image.alpha_composite(base, overlay)
        if self.request.fade and self.request.duration > 0.8:
            fade_in = _smoothstep(min(1.0, t / 0.28))
            fade_out = _smoothstep(min(1.0, (self.request.duration - t) / 0.30))
            alpha = min(fade_in, fade_out)
            if alpha < 0.999:
                black = Image.new("RGBA", base.size, (0, 0, 0, int(255 * (1 - alpha))))
                base = Image.alpha_composite(base, black)
        return base.convert("RGB")

    def _draw_chrome(self, draw: ImageDraw.ImageDraw, progress: float) -> None:
        accent = self.theme.rgb("accent")
        margin = self.margin
        draw.rectangle(
            [margin, int(self.height * 0.075), margin + max(5, self.width // 200), int(self.height * 0.075) + int(self.height * 0.055)],
            fill=(*accent, 255),
        )
        label = (
            f"SCENE {self.request.index:02d} / {self.request.total:02d}"
            if self.request.total
            else self.request.visual_type.upper()
        )
        draw.text(
            (margin + max(14, self.width // 90), int(self.height * 0.077)),
            f"{label}   \u00b7   {self.request.visual_type.upper()}",
            font=self.kicker_font,
            fill=(*self.theme.rgb("text_secondary"), 235),
        )
        brand = self.theme.brand[:48]
        brand_width = draw.textbbox((0, 0), brand, font=self.footer_font)[2]
        draw.text(
            (self.width - margin - brand_width, int(self.height * 0.077)),
            brand,
            font=self.footer_font,
            fill=(*self.theme.rgb("text_secondary"), 180),
        )
        bar_y = self.height - int(self.height * 0.045)
        draw.rectangle(
            [margin, bar_y, self.width - margin, bar_y + max(3, self.height // 300)],
            fill=(*self.theme.rgb("surface_alt"), 180),
        )
        draw.rectangle(
            [margin, bar_y, margin + int((self.width - 2 * margin) * progress), bar_y + max(3, self.height // 300)],
            fill=(*accent, 255),
        )

    def _text_fill(self, alpha: float) -> tuple[int, int, int, int]:
        return (*self.theme.rgb("text_primary"), int(255 * _clamp(alpha)))

    def _draw_title(self, draw: ImageDraw.ImageDraw, progress: float) -> None:
        alpha = _smoothstep(min(1.0, progress / 0.16))
        y = int(self.height * (0.135 if not self.portrait else 0.145))
        line_height = int(self.title_font.size * 1.08)
        for line in self.title_lines:
            draw.text(
                (self.margin, y),
                line,
                font=self.title_font,
                fill=self._text_fill(alpha),
            )
            y += line_height
        underline_y = y + int(self.height * 0.012)
        draw.rectangle(
            [self.margin, underline_y, self.margin + int(self.width * 0.10), underline_y + max(4, self.height // 240)],
            fill=(*self.theme.rgb("accent_secondary"), int(255 * alpha)),
        )

    def _draw_bookend(self, draw: ImageDraw.ImageDraw, progress: float) -> None:
        alpha = _smoothstep(min(1.0, progress / 0.20))
        center_x = self.width // 2
        y = int(self.height * 0.34)
        line_height = int(self.title_font.size * 1.1)
        for line in self.title_lines:
            width = draw.textbbox((0, 0), line, font=self.title_font)[2]
            draw.text((center_x - width // 2, y), line, font=self.title_font, fill=self._text_fill(alpha))
            y += line_height
        accent = self.theme.rgb("accent")
        draw.rectangle(
            [center_x - int(self.width * 0.07), y + 10, center_x + int(self.width * 0.07), y + 10 + max(4, self.height // 240)],
            fill=(*accent, int(255 * alpha)),
        )
        if self.subtitle_text:
            font, lines = _fit_font(
                draw,
                self.subtitle_text,
                self.theme,
                int(self.width * 0.028),
                int(self.width * 0.74),
                2,
                min_size=18,
                bold=False,
            )
            y += int(self.height * 0.055)
            for line in lines:
                width = draw.textbbox((0, 0), line, font=font)[2]
                draw.text((center_x - width // 2, y), line, font=font, fill=(*self.theme.rgb("text_secondary"), int(220 * alpha)))
                y += int(font.size * 1.3)
        if self.request.is_bookend and self.request.scene_id == "title":
            badge = "RESEARCH  \u00b7  SCRIPT  \u00b7  NARRATION  \u00b7  MOTION"
            width = draw.textbbox((0, 0), badge, font=self.caption_font)[2]
            draw.text(
                (center_x - width // 2, int(self.height * 0.78)),
                badge,
                font=self.caption_font,
                fill=(*self.theme.rgb("accent"), int(200 * alpha)),
            )

    def _draw_asset(self, base: Image.Image, progress: float) -> None:
        assert self.asset is not None
        x, y, box_w, box_h = self._asset_box()
        overscan_w, overscan_h = self.asset.size
        available_w = overscan_w - box_w
        available_h = overscan_h - box_h
        if self.request.motion == "pan_left":
            offset_x = int(available_w * progress)
            offset_y = available_h // 2
        elif self.request.motion == "pan_right":
            offset_x = int(available_w * (1 - progress))
            offset_y = available_h // 2
        elif self.request.motion == "zoom_out":
            offset_x = available_w // 2
            offset_y = available_h // 2
        else:
            offset_x = available_w // 2
            offset_y = available_h // 2
        zoom = 1.0 + (0.10 * progress if self.request.motion == "zoom_in" else -0.06 * progress if self.request.motion == "zoom_out" else 0.0)
        crop_w = max(32, int(box_w / zoom))
        crop_h = max(32, int(box_h / zoom))
        crop_w = min(crop_w, overscan_w)
        crop_h = min(crop_h, overscan_h)
        crop_x = max(0, min(overscan_w - crop_w, offset_x + (box_w - crop_w) // 2))
        crop_y = max(0, min(overscan_h - crop_h, offset_y + (box_h - crop_h) // 2))
        crop = self.asset.crop((crop_x, crop_y, crop_x + crop_w, crop_y + crop_h)).resize(
            (box_w, box_h), Image.Resampling.LANCZOS
        )
        radius = max(10, int(self.width * 0.018))
        mask = _rounded_mask((box_w, box_h), radius)
        shadow = Image.new("RGBA", (box_w + 40, box_h + 40), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            [20, 24, box_w + 16, box_h + 20], radius=radius, fill=(0, 0, 0, 160)
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(18))
        base.alpha_composite(shadow, (x - 20, y - 20))
        base.paste(crop, (x, y), mask)
        draw = ImageDraw.Draw(base)
        draw.rounded_rectangle(
            [x, y, x + box_w, y + box_h],
            radius=radius,
            outline=(*self.theme.rgb("accent"), 120),
            width=max(2, self.width // 600),
        )

    def _draw_body(self, draw: ImageDraw.ImageDraw, progress: float) -> None:
        if not self.body:
            return
        content_x = self.margin
        content_y = int(self.height * (0.60 if self.portrait else 0.44))
        content_w = self._content_width()
        content_h = int(self.height * (0.28 if self.portrait else 0.36))
        chart = next((p for p in self.body if p.type in {"bar_chart", "line_chart"}), None)
        equation = next((p for p in self.body if p.type == "equation"), None)
        stat = next((p for p in self.body if p.type == "stat"), None)
        quote = next((p for p in self.body if p.type == "quote"), None)
        if chart:
            self._draw_chart(draw, chart, progress, content_x, content_y, content_w, content_h)
            return
        if equation:
            self._draw_text_panel(
                draw, equation.equation or "", progress, content_x, content_y, content_w, content_h, mono=True
            )
            return
        if stat:
            alpha = _smoothstep(min(1.0, max(0.0, (progress - 0.10) / 0.15)))
            text = stat.text or "\u2014"
            font = self.theme.font(min(int(content_w * 0.20), int(self.width * 0.17)), bold=True)
            draw.text(
                (content_x, content_y),
                text,
                font=font,
                fill=(*self.theme.rgb("accent"), int(255 * alpha)),
            )
            if stat.emphasis:
                caption = self.theme.font(max(18, int(self.width * 0.020)))
                draw.text(
                    (content_x, content_y + int(font.size * 1.1)),
                    stat.emphasis,
                    font=caption,
                    fill=(*self.theme.rgb("text_secondary"), int(230 * alpha)),
                )
            return
        bullet_start = content_y
        if quote:
            quote_alpha = _smoothstep(min(1.0, max(0.0, progress / 0.2)))
            mark_font = self.theme.font(int(content_w * 0.14), bold=True)
            draw.text(
                (content_x, bullet_start - int(self.height * 0.035)),
                "\u201c",
                font=mark_font,
                fill=(*self.theme.rgb("accent"), int(200 * quote_alpha)),
            )
            bullet_start += int(self.height * 0.035)
        y = bullet_start
        line_gap = int(self.body_font.size * 0.42)
        accent = self.theme.rgb("accent")
        for index, lines in enumerate(self.bullets[:4]):
            start = 0.12 + index * 0.085
            alpha = _smoothstep(min(1.0, max(0.0, (progress - start) / 0.075)))
            if alpha <= 0:
                continue
            bullet_x = content_x + int(self.width * 0.004)
            dot_y = y + int(self.body_font.size * 0.52)
            draw.ellipse(
                [bullet_x, dot_y - 5, bullet_x + 10, dot_y + 5],
                fill=(*accent, int(255 * alpha)),
            )
            text_x = content_x + int(self.width * 0.024)
            for line in lines:
                draw.text(
                    (text_x, y),
                    line,
                    font=self.body_font,
                    fill=(*self.theme.rgb("text_primary"), int(245 * alpha)),
                )
                y += int(self.body_font.size * 1.28)
            y += line_gap
        if self.request.narration:
            caption = " ".join(self.request.narration.split()[:16])
            width = content_w
            lines = _wrap(draw, caption, self.caption_font, width, 2)
            caption_y = self.height - int(self.height * 0.095)
            for line in lines:
                draw.text(
                    (content_x, caption_y),
                    line,
                    font=self.caption_font,
                    fill=(*self.theme.rgb("text_secondary"), 150),
                )
                caption_y += int(self.caption_font.size * 1.3)

    def _draw_text_panel(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        progress: float,
        x: int,
        y: int,
        width: int,
        height: int,
        *,
        mono: bool = False,
    ) -> None:
        alpha = _smoothstep(min(1.0, progress / 0.22))
        panel = [x, y, x + width, y + height]
        draw.rounded_rectangle(
            panel,
            radius=max(10, int(self.width * 0.012)),
            fill=(*self.theme.rgb("surface"), int(120 * alpha)),
            outline=(*self.theme.rgb("accent"), int(90 * alpha)),
            width=max(2, self.width // 700),
        )
        font, lines = _fit_font(
            draw,
            text,
            self.theme,
            int(width * 0.09),
            width - int(width * 0.08),
            4,
            min_size=20,
            bold=True,
            mono=mono,
        )
        total_height = len(lines) * int(font.size * 1.18)
        cursor = y + (height - total_height) // 2
        for line in lines:
            line_width = draw.textbbox((0, 0), line, font=font)[2]
            draw.text(
                (x + (width - line_width) // 2, cursor),
                line,
                font=font,
                fill=(*self.theme.rgb("text_primary"), int(245 * alpha)),
            )
            cursor += int(font.size * 1.18)

    def _draw_chart(
        self,
        draw: ImageDraw.ImageDraw,
        primitive,
        progress: float,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> None:
        values = primitive.values[:8]
        if not values:
            return
        labels = primitive.labels or [f"{index + 1}" for index in range(len(values))]
        animation = _smoothstep(min(1.0, max(0.0, (progress - 0.10) / 0.55)))
        chart_left = x + int(width * 0.02)
        chart_right = x + width
        chart_top = y + int(height * 0.06)
        chart_bottom = y + int(height * 0.80)
        axis = (*self.theme.rgb("text_secondary"), 120)
        draw.line([(chart_left, chart_bottom), (chart_right, chart_bottom)], fill=axis, width=2)
        draw.line([(chart_left, chart_top), (chart_left, chart_bottom)], fill=axis, width=2)
        max_value = max(values) or 1.0
        count = len(values)
        slot = (chart_right - chart_left) / count
        label_font = self.theme.font(max(14, int(self.width * 0.014)))
        value_font = self.theme.font(max(14, int(self.width * 0.015)), bold=True)
        if primitive.type == "bar_chart":
            bar_width = int(slot * 0.52)
            for index, value in enumerate(values):
                bar_height = int((chart_bottom - chart_top) * (value / max_value) * animation)
                left = int(chart_left + slot * index + (slot - bar_width) / 2)
                top = chart_bottom - bar_height
                color = self.theme.rgb("accent") if index % 2 == 0 else self.theme.rgb("accent_secondary")
                draw.rounded_rectangle(
                    [left, top, left + bar_width, chart_bottom],
                    radius=max(2, bar_width // 8),
                    fill=(*color, 220),
                )
                label = labels[index][:12]
                label_width = draw.textbbox((0, 0), label, font=label_font)[2]
                draw.text(
                    (left + (bar_width - label_width) // 2, chart_bottom + 8),
                    label,
                    font=label_font,
                    fill=(*self.theme.rgb("text_secondary"), 230),
                )
                value_text = f"{value:g}"
                value_width = draw.textbbox((0, 0), value_text, font=value_font)[2]
                draw.text(
                    (left + (bar_width - value_width) // 2, max(chart_top, top - 22)),
                    value_text,
                    font=value_font,
                    fill=(*self.theme.rgb("text_primary"), 230),
                )
        else:
            points = []
            for index, value in enumerate(values):
                px = chart_left + slot * index + slot / 2
                py = chart_bottom - (chart_bottom - chart_top) * (value / max_value) * animation
                points.append((px, py))
            if len(points) > 1:
                draw.line(points, fill=(*self.theme.rgb("accent"), 230), width=max(3, self.width // 450), joint="curve")
            for index, (px, py) in enumerate(points):
                draw.ellipse(
                    [px - 5, py - 5, px + 5, py + 5],
                    fill=(*self.theme.rgb("accent_secondary"), 240),
                )
                label = labels[index][:12]
                label_width = draw.textbbox((0, 0), label, font=label_font)[2]
                draw.text(
                    (px - label_width // 2, chart_bottom + 8),
                    label,
                    font=label_font,
                    fill=(*self.theme.rgb("text_secondary"), 220),
                )


def render_scene(request: SceneRenderRequest) -> Path:
    if shutil.which("ffmpeg") is None:
        raise RenderError("ffmpeg is not installed", stage="render")
    if request.width < 64 or request.height < 64:
        raise ValidationError("Render resolution is too small", stage="render")
    if request.duration <= 0:
        raise ValidationError("Scene duration must be positive", stage="render")
    request.output_path.parent.mkdir(parents=True, exist_ok=True)
    painter = _ScenePainter(request)
    frame_count = max(1, int(round(request.duration * request.fps)))
    command = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{request.width}x{request.height}", "-r", str(request.fps),
        "-i", "-", "-an", "-c:v", "libx264", "-preset", request.x264_preset,
        "-crf", str(request.x264_crf), "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(request.output_path),
    ]
    logger.info(
        "Rendering scene %s (%sx%s, %.1fs, %s frames) with programmatic engine",
        request.scene_id,
        request.width,
        request.height,
        request.duration,
        frame_count,
    )
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL
    )
    assert process.stdin is not None
    try:
        for index in range(frame_count):
            frame = painter.draw(index, frame_count)
            process.stdin.write(frame.tobytes())
        # Let communicate() flush and close stdin itself. Closing stdin before
        # communicate() raises "ValueError: flush of closed file" on Python 3.12.
        _, stderr = process.communicate(timeout=max(180, int(request.duration * 30 + 120)))
    except (BrokenPipeError, subprocess.TimeoutExpired) as exc:
        process.kill()
        raise RenderError(f"FFmpeg frame pipe failed for {request.scene_id}: {exc}") from exc
    if process.returncode != 0:
        raise RenderError(
            f"FFmpeg failed for scene {request.scene_id}: {stderr.decode('utf-8', 'ignore')[:500]}"
        )
    if not request.output_path.exists() or request.output_path.stat().st_size < 1000:
        raise RenderError(f"Scene render produced no output: {request.scene_id}")
    return request.output_path
