"""WAL-safe SQLite backups delivered straight to the super-admin on Telegram.

The database runs in SQLite WAL mode under active gateway traffic, so the raw
``.db`` file must never be copied while writes are in flight: the committed
state may still live in ``gateway.db-wal``. This module therefore produces the
snapshot with SQLite's native **Online Backup API**
(``sqlite3.Connection.backup``), which reads a consistent snapshot through the
normal locking protocol.

The work is split in two halves so the Telegram handler can deliver the file
and still guarantee cleanup:

* :func:`create_snapshot` — runs the blocking backup in a worker thread
  (``asyncio.to_thread``) while holding the application write lock, so no
  write transaction can interleave with the copy.
* :func:`cleanup_snapshot` — removes the temporary file (and the ``-wal`` /
  ``-shm`` sidecars SQLite may have created next to it).
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from app.config import settings
from app.database.models import (
    AdminUser,
    ApiKey,
    GatewayKey,
    KeyStatus,
    Model,
    Provider,
    Proxy,
)
from app.database.session import get_session_factory, lock_for_backup

logger = logging.getLogger(__name__)

#: Prefix of the temporary snapshot files written to the system temp dir.
BACKUP_PREFIX = "gateway_backup_"

#: SQLite page size used for the snapshot (matches the app default).
_SNAPSHOT_PAGE_SIZE = 4096


# ── result objects ────────────────────────────────────────────
@dataclass
class DatabaseStats:
    """Row counts shown in the backup caption."""

    providers: int = 0
    active_keys: int = 0
    models: int = 0
    proxies: int = 0
    gateway_keys: int = 0
    admins: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "providers": self.providers,
            "active_keys": self.active_keys,
            "models": self.models,
            "proxies": self.proxies,
            "gateway_keys": self.gateway_keys,
            "admins": self.admins,
        }


@dataclass
class BackupResult:
    """A finished snapshot ready to be uploaded to Telegram."""

    path: Path
    size_bytes: int
    created_at: datetime
    stats: DatabaseStats
    filename: str

    @property
    def size_text(self) -> str:
        """Human-readable size (KB for small files, MB above 1 MB)."""
        return format_size(self.size_bytes)


def format_size(size_bytes: int) -> str:
    """Render a byte count as ``12.3 KB`` / ``1.24 MB``."""
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    return f"{size_bytes / 1024:.1f} KB"


# ── paths ─────────────────────────────────────────────────────
def backup_directory() -> Path:
    """Directory the temporary snapshots are written to.

    ``BACKUP_DIR`` overrides the system temp dir (useful on Railway, where
    ``/tmp`` is small but writable).
    """
    configured = (settings.backup_dir or "").strip()
    if configured:
        path = Path(configured).expanduser()
    else:
        path = Path(tempfile.gettempdir())
    return path


def snapshot_filename(created_at: datetime | None = None) -> str:
    """``gateway_backup_YYYY-MM-DD_HH-MM-SS.db`` (UTC)."""
    stamp = (created_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d_%H-%M-%S")
    return f"{BACKUP_PREFIX}{stamp}.db"


def cleanup_snapshot(path: Path | str | None) -> bool:
    """Delete a temporary snapshot and its SQLite sidecars.

    Returns ``True`` when the main file is gone afterwards. Never raises: a
    failed cleanup must not turn a delivered backup into an error.
    """
    if path is None:
        return True
    target = Path(path)
    removed = False
    for candidate in (
        target,
        Path(f"{target}-wal"),
        Path(f"{target}-shm"),
        Path(f"{target}-journal"),
    ):
        try:
            candidate.unlink()
            removed = True
        except FileNotFoundError:
            continue
        except OSError as exc:  # pragma: no cover - permission problems
            logger.warning("Could not delete backup file %s: %s", candidate, exc)
    return removed or not target.exists()


# ── snapshot ──────────────────────────────────────────────────
def _copy_database(source_path: Path, target_path: Path) -> None:
    """Copy ``source_path`` into ``target_path`` with the Online Backup API.

    Blocking; always called through ``asyncio.to_thread``. ``pages=-1`` copies
    the whole database in one step and the source connection is opened in
    read-only mode so the backup can never modify the live file.
    """
    target_path.parent.mkdir(parents=True, exist_ok=True)
    source_uri = f"file:{source_path}?mode=ro"
    source = sqlite3.connect(source_uri, uri=True, timeout=30.0)
    try:
        source.execute("PRAGMA busy_timeout=10000")
        target = sqlite3.connect(str(target_path), timeout=30.0)
        try:
            # The backup copies the source's journal mode too, so the snapshot
            # would inherit WAL and need -wal/-shm sidecars. Switch it back to
            # a rollback journal so the file is standalone and self-contained.
            source.backup(target, pages=-1)
            target.execute("PRAGMA journal_mode=DELETE")
            target.commit()
        finally:
            target.close()
    finally:
        source.close()


async def create_snapshot(
    destination: Path | str | None = None,
) -> BackupResult:
    """Create a consistent, standalone snapshot of the live database.

    Runs the blocking backup in a worker thread while holding the application
    write lock, so no write transaction can interleave with the copy.
    """
    source = settings.database_file
    if not source.exists():
        raise FileNotFoundError(f"Database file not found: {source}")

    created_at = datetime.now(timezone.utc)
    target = Path(destination) if destination else backup_directory() / snapshot_filename(created_at)
    target.parent.mkdir(parents=True, exist_ok=True)

    async with lock_for_backup():
        await asyncio.to_thread(_copy_database, source, target)

    size = target.stat().st_size
    stats = await collect_stats()
    logger.info("Backup snapshot created: %s (%s)", target, format_size(size))
    return BackupResult(
        path=target,
        size_bytes=size,
        created_at=created_at,
        stats=stats,
        filename=target.name,
    )


# ── stats ─────────────────────────────────────────────────────
async def collect_stats() -> DatabaseStats:
    """Count the rows the backup caption reports."""
    factory = get_session_factory()
    async with factory() as session:
        providers = await session.scalar(select(func.count()).select_from(Provider))
        active_keys = await session.scalar(
            select(func.count())
            .select_from(ApiKey)
            .where(ApiKey.status == KeyStatus.ACTIVE)
        )
        models = await session.scalar(select(func.count()).select_from(Model))
        proxies = await session.scalar(select(func.count()).select_from(Proxy))
        gateway_keys = await session.scalar(select(func.count()).select_from(GatewayKey))
        admins = await session.scalar(select(func.count()).select_from(AdminUser))
    return DatabaseStats(
        providers=int(providers or 0),
        active_keys=int(active_keys or 0),
        models=int(models or 0),
        proxies=int(proxies or 0),
        gateway_keys=int(gateway_keys or 0),
        admins=int(admins or 0),
    )


# ── verification helper ───────────────────────────────────────
def verify_snapshot(path: Path | str) -> tuple[bool, str]:
    """Check that ``path`` is a readable SQLite database.

    Returns ``(ok, detail)`` — ``detail`` is the integrity-check result or the
    error message. Used by the tests and as a pre-flight check before upload.
    """
    try:
        conn = sqlite3.connect(str(path))
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()
            integrity = result[0] if result else "unknown"
            tables = conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table'"
            ).fetchone()
            table_count = int(tables[0]) if tables else 0
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, str(exc)
    if integrity != "ok":
        return False, f"integrity_check returned {integrity!r}"
    if table_count <= 0:
        return False, "snapshot contains no tables"
    return True, integrity


# ── scheduler helper ──────────────────────────────────────────
def backup_interval_seconds() -> float:
    """Seconds between automatic backups (``BACKUP_INTERVAL_HOURS``)."""
    hours = max(float(settings.backup_interval_hours), 0.0)
    return hours * 3600.0


def backup_enabled() -> bool:
    """Whether the 24-hour scheduler should run."""
    return bool(settings.backup_enabled) and backup_interval_seconds() > 0


__all__ = [
    "BACKUP_PREFIX",
    "BackupResult",
    "DatabaseStats",
    "backup_directory",
    "backup_enabled",
    "backup_interval_seconds",
    "cleanup_snapshot",
    "collect_stats",
    "create_snapshot",
    "format_size",
    "snapshot_filename",
    "verify_snapshot",
]
