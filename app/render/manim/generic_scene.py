"""Generic, trusted Manim scene.

Manim executes this file with a validated JSON specification. No model-generated
Python, shell, or Manim source is ever executed. Only the primitives below are
supported.
"""

from __future__ import annotations

import json
import os

from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    FadeIn,
    LaggedStart,
    Line,
    Rectangle,
    Scene,
    Text,
    VGroup,
    Write,
    config,
)


class PrimitiveScene(Scene):
    def construct(self) -> None:
        spec_path = os.environ.get("MANIM_SPEC_PATH")
        if not spec_path:
            raise RuntimeError("MANIM_SPEC_PATH is not set")
        with open(spec_path, "r", encoding="utf-8") as handle:
            spec = json.load(handle)

        self.camera.background_color = spec.get("background", "#0B1020")
        accent = spec.get("accent", "#4CC9F0")
        secondary = spec.get("accent_secondary", "#F72585")
        text_color = spec.get("text", "#F5F7FF")
        duration = float(spec.get("duration", 5.0))
        portrait = spec.get("aspect") == "portrait"
        width = config.frame_width
        height = config.frame_height
        primitives = spec.get("primitives") or []

        title_text = ""
        for primitive in primitives:
            if primitive.get("type") == "title" and primitive.get("text"):
                title_text = primitive["text"]
                break
        if not title_text:
            title_text = str(spec.get("title", "Video"))[:120]

        title = Text(title_text, font="DejaVu Sans", weight="BOLD", color=text_color)
        title.scale_to_fit_width(width * (0.82 if portrait else 0.76))
        if title.height > height * 0.22:
            title.scale_to_fit_height(height * 0.22)
        title.to_edge(UP, buff=height * 0.10)
        line = Line(LEFT * width * 0.10, RIGHT * width * 0.10, color=secondary, stroke_width=6)
        line.next_to(title, DOWN, buff=0.18).align_to(title, LEFT)

        mobjects: list = [title, line]
        y_cursor = line.get_bottom()[1] - 0.35

        for primitive in primitives:
            kind = primitive.get("type")
            if kind == "title":
                continue
            if kind == "bullets":
                bullets = VGroup()
                for item in (primitive.get("items") or [])[:5]:
                    bullet = Text(f"\u2022  {item}", font="DejaVu Sans", font_size=30, color=text_color)
                    bullet.scale_to_fit_width(width * 0.78)
                    bullets.add(bullet)
                if not bullets:
                    continue
                bullets.arrange(DOWN, aligned_edge=LEFT, buff=0.22).to_edge(LEFT, buff=width * 0.10)
                bullets.move_to([0, y_cursor - bullets.height / 2, 0])
                mobjects.extend(bullets)
                y_cursor -= bullets.height + 0.3
            elif kind == "stat":
                stat = Text(
                    str(primitive.get("text", "")),
                    font="DejaVu Sans",
                    weight="BOLD",
                    color=accent,
                )
                stat.scale_to_fit_width(width * 0.55)
                stat.move_to([0, y_cursor - stat.height, 0])
                mobjects.append(stat)
                emphasis = primitive.get("emphasis")
                if emphasis:
                    caption = Text(str(emphasis), font="DejaVu Sans", font_size=26, color=text_color)
                    caption.next_to(stat, DOWN, buff=0.15)
                    caption.scale_to_fit_width(width * 0.7)
                    mobjects.append(caption)
                    y_cursor -= stat.height + caption.height + 0.5
                else:
                    y_cursor -= stat.height + 0.4
            elif kind == "equation":
                equation = Text(
                    str(primitive.get("equation", "")),
                    font="DejaVu Sans",
                    color=text_color,
                )
                equation.scale_to_fit_width(width * 0.72)
                equation.move_to([0, y_cursor - equation.height, 0])
                background = Rectangle(
                    width=equation.width + 0.5,
                    height=equation.height + 0.4,
                    fill_color=spec.get("surface", "#16213E"),
                    fill_opacity=0.85,
                    stroke_color=accent,
                    stroke_width=2,
                )
                background.move_to(equation.get_center())
                mobjects.extend([background, equation])
                y_cursor -= equation.height + 0.6
            elif kind in {"bar_chart", "line_chart"}:
                values = [float(v) for v in (primitive.get("values") or [])[:8]]
                if not values:
                    continue
                maximum = max(values) or 1.0
                chart = VGroup()
                labels = VGroup()
                bar_width = min(0.7, width * 0.7 / max(1, len(values)))
                for index, value in enumerate(values):
                    bar_height = max(0.08, 2.6 * value / maximum)
                    color = accent if index % 2 == 0 else secondary
                    bar = Rectangle(
                        width=bar_width,
                        height=bar_height,
                        fill_color=color,
                        fill_opacity=0.9,
                        stroke_width=0,
                    )
                    bar.align_to([0, 0, 0], DOWN)
                    chart.add(bar)
                    label_text = str((primitive.get("labels") or [])[index] if primitive.get("labels") and index < len(primitive.get("labels")) else index + 1)
                    label = Text(label_text[:12], font="DejaVu Sans", font_size=20, color=text_color)
                    labels.add(label)
                chart.arrange(RIGHT, buff=max(0.12, bar_width * 0.25), aligned_edge=DOWN)
                labels.arrange(RIGHT, buff=max(0.12, bar_width * 0.25))
                labels.next_to(chart, DOWN, buff=0.15)
                chart.move_to([0, y_cursor - 1.6, 0])
                labels.next_to(chart, DOWN, buff=0.15)
                baseline = Line(LEFT * chart.width / 2, RIGHT * chart.width / 2, color=text_color, stroke_width=2)
                baseline.next_to(chart, DOWN, buff=0.02)
                mobjects.extend([baseline, chart, labels])
                y_cursor -= chart.height + labels.height + 0.7
            elif kind == "quote":
                quote = Text(
                    f"\u201c{primitive.get('text', '')}\u201d",
                    font="DejaVu Sans",
                    slant="ITALIC",
                    font_size=34,
                    color=text_color,
                )
                quote.scale_to_fit_width(width * 0.76)
                quote.move_to([0, y_cursor - quote.height, 0])
                mobjects.append(quote)
                y_cursor -= quote.height + 0.4
            elif kind == "text":
                paragraph = Text(
                    str(primitive.get("text", "")),
                    font="DejaVu Sans",
                    font_size=26,
                    color=text_color,
                )
                paragraph.scale_to_fit_width(width * 0.78)
                paragraph.move_to([0, y_cursor - paragraph.height, 0])
                mobjects.append(paragraph)
                y_cursor -= paragraph.height + 0.3

        if len(mobjects) <= 2:
            self.play(Write(title), run_time=min(1.2, duration * 0.3))
            self.play(FadeIn(line), run_time=min(0.4, duration * 0.1))
        else:
            self.play(Write(title), run_time=min(1.2, duration * 0.25))
            self.play(FadeIn(line), run_time=min(0.4, duration * 0.1))
            animated = [mobject for mobject in mobjects[2:]]
            remaining = max(0.5, duration - 1.4)
            self.play(
                LaggedStart(*[FadeIn(mobject, shift=0.15 * DOWN) for mobject in animated], lag_ratio=0.12),
                run_time=min(remaining, max(1.0, len(animated) * 0.45)),
            )
        elapsed = 1.4 + min(max(1.0, (len(mobjects) - 2) * 0.45), max(0.5, duration - 1.4)) if len(mobjects) > 2 else 1.6
        self.wait(max(0.2, duration - elapsed))
