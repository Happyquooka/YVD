import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    github_repository: str = Field(default="owner/repo", validation_alias="GITHUB_REPOSITORY")
    github_token: str = Field(default="", validation_alias="GITHUB_TOKEN")
    gemini_api_key: str = Field(default="", validation_alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", validation_alias="GEMINI_MODEL")
    search_provider: str = Field(default="duckduckgo", validation_alias="SEARCH_PROVIDER")
    search_api_key: str = Field(default="", validation_alias="SEARCH_API_KEY")
    tts_provider: str = Field(default="edge", validation_alias="TTS_PROVIDER")
    tts_voice: str = Field(default="en-US-AriaNeural", validation_alias="TTS_VOICE")
    default_video_quality: str = Field(default="ultra", validation_alias="DEFAULT_VIDEO_QUALITY")
    default_output_format: str = Field(default="both", validation_alias="DEFAULT_OUTPUT_FORMAT")
    video_fps: int = Field(default=30, validation_alias="VIDEO_FPS")
    video_width: int = Field(default=1920, validation_alias="VIDEO_WIDTH")
    video_height: int = Field(default=1080, validation_alias="VIDEO_HEIGHT")
    max_retries: int = Field(default=2, validation_alias="MAX_RETRIES")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    artifact_retention_days: int = Field(default=7, validation_alias="ARTIFACT_RETENTION_DAYS")

def get_settings() -> Settings:
    return Settings()
