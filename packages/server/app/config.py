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
    auth_remember_days: int = Field(default=30, ge=1, le=90)
    verification_hours: int = Field(default=24, ge=1, le=168)
    reset_minutes: int = Field(default=30, ge=5, le=120)
    public_app_url: str = 'http://localhost:5173'
    smtp_host: str = '127.0.0.1'
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_from: str = 'Social Network <noreply@localhost>'
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    ws_session_check_seconds: float = Field(default=5, gt=0)
    ws_idle_seconds: float = Field(default=90, gt=0)
    ws_max_message_bytes: int = Field(default=16384, gt=0)
    media_root: Path = ROOT_DIR / "data" / "uploads"
    media_max_bytes: int = Field(default=5 * 1024 * 1024, gt=0)
    media_max_pixels: int = Field(default=20_000_000, gt=0)

settings = Settings()
