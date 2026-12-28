"""Admin whitelist management (add / remove Telegram IDs)."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.callbacks import AdminCB, NavCB
from app.bot.i18n import code, escape as _esc, t
from app.bot.states import AdminStates
from app.database.repository import AdminRepository, RepositoryError
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="admins")


async def _edit(callback: CallbackQuery, text: str, markup) -> None:
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text, reply_markup=markup, disable_web_page_preview=True
            )
            return
        except Exception:
            await callback.message.answer(
                text, reply_markup=markup, disable_web_page_preview=True
            )


@router.callback_query(NavCB.filter(F.action == "admins"))
async def cb_admins(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.clear()
    async with session_scope() as session:
        admins = await AdminRepository(session).list_all()
    await _edit(
        callback, texts.admins_text(admins, lang), keyboards.admins_keyboard(admins, lang)
    )
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "noop"))
async def cb_admin_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "add"))
async def cb_admin_add(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.set_state(AdminStates.waiting_admin_id)
    await _edit(
        callback,
        "\n".join(
            [
                t("title.add_admin", lang),
                texts.SEPARATOR,
                t("prompt.add_admin", lang),
            ]
        ),
        keyboards.cancel_keyboard(lang),
    )
    await callback.answer()


@router.message(AdminStates.waiting_admin_id, F.text)
async def msg_admin_add(message: Message, state: FSMContext, lang: str = "en") -> None:
    raw = (message.text or "").strip().lstrip("@")
    if not raw.isdigit():
        await message.answer(
            t("valid.admin_not_numeric", lang),
            reply_markup=keyboards.cancel_keyboard(lang),
        )
        return

    telegram_id = int(raw)
    async with session_scope() as session:
        repo = AdminRepository(session)
        try:
            await repo.add(telegram_id)
        except RepositoryError as exc:
            await message.answer(
                f"⚠️ {_esc(str(exc))}",
                reply_markup=keyboards.cancel_keyboard(lang),
            )
            return
        admins = await repo.list_all()

    await state.clear()
    await message.answer(
        t("text.admin_added_msg", lang, id=code(telegram_id))
        + "\n\n"
        + texts.admins_text(admins, lang),
        reply_markup=keyboards.admins_keyboard(admins, lang),
    )


@router.callback_query(AdminCB.filter(F.action == "remove"))
async def cb_admin_remove(
    callback: CallbackQuery,
    callback_data: AdminCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    async with session_scope() as session:
        repo = AdminRepository(session)
        try:
            removed = await repo.remove(callback_data.telegram_id)
        except RepositoryError as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        admins = await repo.list_all()

    await _edit(
        callback,
        (
            t("text.admin_removed_msg", lang, id=code(callback_data.telegram_id))
            if removed
            else t("text.admin_already_gone", lang)
        )
        + "\n\n"
        + texts.admins_text(admins, lang),
        keyboards.admins_keyboard(admins, lang),
    )
    await callback.answer(
        t("common.removed", lang) if removed else t("common.not_found", lang)
    )
