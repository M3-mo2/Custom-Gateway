"""Telegram access-control middleware (whitelist by user ID + language injection)."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from app.bot import texts
from app.bot.i18n import normalize_language, t
from app.database.repository import AdminRepository
from app.database.session import session_scope

logger = logging.getLogger(__name__)


def _extract_user(event: TelegramObject) -> Any | None:
    """Pull the acting Telegram user out of any update type."""
    if isinstance(event, Update):
        if event.message:
            return event.message.from_user
        if event.callback_query:
            return event.callback_query.from_user
        if event.edited_message:
            return event.edited_message.from_user
        if event.my_chat_member:
            return event.my_chat_member.from_user
        return None
    return getattr(event, "from_user", None)


class WhitelistMiddleware(BaseMiddleware):
    """Blocks non-whitelisted users and injects ``lang`` into handler data.

    Every handler receives ``data["lang"]`` (``"en"`` or ``"ar"``) so it can
    render its response in the caller's chosen language without touching the
    database itself.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = _extract_user(event)
        if user is None:
            return None

        telegram_id = user.id
        async with session_scope() as session:
            repo = AdminRepository(session)
            admin = await repo.get(telegram_id)
            allowed = admin is not None
            language = normalize_language(admin.language) if admin is not None else "en"

        if not allowed:
            logger.warning(
                "Blocked unauthorized Telegram user %s (@%s)",
                telegram_id,
                user.username or "unknown",
            )
            if isinstance(event, Message):
                await event.answer(
                    texts.denied_text(telegram_id, language),
                )
            elif isinstance(event, CallbackQuery):
                await event.answer(
                    t("text.admin_denied_alert", language), show_alert=True
                )
            return None

        data["telegram_id"] = telegram_id
        data["lang"] = language
        return await handler(event, data)
