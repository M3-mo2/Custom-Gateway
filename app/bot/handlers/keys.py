"""Provider API key management: bulk add, inspect, delete, reset health."""

from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.callbacks import KeyCB, ProviderCB
from app.bot.i18n import code, escape as _esc, t
from app.bot.states import KeyStates
from app.database.models import KeyStatus
from app.database.repository import (
    ApiKeyRepository,
    ProviderRepository,
    ProxyRepository,
)
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="keys")

_SPLIT_RE = re.compile(r"[\s,;]+")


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


# ── list ──────────────────────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "keys"))
async def cb_keys(
    callback: CallbackQuery,
    callback_data: ProviderCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    await state.clear()
    provider_id = callback_data.provider_id
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        if provider is None:
            await callback.answer(t("common.not_found_provider", lang), show_alert=True)
            return
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)

    await _edit(
        callback,
        texts.keys_list_text(provider, keys, lang),
        keyboards.keys_keyboard(provider, keys, lang),
    )
    await callback.answer()


# ── add keys (bulk) ───────────────────────────────────────────
@router.callback_query(KeyCB.filter(F.action == "add"))
async def cb_add_keys(
    callback: CallbackQuery,
    callback_data: KeyCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return

    await state.set_state(KeyStates.waiting_keys)
    await state.update_data(provider_id=provider.id)
    await _edit(
        callback,
        "\n".join(
            [
                t("title.add_keys", lang),
                texts.SEPARATOR,
                t("field.provider", lang, value=f"<b>{_esc(provider.name)}</b>"),
                "",
                t(
                    "prompt.add_keys",
                    lang,
                    example=code(
                        "sk-aaaaaaaaaaaaaaaa\nsk-bbbbbbbbbbbbbbbb\nsk-cccccccccccccccc"
                    ),
                ),
            ]
        ),
        keyboards.cancel_keyboard(lang),
    )
    await callback.answer()


@router.message(KeyStates.waiting_keys, F.text)
async def msg_add_keys(message: Message, state: FSMContext, lang: str = "en") -> None:
    raw = message.text or ""
    parts = [p for p in _SPLIT_RE.split(raw.strip()) if p]
    if not parts:
        await message.answer(
            t("valid.no_keys", lang), reply_markup=keyboards.cancel_keyboard(lang)
        )
        return

    data = await state.get_data()
    provider_id = data.get("provider_id")

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        if provider is None:
            await state.clear()
            await message.answer(t("common.provider_gone", lang))
            return
        added, skipped = await ApiKeyRepository(session).add_keys(
            provider_id=provider_id, key_values=parts
        )
        added_count = len(added)
        skipped_count = len(skipped)

    await state.clear()
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)

    await message.answer(
        texts.keys_added_text(added_count, skipped_count, provider, lang)
        + "\n\n"
        + texts.keys_list_text(provider, keys, lang),
        reply_markup=keyboards.keys_keyboard(provider, keys, lang),
    )


# ── view one key ──────────────────────────────────────────────
@router.callback_query(KeyCB.filter(F.action == "view"))
async def cb_view_key(
    callback: CallbackQuery, callback_data: KeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        key = await ApiKeyRepository(session).get(callback_data.key_id)
        if key is None:
            await callback.answer(t("common.not_found_key", lang), show_alert=True)
            return
        proxy = (
            await ProxyRepository(session).get(key.proxy_id)
            if key.proxy_id is not None
            else None
        )
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await _edit(
        callback,
        texts.key_detail_text(key, provider, proxy, lang),
        keyboards.key_detail_keyboard(key, provider.id, lang),
    )
    await callback.answer()


# ── delete one key ────────────────────────────────────────────
@router.callback_query(KeyCB.filter(F.action == "delete"))
async def cb_delete_key(
    callback: CallbackQuery, callback_data: KeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        await ApiKeyRepository(session).delete(callback_data.key_id)
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        keys = await ApiKeyRepository(session).list_for_provider(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await _edit(
        callback,
        t("text.key_deleted_msg", lang)
        + "\n\n"
        + texts.keys_list_text(provider, keys, lang),
        keyboards.keys_keyboard(provider, keys, lang),
    )
    await callback.answer(t("btn.key_deleted", lang))


# ── reset statuses ────────────────────────────────────────────
@router.callback_query(KeyCB.filter(F.action == "reset"))
async def cb_reset_keys(
    callback: CallbackQuery, callback_data: KeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        reset_count = await ApiKeyRepository(session).reset_statuses(
            callback_data.provider_id
        )
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        keys = await ApiKeyRepository(session).list_for_provider(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await _edit(
        callback,
        t("text.keys_reset_msg", lang, count=reset_count)
        + "\n\n"
        + texts.keys_list_text(provider, keys, lang),
        keyboards.keys_keyboard(provider, keys, lang),
    )
    await callback.answer(t("btn.keys_reset", lang, count=reset_count))


@router.callback_query(KeyCB.filter(F.action == "reset_one"))
async def cb_reset_one_key(
    callback: CallbackQuery, callback_data: KeyCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        repo = ApiKeyRepository(session)
        key = await repo.get(callback_data.key_id)
        if key is not None:
            key.status = KeyStatus.ACTIVE
            key.cooldown_until = None
            key.consecutive_failures = 0
            key.last_error = None
            key.last_error_code = None
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        key = await ApiKeyRepository(session).get(callback_data.key_id)
        if key is None:
            await callback.answer(t("common.not_found_key", lang), show_alert=True)
            return
        proxy = (
            await ProxyRepository(session).get(key.proxy_id)
            if key.proxy_id is not None
            else None
        )
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await _edit(
        callback,
        t("text.key_reset_msg", lang)
        + "\n\n"
        + texts.key_detail_text(key, provider, proxy, lang),
        keyboards.key_detail_keyboard(key, provider.id, lang),
    )
    await callback.answer(t("btn.key_reset", lang))
