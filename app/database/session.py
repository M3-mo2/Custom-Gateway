"""Async SQLite engine / session management with WAL mode.

SQLite allows only one writer at a time. Because the gateway and the bot share
one process, we serialize write transactions with an in-process lock and retry
on ``database is locked`` — this keeps concurrent requests reliable without
needing an external database server.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import event, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings
from app.database.models import Base

logger = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None

#: Serializes write transactions inside this process.
_write_lock: asyncio.Lock | None = None

#: How many times a locked transaction is retried before giving up.
_MAX_LOCK_RETRIES = 8


def _get_write_lock() -> asyncio.Lock:
    """Lazily create the write lock (must live inside a running loop)."""
    global _write_lock
    if _write_lock is None:
        _write_lock = asyncio.Lock()
    return _write_lock


@asynccontextmanager
async def lock_for_backup() -> AsyncIterator[None]:
    """Hold the application write lock while a snapshot is being copied.

    The SQLite Online Backup API is already consistent on its own, but taking
    the same lock the writers use keeps a backup from interleaving with a
    long write transaction.
    """
    async with _get_write_lock():
        yield


def _configure_sqlite(dbapi_connection, _connection_record) -> None:
    """Apply per-connection SQLite pragmas (WAL, foreign keys, busy timeout)."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.execute("PRAGMA cache_size=-16000")
    finally:
        cursor.close()


def get_engine() -> AsyncEngine:
    """Lazily build (and cache) the async engine."""
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            settings.database_url,
            echo=False,
            future=True,
            pool_pre_ping=True,
            connect_args={"timeout": 30},
        )
        event.listen(_engine.sync_engine, "connect", _configure_sqlite)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Lazily build (and cache) the session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            expire_on_commit=False,
            autoflush=False,
            class_=AsyncSession,
        )
    return _session_factory


async def init_database() -> None:
    """Create the database directory, tables and additive columns."""
    # A Railway Volume mounted at /data starts empty; make sure the parent
    # directory exists before SQLite tries to create the file.
    settings.ensure_database_directory()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_sync_additive_columns)
        result = await conn.execute(text("PRAGMA journal_mode"))
        mode = result.scalar_one()
        logger.info("SQLite ready (journal_mode=%s, path=%s)", mode, settings.database_path)


#: Additive columns introduced after the initial schema. ``create_all`` never
#: alters existing tables, so these are applied with ``ALTER TABLE`` when the
#: column is missing. Each entry is ``(table, column, DDL fragment)``.
_ADDITIVE_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("api_keys", "proxy_id", "INTEGER REFERENCES proxies(id) ON DELETE SET NULL"),
    ("proxies", "assigned_key_id", "INTEGER"),
    ("admin_users", "language", "VARCHAR(8) NOT NULL DEFAULT 'en'"),
)


def _sync_additive_columns(connection) -> None:
    """Add any missing additive columns to an existing database.

    Runs inside the ``run_sync`` callback, so it uses a plain sync connection.
    """
    inspector = inspect(connection)
    existing_tables = set(inspector.get_table_names())

    for table, column, ddl in _ADDITIVE_COLUMNS:
        if table not in existing_tables:
            continue
        columns = {col["name"] for col in inspector.get_columns(table)}
        if column in columns:
            continue
        logger.info("Migrating: adding column %s.%s", table, column)
        connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {ddl}'))

    # Indexes that may be missing on a migrated database.
    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_api_keys_proxy_id "
            "ON api_keys (proxy_id)"
        )
    )
    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_proxies_assigned_key_id "
            "ON proxies (assigned_key_id)"
        )
    )
    connection.execute(
        text("CREATE INDEX IF NOT EXISTS ix_proxies_status ON proxies (status)")
    )


async def close_database() -> None:
    """Dispose the engine on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


def _is_lock_error(exc: BaseException) -> bool:
    """Whether an exception is a transient SQLite lock contention error."""
    if not isinstance(exc, OperationalError):
        return False
    message = str(exc).lower()
    return "database is locked" in message or "database table is locked" in message


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Yield a session that commits atomically, retrying on lock contention.

    The write lock is held for the whole transaction, so concurrent requests
    queue up instead of failing with ``database is locked``.
    """
    factory = get_session_factory()
    lock = _get_write_lock()

    for attempt in range(_MAX_LOCK_RETRIES):
        session = factory()
        try:
            async with lock:
                try:
                    yield session
                    await session.commit()
                except Exception:
                    await session.rollback()
                    raise
            return
        except OperationalError as exc:
            if not _is_lock_error(exc) or attempt == _MAX_LOCK_RETRIES - 1:
                raise
            logger.debug(
                "SQLite write contention (attempt %d/%d), retrying…",
                attempt + 1,
                _MAX_LOCK_RETRIES,
            )
            await asyncio.sleep(0.02 * (attempt + 1) + random.random() * 0.02)
        finally:
            await session.close()


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a request-scoped session."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
