"""Contract tests for the Pydantic schemas and the primitive allowlist."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import (
    JobInput,
    Primitive,
    RenderManifest,
    SceneAudio,
    Source,
    VideoArtifact,
)


class TestJobInput:
    def test_format_flags(self):
        long = JobInput(topic="Tides explained", output_format="long_form")
        shorts = JobInput(topic="Tides explained", output_format="shorts")
        both = JobInput(topic="Tides explained", output_format="both")
        assert long.wants_long_form and not long.wants_shorts
        assert shorts.wants_shorts and not shorts.wants_long_form
        assert both.wants_long_form and both.wants_shorts

    def test_shorts_only_target_is_compact(self):
        short = JobInput(topic="Tides explained", duration_minutes=12, output_format="shorts")
        assert short.target_seconds <= 170

    @pytest.mark.parametrize(
        "topic",
        ["", "ab", "x" * 201],
    )
    def test_topic_length_rejected(self, topic):
        with pytest.raises(ValidationError):
            JobInput(topic=topic)

    def test_invalid_job_id_rejected(self):
        with pytest.raises(ValidationError):
            JobInput(topic="Valid topic", job_id="../escape")

    def test_language_pattern(self):
        with pytest.raises(ValidationError):
            JobInput(topic="Valid topic", language="english!")


class TestSource:
    def test_rejects_executable_url(self):
        with pytest.raises(ValidationError):
            Source(id="s1", title="Bad", url="javascript:alert(1)", provider="x")

    def test_rejects_private_file_url(self):
        with pytest.raises(ValidationError):
            Source(id="s1", title="Bad", url="file:///etc/passwd", provider="x")


class TestPrimitive:
    def test_accepts_safe_primitives(self):
        title = Primitive(type="title", text="A safe title")
        bullets = Primitive(type="bullets", items=["one", "two"])
        chart = Primitive(type="bar_chart", labels=["a", "b"], values=[1.0, 2.0])
        assert title.text == "A safe title"
        assert bullets.items == ["one", "two"]
        assert chart.values == [1.0, 2.0]

    @pytest.mark.parametrize(
        "path",
        ["/etc/passwd", "../secret.png", "a\\b.png"],
    )
    def test_rejects_unsafe_image_paths(self, path):
        with pytest.raises(ValidationError):
            Primitive(type="image", image_path=path)

    def test_rejects_code_in_equation(self):
        with pytest.raises(ValidationError):
            Primitive(type="equation", equation="__import__('os')")
        with pytest.raises(ValidationError):
            Primitive(type="equation", equation="x; rm -rf /")

    def test_rejects_non_finite_chart_values(self):
        with pytest.raises(ValidationError):
            Primitive(type="bar_chart", values=[float("nan")])

    def test_text_primitive_requires_content(self):
        with pytest.raises(ValidationError):
            Primitive(type="title")


class TestRenderManifest:
    def test_round_trip(self):
        artifact = VideoArtifact(
            kind="long_form",
            path="/tmp/video.mp4",
            width=640,
            height=360,
            fps=12.0,
            duration_seconds=12.5,
            size_bytes=1024,
        )
        manifest = RenderManifest(
            job_id="job-1",
            quality_preset="draft",
            engine="programmatic",
            long_form=artifact,
            failed_formats=["shorts"],
        )
        restored = RenderManifest.model_validate(manifest.model_dump(mode="json"))
        assert restored.long_form is not None
        assert restored.long_form.width == 640
        assert restored.failed_formats == ["shorts"]

    def test_narration_duration_must_be_positive(self):
        with pytest.raises(ValidationError):
            SceneAudio(scene_id="s1", path="a.wav", duration_seconds=0, text_hash="x", text="t", voice="v")
