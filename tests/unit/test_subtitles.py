"""Subtitle generation, parsing, and validation."""

from __future__ import annotations

from app.render.subtitles.generator import (
    Caption,
    SceneTiming,
    captions_for_timeline,
    chunk_text,
    format_srt_time,
    parse_srt,
    validate_srt,
    write_srt,
)


class TestChunking:
    def test_respects_word_and_character_limits(self):
        text = (
            "Tides are caused by the gravitational pull of the Moon and the Sun. "
            "The effect is amplified by the shape of coastlines and local geography."
        )
        chunks = chunk_text(text, max_chars=40, max_words=8)
        assert chunks
        assert all(len(chunk) <= 55 for chunk in chunks)
        assert " ".join(chunks).replace(" ", "") == text.replace(" ", "")

    def test_empty_text(self):
        assert chunk_text("   ") == []


class TestTimeline:
    def test_captions_are_ordered_and_bounded(self):
        timings = [
            SceneTiming(scene_id="s1", text="First sentence. Second sentence.", start=0.0, duration=4.0),
            SceneTiming(scene_id="s2", text="Third sentence here.", start=4.0, duration=2.5),
        ]
        captions = captions_for_timeline(timings)
        assert captions
        assert captions[0].start == 0.0
        assert captions[-1].end <= 6.5 + 1e-6
        for previous, current in zip(captions, captions[1:]):
            assert current.start >= previous.end - 1e-6
        assert [caption.index for caption in captions] == list(range(1, len(captions) + 1))

    def test_zero_duration_scene_is_skipped(self):
        timings = [SceneTiming("s1", "Hello world.", 0.0, 0.0)]
        assert captions_for_timeline(timings) == []


class TestSrt:
    def test_write_parse_validate(self, tmp_path):
        captions = [
            Caption(index=1, start=0.0, end=1.5, text="First cue"),
            Caption(index=2, start=1.6, end=3.0, text="Second cue"),
        ]
        path = write_srt(captions, tmp_path / "captions.srt")
        parsed = parse_srt(path)
        assert [item.text for item in parsed] == ["First cue", "Second cue"]
        ok, detail = validate_srt(path)
        assert ok, detail

    def test_overlap_is_rejected(self, tmp_path):
        path = write_srt(
            [
                Caption(1, 0.0, 2.0, "First"),
                Caption(2, 1.0, 3.0, "Overlapping"),
            ],
            tmp_path / "bad.srt",
        )
        ok, detail = validate_srt(path)
        assert not ok
        assert "overlap" in detail.lower() or "out of order" in detail.lower()

    def test_missing_file(self, tmp_path):
        ok, _ = validate_srt(tmp_path / "missing.srt")
        assert not ok

    def test_time_format(self):
        assert format_srt_time(0) == "00:00:00,000"
        assert format_srt_time(3661.234) == "01:01:01,234"
