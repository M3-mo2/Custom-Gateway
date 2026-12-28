"""Single-process entry point: FastAPI gateway + Telegram bot.

Run everything with::

    python main.py

The gateway listens on ``GATEWAY_HOST:GATEWAY_PORT`` (Railway injects ``PORT``)
and the Telegram bot long-polls in the same asyncio event loop, started and
stopped by FastAPI's lifespan events.

Shutdown is signal-aware: Railway sends ``SIGTERM`` on every redeploy, so the
bot stops polling cleanly (avoiding ``TelegramConflictError`` when the new
container starts) and SQLite closes its WAL connections before exit.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.bot.bootstrap import run_bot
from app.config import settings
from app.core.routing import engine
from app.database.repository import AdminRepository
from app.database.session import close_database, init_database, session_scope
from app.gateway.app import create_app

logger = logging.getLogger("app.main")

COOLDOWN_SWEEP_INTERVAL_SECONDS = 15

#: Seconds uvicorn waits for in-flight requests before forcing shutdown.
GRACEFUL_SHUTDOWN_TIMEOUT = 10


def configure_logging() -> None:
    """Configure root logging once, for both the gateway and the bot."""
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


async def _cooldown_sweeper(stop_event: asyncio.Event) -> None:
    """Periodically promote rate-limited keys whose cooldown has elapsed."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=COOLDOWN_SWEEP_INTERVAL_SECONDS
            )
        except asyncio.TimeoutError:
            pass
        if stop_event.is_set():
            break
        try:
            await engine.release_expired_cooldowns()
        except Exception:  # pragma: no cover - housekeeping must never crash
            logger.exception("Cooldown sweep failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Start the database, background tasks and the Telegram bot."""
    stop_event = asyncio.Event()
    background: list[asyncio.Task] = []

    logger.info("Starting AI Gateway (single process)…")
    if settings.running_on_railway:
        logger.info(
            "Railway detected: PORT=%s, public domain=%s",
            settings.gateway_port,
            settings.gateway_public_url,
        )

    # 1. Database (SQLite + WAL) — creates the volume directory if needed
    await init_database()

    # 2. Bootstrap the super-admin whitelist entry
    async with session_scope() as session:
        await AdminRepository(session).ensure_super_admin(settings.initial_admin_id)
    logger.info("Super-admin whitelisted: %s", settings.initial_admin_id)

    # 3. Background housekeeping
    background.append(
        asyncio.create_task(_cooldown_sweeper(stop_event), name="cooldown-sweeper")
    )

    # 4. Telegram bot — concurrent, same event loop
    if settings.bot_enabled:
        # Keep a strong reference so the task is not garbage-collected.
        background.append(
            asyncio.create_task(run_bot(stop_event), name="telegram-bot")
        )
        logger.info("Telegram bot task scheduled.")
    else:
        logger.warning(
            "TELEGRAM_BOT_TOKEN is missing or still the placeholder — "
            "the gateway will run without the bot."
        )

    logger.info(
        "Gateway ready at http://%s:%s (public: %s)",
        settings.gateway_host,
        settings.gateway_port,
        settings.gateway_public_url,
    )

    try:
        yield
    finally:
        logger.info("Shutting down…")
        # Signal the bot to stop polling and wait for it to finish its
        # in-flight getUpdates call before tearing the database down.
        stop_event.set()
        for task in background:
            if not task.done():
                task.cancel()
        if background:
            await asyncio.gather(*background, return_exceptions=True)
        # Closing the engine flushes and checkpoints the WAL, so the next
        # container finds a consistent database file.
        await close_database()
        logger.info("Shutdown complete.")


def build_application() -> FastAPI:
    """Create the FastAPI app wired to the single-process lifespan."""
    return create_app(lifespan=lifespan)


app = build_application()


def _log_signal(sig: signal.Signals) -> None:
    """Log the signal Railway (or the operator) sent, then let uvicorn act.

    uvicorn already installs SIGTERM/SIGINT handlers that trigger a graceful
    shutdown and run the lifespan ``finally`` block (bot stop + SQLite close).
    Chaining our own handler *before* uvicorn's would cancel the loop and
    produce a ``CancelledError`` traceback, so we only log and re-raise the
    default behaviour.
    """
    logger.info("Received %s — initiating graceful shutdown.", sig.name)
    raise KeyboardInterrupt


def main() -> None:
    """Start uvicorn with the composed application."""
    configure_logging()

    # uvicorn's Server.install_signal_handlers() handles SIGTERM/SIGINT and
    # drives the graceful shutdown below. We chain a logger in front of it so
    # Railway redeploys show a clear "received SIGTERM" line in the logs.
    previous_sigterm = signal.getsignal(signal.SIGTERM)
    previous_sigint = signal.getsignal(signal.SIGINT)

    def _chained_sigterm(signum, frame):
        _log_signal(signal.SIGTERM)
        if callable(previous_sigterm):
            previous_sigterm(signum, frame)

    def _chained_sigint(signum, frame):
        _log_signal(signal.SIGINT)
        if callable(previous_sigint):
            previous_sigint(signum, frame)

    signal.signal(signal.SIGTERM, _chained_sigterm)
    signal.signal(signal.SIGINT, _chained_sigint)

    config = uvicorn.Config(
        app,
        host=settings.gateway_host,
        port=settings.gateway_port,
        log_level=settings.log_level.lower(),
        access_log=False,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_TIMEOUT,
        # Railway sends SIGTERM on redeploy; uvicorn handles it and runs the
        # lifespan shutdown, which stops the bot and closes SQLite cleanly.
        lifespan="on",
    )
    server = uvicorn.Server(config)

    try:
        server.run()
    except KeyboardInterrupt:  # pragma: no cover - interactive Ctrl+C
        logger.info("Interrupted — exiting.")
    finally:
        logger.info("Process exiting.")


if __name__ == "__main__":
    main()
