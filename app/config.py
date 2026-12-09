"""Typed, validated application configuration.

All configuration enters the application here. Environment variables are the
only supported mechanism (a local ``.env`` file is loaded when present), so the
same code works on a laptop and in GitHub Actions.
"""

from __future__ import annotations

import json
import shutil
import importlib.util
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

QualityPreset = Literal["draft", "standard", "ultra"]
OutputFormat = Literal["long_form", "shorts", "both"]
SearchProviderName = Literal["wikipedia", "tavily", "none"]
LLMProviderName = Literal["auto", "openrouter", "groq", "heuristic"]
TTSProviderName = Literal["edge", "mock"]


class ConfigError(RuntimeError):
    """Raised when configuration is structurally valid but unusable."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Runtime identity -----------------------------------------------------
    app_env: Literal["local", "github", "test", "production"] = "local"

    # GitHub ---------------------------------------------------------------
    github_repository: str = "owner/repo"
    github_token: str = ""
    github_api_url: str = "https://api.github.com"
    github_workflow_file: str = "generate-video.yml"
    github_ref: str = "main"

    # LLM ------------------------------------------------------------------
    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/free"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    llm_temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    llm_provider: LLMProviderName = "auto"
    allow_offline_llm: bool = True
    llm_timeout_seconds: int = Field(default=120, ge=10, le=600)
    llm_max_attempts: int = Field(default=3, ge=1, le=6)

    # Search ---------------------------------------------------------------
    search_provider: SearchProviderName = "wikipedia"
    search_api_key: str = ""
    search_max_results: int = Field(default=6, ge=1, le=15)
    search_timeout_seconds: int = Field(default=20, ge=5, le=120)

    # TTS ------------------------------------------------------------------
    tts_provider: TTSProviderName = "edge"
    tts_voice: str = "en-US-AriaNeural"
    tts_rate: str = "+0%"
    tts_pitch: str = "+0Hz"
    tts_volume: str = "+0%"
    tts_timeout_seconds: int = Field(default=90, ge=15, le=300)

    # Video ----------------------------------------------------------------
    default_video_quality: QualityPreset = "standard"
    default_output_format: OutputFormat = "both"
    video_fps: int = Field(default=30, ge=10, le=60)
    video_width: int = Field(default=1920, ge=320, le=7680)
    video_height: int = Field(default=1080, ge=240, le=4320)
    shorts_width: int = Field(default=1080, ge=240, le=4320)
    shorts_height: int = Field(default=1920, ge=320, le=7680)
    shorts_target_seconds: int = Field(default=45, ge=10, le=180)
    shorts_max_count: int = Field(default=3, ge=1, le=10)
    burn_subtitles: bool = True
    background_music_path: str = ""
    music_volume: float = Field(default=0.12, ge=0.0, le=1.0)
    enable_manim: bool = True
    enable_assets: bool = True
    max_download_mb: int = Field(default=15, ge=1, le=200)
    request_timeout_seconds: int = Field(default=30, ge=5, le=180)

    # Reliability ----------------------------------------------------------
    max_retries: int = Field(default=2, ge=0, le=5)
    max_quality_repairs: int = Field(default=1, ge=0, le=3)
    log_level: str = "INFO"
    log_json: bool = True
    artifact_retention_days: int = Field(default=7, ge=1, le=90)
    checkpoint_backend: Literal["memory", "sqlite"] = "memory"
    pipeline_timeout_minutes: int = Field(default=120, ge=5, le=360)
    min_free_disk_mb: int = Field(default=2048, ge=256)
    scene_min_seconds: float = Field(default=4.0, ge=2.0, le=15.0)
    scene_target_seconds: float = Field(default=18.0, ge=6.0, le=60.0)

    # Testing / emergency overrides (0 = use the preset). Used by --test-mode.
    test_mode: bool = False
    render_width_override: int = Field(default=0, ge=0, le=7680)
    render_height_override: int = Field(default=0, ge=0, le=4320)
    shorts_width_override: int = Field(default=0, ge=0, le=4320)
    shorts_height_override: int = Field(default=0, ge=0, le=7680)
    fps_override: int = Field(default=0, ge=0, le=60)

    # Paths ----------------------------------------------------------------
    output_dir: Path = Path("output")
    workspace_dir: Path = Path("workspace")
    theme_path: Path = Path("config/themes/default.json")
    rendering_presets_path: Path = Path("config/rendering/presets.json")
    prompts_dir: Path = Path("config/prompts")
    manim_timeout_seconds: int = Field(default=600, ge=60, le=3600)
    python_executable: str = "python3"

    @field_validator("openrouter_api_key", "groq_api_key", mode="before")
    @classmethod
    def _clean_api_keys(cls, value: str) -> str:
        if value is None:
            return ""
        value = str(value).strip()
        if any(not 33 <= ord(char) <= 126 for char in value):
            raise ValueError("API keys must contain printable ASCII only; embedded whitespace/newlines are invalid")
        return value

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, value: str) -> str:
        value = value.upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if value not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}")
        return value

    @field_validator("tts_voice")
    @classmethod
    def _valid_voice(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 80:
            raise ValueError("TTS_VOICE must be a non-empty Edge TTS voice id")
        return value

    @field_validator("github_repository")
    @classmethod
    def _valid_repo(cls, value: str) -> str:
        value = value.strip()
        if value and value != "owner/repo" and value.count("/") != 1:
            raise ValueError("GITHUB_REPOSITORY must look like owner/repository")
        return value

    @model_validator(mode="after")
    def _cross_field_checks(self) -> "Settings":
        if self.shorts_target_seconds >= 180:
            raise ValueError("SHORTS_TARGET_SECONDS must be below 180 seconds")
        if self.scene_target_seconds <= self.scene_min_seconds:
            raise ValueError("SCENE_TARGET_SECONDS must be greater than SCENE_MIN_SECONDS")
        if self.llm_provider in {"openrouter", "groq"} and not getattr(self, f"{self.llm_provider}_api_key") and not self.allow_offline_llm:
            raise ConfigError(
                f"{self.llm_provider.upper()}_API_KEY is required when "
                f"LLM_PROVIDER={self.llm_provider} and ALLOW_OFFLINE_LLM=false"
            )
        if self.search_provider == "tavily" and not self.search_api_key:
            # Graceful degradation is handled by the search factory; do not
            # crash configuration validation for an optional key.
            pass
        return self

    # ------------------------------------------------------------------
    @property
    def effective_llm_provider(self) -> Literal["openrouter", "groq", "heuristic"]:
        """Resolve ``auto``: OpenRouter, then Groq, then offline heuristic."""
        if self.llm_provider == "auto":
            if self.openrouter_api_key:
                return "openrouter"
            if self.groq_api_key:
                return "groq"
            return "heuristic"
        return self.llm_provider  # type: ignore[return-value]

    def render_preset(self, name: QualityPreset | None = None) -> dict:
        """Load the requested quality preset from the central JSON file."""
        preset_name = name or self.default_video_quality
        path = self.rendering_presets_path
        if not path.exists():
            raise ConfigError(f"Rendering preset file not found: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if preset_name not in data:
            raise ConfigError(
                f"Unknown quality preset '{preset_name}'. Available: {sorted(data)}"
            )
        preset = dict(data[preset_name])
        preset["name"] = preset_name
        return preset

    def validate_runtime(self, *, require_media_tools: bool = True) -> list[str]:
        """Validate the environment. Returns non-fatal warnings.

        Raises ``ConfigError`` for problems that make a production run unsafe.
        """
        warnings: list[str] = []
        if not self.enable_manim:
            raise ConfigError("ENABLE_MANIM must be true: this project is configured for Manim-only rendering")
        if shutil.which("manim") is None or importlib.util.find_spec("manim") is None:
            raise ConfigError(
                "Manim is required but not installed. Install the project with `pip install -e '.[dev]'` "
                "after installing libcairo2-dev, libpango1.0-dev, and pkg-config."
            )
        if require_media_tools:
            for tool in ("ffmpeg", "ffprobe"):
                if shutil.which(tool) is None:
                    raise ConfigError(
                        f"{tool} is not installed. On Ubuntu: sudo apt-get install -y ffmpeg"
                    )
        for directory in (self.output_dir, self.workspace_dir):
            directory.mkdir(parents=True, exist_ok=True)
        free_mb = shutil.disk_usage(self.workspace_dir).free // (1024 * 1024)
        if free_mb < self.min_free_disk_mb:
            raise ConfigError(
                f"Only {free_mb} MB free in {self.workspace_dir}; "
                f"MIN_FREE_DISK_MB={self.min_free_disk_mb}. Free disk space first."
            )
        if not self.theme_path.exists():
            raise ConfigError(f"Theme file not found: {self.theme_path}")
        if not self.prompts_dir.exists():
            raise ConfigError(f"Prompts directory not found: {self.prompts_dir}")
        if self.effective_llm_provider == "heuristic":
            if self.app_env in {"github", "production"} and not self.allow_offline_llm:
                raise ConfigError("No LLM credentials and offline fallback is disabled")
            warnings.append(
                "No OPENROUTER_API_KEY or GROQ_API_KEY configured: using the deterministic offline "
                "writer. Output is suitable for pipeline testing, not publishing."
            )
        if self.search_provider == "tavily" and not self.search_api_key:
            warnings.append(
                "SEARCH_PROVIDER=tavily but SEARCH_API_KEY is empty; "
                "falling back to the keyless Wikipedia provider."
            )
        if self.tts_provider == "edge" and shutil.which("ffprobe") is None:
            warnings.append("ffprobe missing: narration durations cannot be measured")
        if not self.enable_assets:
            warnings.append("Asset discovery disabled; Manim will render scenes from validated primitives.")
        return warnings

    def redacted(self) -> dict:
        """Configuration safe for logs and execution reports."""
        secret_markers = ("KEY", "TOKEN", "SECRET", "PASSWORD")
        data = self.model_dump(mode="json")
        for key in data:
            if any(marker in key.upper() for marker in secret_markers):
                data[key] = "***" if data[key] else ""
        return data


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    """Used by tests after mutating environment variables."""
    get_settings.cache_clear()
