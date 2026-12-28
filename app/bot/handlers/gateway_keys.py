"""Unified gateway API key management."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from app.bot import keyboards, texts
from app.bot.callbacks import GatewayKeyCB, NavCB
from app.bot.i18n import t
from app.database.repository import GatewayKeyRepository
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="gateway_keys")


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


@router.callback_query(NavCB.filter(F.action == "gateway_keys"))
async def cb_gateway_keys(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.clear()
    async with session_scope() as session:
        keys = await GatewayKeyRepository(session).list_all()
    await _edit(
        callback,
        texts.gateway_keys_text(keys, lang),
        keyboards.gateway_keys_keyboard(keys, lang),
    )
    await callback.answer()


@router.callback_query(GatewayKeyCB.filter(F.action == "create"))
async def cb_create_gateway_key(callback: CallbackQuery, lang: str = "en") -> None:
    async with session_scope() as session:
        key = await GatewayKeyRepository(session).create()
        key_pk = key.id
    async with session_scope() as session:
        key = await GatewayKeyRepository(session).get(key_pk)

    await _edit(
        callback,
        texts.gateway_key_created_text(key, lang),
        keyboards.gateway_key_detail_keyboard(key, lang),
    )
    await callback.answer(t("btn.gateway_key_generated", lang))


@router.callback_query(GatewayKeyCB.filter(F.action == "view"))
async def cb_view_gateway_key(
    callback: CallbackQuery, callback_data: GatewayKeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        key = await GatewayKeyRepository(session).get(callback_data.key_pk)
    if key is None:
        await callback.answer(t("common.not_found_key", lang), show_alert=True)
        return
    await _edit(
        callback,
        texts.gateway_key_detail_text(key, lang),
        keyboards.gateway_key_detail_keyboard(key, lang),
    )
    await callback.answer()


@router.callback_query(GatewayKeyCB.filter(F.action == "regenerate"))
async def cb_regenerate_gateway_key(
    callback: CallbackQuery, callback_data: GatewayKeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        key = await GatewayKeyRepository(session).regenerate(callback_data.key_pk)
    if key is None:
        await callback.answer(t("common.not_found_key", lang), show_alert=True)
        return
    await _edit(
        callback,
        texts.gateway_key_created_text(key, lang),
        keyboards.gateway_key_detail_keyboard(key, lang),
    )
    await callback.answer(t("btn.gateway_key_regenerated", lang))


@router.callback_query(GatewayKeyCB.filter(F.action == "toggle"))
async def cb_toggle_gateway_key(
    callback: CallbackQuery, callback_data: GatewayKeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        repo = GatewayKeyRepository(session)
        key = await repo.get(callback_data.key_pk)
        if key is None:
            await callback.answer(t("common.not_found_key", lang), show_alert=True)
            return
        await repo.set_active(key.id, not key.is_active)
    async with session_scope() as session:
        key = await GatewayKeyRepository(session).get(callback_data.key_pk)
    await _edit(
        callback,
        texts.gateway_key_detail_text(key, lang),
        keyboards.gateway_key_detail_keyboard(key, lang),
    )
    await callback.answer(
        t("btn.enabled" if key.is_active else "btn.disabled", lang)
    )


@router.callback_query(GatewayKeyCB.filter(F.action == "delete"))
async def cb_delete_gateway_key(
    callback: CallbackQuery, callback_data: GatewayKeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        deleted = await GatewayKeyRepository(session).delete(callback_data.key_pk)
    async with session_scope() as session:
        keys = await GatewayKeyRepository(session).list_all()
    await _edit(
        callback,
        (
            t("btn.gateway_key_deleted", lang)
            if deleted
            else t("btn.gateway_key_already_gone", lang)
        )
        + "\n\n"
        + texts.gateway_keys_text(keys, lang),
        keyboards.gateway_keys_keyboard(keys, lang),
    )
    await callback.answer(
        t("common.deleted", lang) if deleted else t("common.not_found", lang)
    )
