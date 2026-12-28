"""Bot construction, middleware wiring and lifecycle management."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from app.bot.handlers import build_root_router
from app.bot.middlewares import WhitelistMiddleware
from app.config import settings

logger = logging.getLogger(__name__)

BOT_COMMANDS = [
    BotCommand(command="start", description="Open the control panel"),
    BotCommand(command="menu", description="Show the main menu"),
    BotCommand(command="dashboard", description="Live usage dashboard"),
    BotCommand(command="backup", description="Download a database backup"),
    BotCommand(command="help", description="How this bot works"),
    BotCommand(command="cancel", description="Cancel the current step"),
]


def create_bot() -> Bot:
    """Instantiate the aiogram bot with HTML default parse mode."""
    return Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher() -> Dispatcher:
    """Build the dispatcher, attach the whitelist middleware and routers."""
    dispatcher = Dispatcher(storage=MemoryStorage())

    whitelist = WhitelistMiddleware()
    dispatcher.message.middleware(whitelist)
    dispatcher.callback_query.middleware(whitelist)
    dispatcher.edited_message.middleware(whitelist)

    dispatcher.include_router(build_root_router())
    return dispatcher


async def run_bot(stop_event: asyncio.Event) -> None:
    """Long-poll the Telegram API until ``stop_event`` is set.

    On shutdown the polling task is cancelled and awaited so aiogram finishes
    its in-flight ``getUpdates`` call. That releases the bot's update lock
    before the process exits, which is what prevents
    ``TelegramConflictError: terminated by other getUpdates request`` when the
    replacement container starts on a Railway redeploy.
    """
    bot = create_bot()
    dispatcher = create_dispatcher()

    try:
        me = await bot.get_me()
        logger.info("Telegram bot started as @%s (id=%s)", me.username, me.id)
        await bot.set_my_commands(BOT_COMMANDS)
    except Exception as exc:
        logger.error("Failed to start Telegram bot: %s", exc)
        await bot.session.close()
        return

    polling_task = asyncio.create_task(
        dispatcher.start_polling(
            bot,
            allowed_updates=dispatcher.resolve_used_update_types(),
            handle_signals=False,
        )
    )
    stop_task = asyncio.create_task(stop_event.wait())

    try:
        done, pending = await asyncio.wait(
            {polling_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        if polling_task in done and not polling_task.cancelled():
            exc = polling_task.exception()
            if exc is not None:
                logger.error("Bot polling stopped with an error: %s", exc)
    finally:
        # Ask aiogram to stop polling, then wait for the task to unwind so the
        # long-poll request is released before the process exits.
        try:
            await dispatcher.stop_polling()
        except Exception:  # pragma: no cover - best effort shutdown
            pass
        if not polling_task.done():
            polling_task.cancel()
        try:
            await asyncio.wait_for(polling_task, timeout=5.0)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass
        except Exception:  # pragma: no cover - shutdown must never raise
            logger.debug("Polling task ended with an error during shutdown.")
        # Close the HTTP session last so no request is left dangling.
        await bot.session.close()
        logger.info("Telegram bot stopped.")
