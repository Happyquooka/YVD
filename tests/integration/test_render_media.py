"""Integration tests for media primitives (real Pillow and FFmpeg)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.render.ffmpeg.probe import probe_video
from app.render.frames import render_scene
from app.render.templates.spec import SceneRenderRequest
from app.render.templates.theme import Theme
from app.render.thumbnails.generator import generate_thumbnail
from app.schemas import Primitive

pytestmark = pytest.mark.integration


@pytest.fixture()
def theme(settings) -> Theme:
    return Theme.load(settings.theme_path)


class TestThumbnail:
    def test_landscape_thumbnail(self, settings, theme, tmp_path):
        output = generate_thumbnail(
            background=None,
            title="How Tides Actually Work",
            subtitle="Gravity, coastlines, and the daily cycle",
            output=tmp_path / "thumb.jpg",
            width=640,
            height=360,
            theme=theme,
        )
        assert output.exists()
        with Image.open(output) as image:
            assert image.size == (640, 360)
            assert image.format == "JPEG"

    def test_portrait_thumbnail(self, settings, theme, tmp_path):
        output = generate_thumbnail(
            background=None,
            title="One Idea, Explained",
            subtitle="A vertical short",
            output=tmp_path / "thumb_portrait.jpg",
            width=360,
            height=640,
            theme=theme,
        )
        with Image.open(output) as image:
            assert image.size == (360, 640)


class TestManimRendering:
    @pytest.mark.manim
    def test_manim_scene_produces_mp4(self, settings, theme, tmp_path):
        from app.render.manim.renderer import ManimRenderer, manim_available

        if not manim_available():
            pytest.skip("Manim is not installed")
        request = SceneRenderRequest(
            scene_id="manim_sample",
            narration="A short Manim sample.",
            duration=2.0,
            primitives=[
                Primitive(type="title", text="Manim Sample"),
                Primitive(type="bullets", items=["Trusted spec", "JSON only"]),
            ],
            visual_type="typography",
            renderer="manim",
            motion="static",
            aspect="landscape",
            width=320,
            height=180,
            fps=10,
            output_path=tmp_path / "manim.mp4",
            asset_path=None,
            index=1,
            total=1,
            theme=theme,
            x264_preset="veryfast",
            x264_crf=28,
        )
        output = ManimRenderer(settings, quality="low_quality").render(request)
        assert output is not None and output.exists()
        info = probe_video(output)
        assert info.has_video
        assert (info.width, info.height) == (320, 180)


class TestSceneRendering:
    def test_programmatic_scene_produces_mp4(self, settings, theme, tmp_path):
        request = SceneRenderRequest(
            scene_id="scene_01",
            narration="Tides are driven by gravity.",
            duration=1.4,
            primitives=[
                Primitive(type="title", text="How Tides Work"),
                Primitive(type="bullets", items=["Gravity", "Coastlines", "Daily cycle"]),
            ],
            visual_type="typography",
            renderer="programmatic",
            motion="zoom_in",
            aspect="landscape",
            width=192,
            height=108,
            fps=10,
            output_path=tmp_path / "scene.mp4",
            asset_path=None,
            index=1,
            total=1,
            theme=theme,
        )
        path = render_scene(request)
        assert path.exists() and path.stat().st_size > 1000
        info = probe_video(path)
        assert info.has_video
        assert (info.width, info.height) == (192, 108)
        assert info.duration_seconds >= 1.0
        assert abs(info.fps - 10.0) < 0.5
