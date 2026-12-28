"""Telegram bot package: handlers, keyboards, FSM states and middleware."""

from app.bot.bootstrap import (
    BOT_COMMANDS,
    create_bot,
    create_dispatcher,
    run_bot,
)

__all__ = ["BOT_COMMANDS", "create_bot", "create_dispatcher", "run_bot"]
