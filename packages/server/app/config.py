from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "community-api" 
    app_env: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
    auth_session_hours: int = Field(default=24, gt=0)
    auth_allowed_origin: str | None = None
    ws_session_check_seconds: float = Field(default=5, gt=0)
    ws_idle_seconds: float = Field(default=90, gt=0)
    ws_max_message_bytes: int = Field(default=16384, gt=0)
    media_root: Path = ROOT_DIR / "data" / "uploads"
    media_max_bytes: int = Field(default=5 * 1024 * 1024, gt=0)
    media_max_pixels: int = Field(default=20_000_000, gt=0)
    media_user_max_bytes: int = Field(default=100 * 1024 * 1024, gt=0)
    media_user_max_files: int = Field(default=200, gt=0)
    media_total_max_bytes: int = Field(default=1024 * 1024 * 1024, gt=0)
    media_upload_attempts: int = Field(default=10, gt=0)
    media_rate_seconds: int = Field(default=60, gt=0)
    media_min_free_bytes: int = Field(default=256 * 1024 * 1024, ge=0)
    media_unused_hours: int = Field(default=24, gt=0)
    media_cleanup_seconds: float = Field(default=3600, gt=0)
    media_cleanup_batch: int = Field(default=50, ge=1, le=500)

settings = Settings()
