"""Shared pytest configuration.

Tests are offline and deterministic by default: heuristic LLM, no search, mock
TTS, no asset downloads. Media tests use the real FFmpeg installed on the host.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Set before importing app.config so the first Settings() instance is correct.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("LLM_PROVIDER", "heuristic")
os.environ.setdefault("SEARCH_PROVIDER", "none")
os.environ.setdefault("TTS_PROVIDER", "mock")
os.environ.setdefault("ENABLE_ASSETS", "false")
os.environ.setdefault("ENABLE_MANIM", "false")
os.environ.setdefault("BURN_SUBTITLES", "false")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("LOG_JSON", "false")
os.environ.setdefault("MIN_FREE_DISK_MB", "256")

import pytest  # noqa: E402

from app.config import Settings  # noqa: E402
from app.schemas import JobInput  # noqa: E402


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    settings = Settings()
    settings.app_env = "test"
    settings.llm_provider = "heuristic"
    settings.search_provider = "none"
    settings.tts_provider = "mock"
    settings.enable_assets = False
    settings.enable_manim = False
    settings.burn_subtitles = False
    settings.log_level = "WARNING"
    settings.test_mode = True
    settings.output_dir = tmp_path / "output"
    settings.workspace_dir = tmp_path / "workspace"
    settings.theme_path = ROOT / "config/themes/default.json"
    settings.rendering_presets_path = ROOT / "config/rendering/presets.json"
    settings.prompts_dir = ROOT / "config/prompts"
    settings.min_free_disk_mb = 256
    settings.video_fps = 10
    settings.video_width = 320
    settings.video_height = 180
    settings.shorts_width = 180
    settings.shorts_height = 320
    settings.max_quality_repairs = 1
    settings.render_width_override = 320
    settings.render_height_override = 180
    settings.shorts_width_override = 180
    settings.shorts_height_override = 320
    settings.fps_override = 10
    settings.scene_min_seconds = 4.0
    settings.scene_target_seconds = 12.0
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.workspace_dir.mkdir(parents=True, exist_ok=True)
    return settings


@pytest.fixture()
def job_input() -> JobInput:
    return JobInput(
        topic="How tides work",
        duration_minutes=2,
        content_style="educational",
        output_format="both",
        language="en",
        narration_voice="en-US-AriaNeural",
        quality_preset="draft",
    )
