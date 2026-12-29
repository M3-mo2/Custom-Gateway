"""SQLAlchemy ORM models for the gateway database."""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Timezone-aware UTC now (stored as naive UTC in SQLite)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    """Declarative base for all models."""


class RoutingStrategy(str, enum.Enum):
    """Key selection strategy configured per provider."""

    SEQUENTIAL = "sequential"
    ROUND_ROBIN = "round_robin"


class KeyStatus(str, enum.Enum):
    """Health status of a provider API key."""

    ACTIVE = "active"
    RATE_LIMITED = "rate_limited"
    FAILED = "failed"


class ProxyStatus(str, enum.Enum):
    """Inventory status of a proxy in the global pool."""

    AVAILABLE = "available"
    ASSIGNED = "assigned"


class Provider(Base):
    """An upstream OpenAI-compatible provider."""

    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    base_url: Mapped[str] = mapped_column(String(512), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    strategy: Mapped[RoutingStrategy] = mapped_column(
        Enum(RoutingStrategy, native_enum=False, length=32),
        nullable=False,
        default=RoutingStrategy.SEQUENTIAL,
    )
    # Round-robin cursor: index of the next key to try.
    rr_cursor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Optional per-provider proxy (http:// or socks5://). NULL = direct.
    proxy_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Optional provider-level path prefix appended to base_url (e.g. "/v1").
    api_path: Mapped[str] = mapped_column(String(64), nullable=False, default="/v1")

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    keys: Mapped[list["ApiKey"]] = relationship(
        back_populates="provider",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="ApiKey.id",
    )
    models: Mapped[list["Model"]] = relationship(
        back_populates="provider",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="Model.id",
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Provider id={self.id} name={self.name!r} active={self.is_active}>"


class Proxy(Base):
    """A proxy from the global pool, permanently bound to at most one API key.

    The 1:1 binding is enforced by the ``UNIQUE`` constraint on ``assigned_key_id``
    and by the symmetric ``api_keys.proxy_id`` column: one key holds one proxy,
    one proxy serves one key.
    """

    __tablename__ = "proxies"
    __table_args__ = (
        Index("ix_proxies_assigned_key", "assigned_key_id"),
        Index("ix_proxies_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Normalized proxy URL, e.g. http://user:pass@1.2.3.4:8080
    url: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    protocol: Mapped[str] = mapped_column(String(16), nullable=False, default="http")
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password: Mapped[str | None] = mapped_column(String(255), nullable=True)

    status: Mapped[ProxyStatus] = mapped_column(
        Enum(ProxyStatus, native_enum=False, length=32),
        nullable=False,
        default=ProxyStatus.AVAILABLE,
    )
    # Set while the proxy is bound to a key. UNIQUE => strict 1:1.
    assigned_key_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, unique=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_check_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Proxy id={self.id} host={self.host}:{self.port} status={self.status}>"


class ApiKey(Base):
    """A single upstream API key belonging to a provider."""

    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("provider_id", "key_value", name="uq_api_key_per_provider"),
        Index("ix_api_keys_provider_status", "provider_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("providers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key_value: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)

    status: Mapped[KeyStatus] = mapped_column(
        Enum(KeyStatus, native_enum=False, length=32),
        nullable=False,
        default=KeyStatus.ACTIVE,
    )
    # Timestamp until which the key is ineligible for routing.
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )

    # Optional per-key proxy override (falls back to provider proxy).
    proxy_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Sticky 1:1 binding to a proxy from the global pool. UNIQUE => one key,
    # one proxy; the proxy row mirrors this in ``proxies.assigned_key_id``.
    proxy_id: Mapped[int | None] = mapped_column(
        ForeignKey("proxies.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    provider: Mapped[Provider] = relationship(back_populates="keys")
    proxy: Mapped["Proxy | None"] = relationship(lazy="selectin")

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<ApiKey id={self.id} provider_id={self.provider_id} status={self.status}>"


class Model(Base):
    """A model ID exposed by a provider."""

    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("provider_id", "model_id", name="uq_model_per_provider"),
        Index("ix_models_model_id", "model_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("providers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Optional override of the upstream model ID sent to the provider.
    upstream_model_id: Mapped[str | None] = mapped_column(String(200), nullable=True)

    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_test_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    provider: Mapped[Provider] = relationship(back_populates="models")

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Model id={self.id} model_id={self.model_id!r}>"


class GatewayKey(Base):
    """A unified API key issued to gateway clients."""

    __tablename__ = "gateway_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key_value: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<GatewayKey id={self.id} active={self.is_active}>"


class AdminUser(Base):
    """Telegram user IDs allowed to operate the bot (whitelist)."""

    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    is_super: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str | None] = mapped_column(String(120), nullable=True)
    #: Interface language for this admin: 'en' or 'ar'.
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<AdminUser telegram_id={self.telegram_id} super={self.is_super}>"


class RequestLog(Base):
    """Lightweight usage/error log for gateway requests."""

    __tablename__ = "request_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gateway_key_id: Mapped[int | None] = mapped_column(
        ForeignKey("gateway_keys.id", ondelete="SET NULL"), nullable=True, index=True
    )
    provider_id: Mapped[int | None] = mapped_column(
        ForeignKey("providers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    model_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stream: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, index=True
    )
