"""Central configuration loaded from environment / .env file.

Designed to work with zero configuration on Railway:

* ``PORT`` (injected by Railway) is used when ``GATEWAY_PORT`` is not set.
* ``RAILWAY_PUBLIC_DOMAIN`` (injected by Railway) is turned into the public
  gateway URL when ``GATEWAY_PUBLIC_URL`` is not set explicitly.
* ``DATABASE_PATH`` parent directories are created on demand so a mounted
  Railway Volume (e.g. ``/data/gateway.db``) works on first boot.

Local development keeps working unchanged: with no Railway variables present
the defaults are ``0.0.0.0:8080``, ``http://0.0.0.0:8080`` and ``gateway.db``.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

#: Local fallback port when neither GATEWAY_PORT nor PORT is provided.
DEFAULT_PORT = 8080
#: Local fallback host (all interfaces, required by Railway).
DEFAULT_HOST = "0.0.0.0"
#: Local fallback SQLite file.
DEFAULT_DATABASE_PATH = "gateway.db"


def _railway_public_domain() -> str | None:
    """Return Railway's injected public domain, normalized, if present."""
    raw = (os.environ.get("RAILWAY_PUBLIC_DOMAIN") or "").strip()
    if not raw:
        return None
    # Railway injects a bare host such as ``my-gateway.up.railway.app``.
    if "://" in raw:
        raw = raw.split("://", 1)[1]
    return raw.rstrip("/") or None


def _railway_port() -> int | None:
    """Return Railway's injected ``PORT`` as an int, if valid."""
    raw = (os.environ.get("PORT") or "").strip()
    if not raw:
        return None
    try:
        port = int(raw)
    except ValueError:
        logger.warning("Ignoring invalid PORT=%r from the environment.", raw)
        return None
    if not (0 < port <= 65535):
        logger.warning("Ignoring out-of-range PORT=%r from the environment.", raw)
        return None
    return port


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
    gateway_host: str = Field(default=DEFAULT_HOST, alias="GATEWAY_HOST")
    gateway_port: int = Field(default=DEFAULT_PORT, alias="GATEWAY_PORT")
    #: Explicit override; when empty it is derived from RAILWAY_PUBLIC_DOMAIN
    #: (or from the local host/port defaults).
    gateway_public_url: str = Field(default="", alias="GATEWAY_PUBLIC_URL")

    # ── Database ──────────────────────────────────────────────
    database_path: str = Field(default=DEFAULT_DATABASE_PATH, alias="DATABASE_PATH")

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

    # ── Backups ───────────────────────────────────────────────
    #: Whether the 24-hour automatic database backup runs.
    backup_enabled: bool = Field(default=True, alias="BACKUP_ENABLED")
    #: Hours between automatic backups (24 = once a day).
    backup_interval_hours: float = Field(
        default=24.0, alias="BACKUP_INTERVAL_HOURS"
    )
    #: Directory for temporary snapshots; empty = system temp dir.
    backup_dir: str = Field(default="", alias="BACKUP_DIR")

    # ── Logging ───────────────────────────────────────────────
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    #: Snapshot of Railway detection, set in :meth:`model_post_init`.
    _railway_detected: bool = False

    # ── validators ────────────────────────────────────────────
    @field_validator("telegram_bot_token")
    @classmethod
    def _strip_token(cls, v: str) -> str:
        return (v or "").strip()

    @field_validator("gateway_public_url")
    @classmethod
    def _strip_url(cls, v: str) -> str:
        return (v or "").strip().rstrip("/")

    @field_validator("gateway_host")
    @classmethod
    def _default_host(cls, v: str) -> str:
        return (v or "").strip() or DEFAULT_HOST

    @field_validator("database_path")
    @classmethod
    def _default_database_path(cls, v: str) -> str:
        return (v or "").strip() or DEFAULT_DATABASE_PATH

    @field_validator("backup_dir")
    @classmethod
    def _strip_backup_dir(cls, v: str) -> str:
        return (v or "").strip()

    @field_validator("backup_interval_hours")
    @classmethod
    def _positive_interval(cls, v: float) -> float:
        return v if v > 0 else 24.0

    # ── Railway auto-detection ────────────────────────────────
    def model_post_init(self, __context) -> None:  # noqa: D105
        """Apply Railway's injected PORT / RAILWAY_PUBLIC_DOMAIN when unset.

        Runs after pydantic has parsed explicit values, so an explicit
        ``GATEWAY_PORT`` / ``GATEWAY_PUBLIC_URL`` always wins.
        """
        # 0. Snapshot whether we are on Railway (stable for the process).
        self._railway_detected = bool(
            os.environ.get("RAILWAY_ENVIRONMENT")
            or os.environ.get("RAILWAY_PUBLIC_DOMAIN")
            or os.environ.get("RAILWAY_PROJECT_ID")
        )

        # 1. Port: explicit GATEWAY_PORT > Railway PORT > 8080
        if "GATEWAY_PORT" not in os.environ:
            railway_port = _railway_port()
            if railway_port is not None:
                self.gateway_port = railway_port

        # 2. Public URL: explicit GATEWAY_PUBLIC_URL > Railway domain > local
        if not self.gateway_public_url:
            domain = _railway_public_domain()
            if domain:
                self.gateway_public_url = f"https://{domain}"
            else:
                self.gateway_public_url = (
                    f"http://{self.gateway_host}:{self.gateway_port}"
                )

    # ── derived values ────────────────────────────────────────
    @property
    def running_on_railway(self) -> bool:
        """Whether the process appears to be running inside Railway.

        Captured once at construction time so the value stays stable even if
        the process environment changes afterwards (and so tests can build a
        Settings object from an explicit env dict).
        """
        return self._railway_detected

    @property
    def database_file(self) -> Path:
        """Absolute path to the SQLite file."""
        return Path(self.database_path).expanduser()

    @property
    def database_url(self) -> str:
        """Async SQLAlchemy URL for the SQLite file."""
        return f"sqlite+aiosqlite:///{self.database_file}"

    @property
    def bot_enabled(self) -> bool:
        """The bot only starts when a plausible token is configured."""
        token = self.telegram_bot_token
        return bool(token) and ":" in token and not token.startswith("123456789:")

    def ensure_database_directory(self) -> Path:
        """Create the SQLite parent directory if it does not exist.

        A Railway Volume mounted at ``/data`` starts empty; creating the
        directory up-front means ``DATABASE_PATH=/data/gateway.db`` works on
        the very first boot without a manual ``mkdir``.
        """
        path = self.database_file
        parent = path.parent
        if str(parent) in ("", "."):
            return path
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # pragma: no cover - permission problems
            logger.error("Cannot create database directory %s: %s", parent, exc)
            raise
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor."""
    return Settings()


settings = get_settings()
