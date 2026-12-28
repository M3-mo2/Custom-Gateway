"""Single-process entry point: FastAPI gateway + Telegram bot.

Run everything with::

    python main.py

The gateway listens on ``GATEWAY_HOST:GATEWAY_PORT`` and the Telegram bot
long-polls in the same asyncio event loop, started and stopped by FastAPI's
lifespan events.
"""

from __future__ import annotations

import asyncio
import logging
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

    # 1. Database (SQLite + WAL)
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
        stop_event.set()
        for task in background:
            task.cancel()
        if background:
            await asyncio.gather(*background, return_exceptions=True)
        await close_database()
        logger.info("Shutdown complete.")


def build_application() -> FastAPI:
    """Create the FastAPI app wired to the single-process lifespan."""
    return create_app(lifespan=lifespan)


app = build_application()


def main() -> None:
    """Start uvicorn with the composed application."""
    configure_logging()
    uvicorn.run(
        app,
        host=settings.gateway_host,
        port=settings.gateway_port,
        log_level=settings.log_level.lower(),
        access_log=False,
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
