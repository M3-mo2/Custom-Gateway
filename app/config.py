"""Central configuration loaded from environment / .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the gateway + bot single process."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── Telegram ──────────────────────────────────────────────
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    initial_admin_id: int = Field(default=6508129575, alias="INITIAL_ADMIN_ID")

    # ── Gateway ───────────────────────────────────────────────
    gateway_host: str = Field(default="0.0.0.0", alias="GATEWAY_HOST")
    gateway_port: int = Field(default=8080, alias="GATEWAY_PORT")
    gateway_public_url: str = Field(
        default="http://0.0.0.0:8080", alias="GATEWAY_PUBLIC_URL"
    )

    # ── Database ──────────────────────────────────────────────
    database_path: str = Field(default="gateway.db", alias="DATABASE_PATH")

    # ── Routing / health ──────────────────────────────────────
    cooldown_rate_limit_seconds: int = Field(
        default=60, alias="COOLDOWN_RATE_LIMIT_SECONDS"
    )
    cooldown_server_error_seconds: int = Field(
        default=30, alias="COOLDOWN_SERVER_ERROR_SECONDS"
    )
    cooldown_auth_error_seconds: int = Field(
        default=600, alias="COOLDOWN_AUTH_ERROR_SECONDS"
    )
    upstream_timeout_seconds: float = Field(
        default=120.0, alias="UPSTREAM_TIMEOUT_SECONDS"
    )
    max_retry_attempts: int = Field(default=5, alias="MAX_RETRY_ATTEMPTS")

    # ── Logging ───────────────────────────────────────────────
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @field_validator("telegram_bot_token")
    @classmethod
    def _strip_token(cls, v: str) -> str:
        return (v or "").strip()

    @field_validator("gateway_public_url")
    @classmethod
    def _strip_url(cls, v: str) -> str:
        return (v or "").strip().rstrip("/")

    @property
    def database_url(self) -> str:
        """Async SQLAlchemy URL for the SQLite file."""
        path = Path(self.database_path).expanduser()
        return f"sqlite+aiosqlite:///{path}"

    @property
    def bot_enabled(self) -> bool:
        """The bot only starts when a plausible token is configured."""
        token = self.telegram_bot_token
        return bool(token) and ":" in token and not token.startswith("123456789:")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor."""
    return Settings()


settings = get_settings()
