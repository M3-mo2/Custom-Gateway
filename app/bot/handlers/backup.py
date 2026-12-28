"""Database backup: the 📦 Backup screen, the /backup command and delivery.

The snapshot itself is produced by :mod:`app.core.backup` (WAL-safe Online
Backup API). This module only orchestrates: it renders the screen, creates the
snapshot, sends the ``.db`` file to the requesting admin and deletes the
temporary copy afterwards — even when the upload fails.
"""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from app.bot import keyboards, texts
from app.bot.callbacks import NavCB
from app.bot.i18n import t
from app.core import backup as backup_service
from app.core.backup import BackupResult

logger = logging.getLogger(__name__)

router = Router(name="backup")


async def _edit(callback: CallbackQuery, text: str, markup) -> None:
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text, reply_markup=markup, disable_web_page_preview=True
            )
            return
        except Exception:  # message may be too old / unchanged
            pass
    if callback.message is not None:
        await callback.message.answer(
            text, reply_markup=markup, disable_web_page_preview=True
        )


async def send_backup_to_chat(
    bot,
    chat_id: int,
    *,
    manual: bool = True,
    lang: str = "en",
) -> BackupResult | None:
    """Create a snapshot, upload it to ``chat_id`` and clean up.

    Returns the :class:`BackupResult` on success, ``None`` when the snapshot
    could not be produced or delivered. The temporary file is always removed.
    """
    result: BackupResult | None = None
    try:
        result = await backup_service.create_snapshot()
        caption = texts.backup_caption_text(
            created_at=result.created_at,
            size_text=result.size_text,
            stats=result.stats,
            manual=manual,
            lang=lang,
        )
        await bot.send_document(
            chat_id,
            FSInputFile(str(result.path), filename=result.filename),
            caption=caption,
        )
        return result
    except Exception as exc:  # noqa: BLE001 - delivery must never crash the bot
        logger.exception("Backup delivery failed: %s", exc)
        return None
    finally:
        if result is not None:
            backup_service.cleanup_snapshot(result.path)


async def _show_screen(event: CallbackQuery | Message, lang: str) -> None:
    if isinstance(event, CallbackQuery):
        await _edit(event, texts.backup_menu_text(lang), keyboards.backup_keyboard(lang))
        await event.answer()
    else:
        await event.answer(
            texts.backup_menu_text(lang),
            reply_markup=keyboards.backup_keyboard(lang),
            disable_web_page_preview=True,
        )


async def _deliver_and_report(
    event: CallbackQuery | Message, lang: str, *, manual: bool
) -> None:
    """Shared body for the button and the /backup command."""
    bot = event.bot
    telegram_id = event.from_user.id

    if isinstance(event, CallbackQuery):
        await event.answer(t("alert.backup_working", lang))

    result = await send_backup_to_chat(bot, telegram_id, manual=manual, lang=lang)

    if result is None:
        body = texts.backup_failed_text(t("alert.backup_failed", lang), lang)
    else:
        body = t("text.backup_delivered", lang)

    if isinstance(event, CallbackQuery):
        if event.message is not None:
            await event.message.answer(
                body, reply_markup=keyboards.backup_keyboard(lang)
            )
    else:
        await event.answer(body, reply_markup=keyboards.backup_keyboard(lang))


# ── screen ────────────────────────────────────────────────────
@router.callback_query(NavCB.filter(F.action == "backup"))
async def cb_backup_screen(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.clear()
    await _show_screen(callback, lang)


@router.callback_query(NavCB.filter(F.action == "backup_now"))
async def cb_backup_now(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.clear()
    await _deliver_and_report(callback, lang, manual=True)


# ── /backup command ───────────────────────────────────────────
@router.message(Command("backup"))
async def cmd_backup(message: Message, state: FSMContext, lang: str = "en") -> None:
    await state.clear()
    await _deliver_and_report(message, lang, manual=True)
