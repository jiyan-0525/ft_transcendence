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

settings = Settings()
