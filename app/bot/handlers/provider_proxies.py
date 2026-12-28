"""Provider- and key-level proxy controls (auto-assign, unbind, per-key bind)."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from app.bot import keyboards, texts
from app.bot.callbacks import KeyCB, ProviderCB
from app.bot.i18n import t
from app.database.repository import (
    ApiKeyRepository,
    ProviderRepository,
    ProxyRepository,
)
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="provider_proxies")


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


# ── provider proxy menu ───────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "proxy_menu"))
async def cb_provider_proxy_menu(
    callback: CallbackQuery,
    callback_data: ProviderCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    await state.clear()
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        if provider is None:
            await callback.answer(t("common.not_found_provider", lang), show_alert=True)
            return
        coverage = await ProxyRepository(session).stats_for_provider(provider.id)
        counts = await ProxyRepository(session).counts()

    await _edit(
        callback,
        texts.provider_proxy_menu_text(provider, coverage, counts, lang),
        keyboards.provider_proxy_keyboard(provider, lang),
    )
    await callback.answer()


# ── auto-assign ───────────────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "auto_proxy"))
async def cb_auto_assign(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    """Pair every unassigned key of this provider with an available proxy."""
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        if provider is None:
            await callback.answer(t("common.not_found_provider", lang), show_alert=True)
            return
        result = await ProxyRepository(session).auto_assign(provider.id)

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)

    await _edit(
        callback,
        texts.auto_assign_result_text(provider, result, lang),
        keyboards.provider_proxy_keyboard(provider, lang),
    )
    await callback.answer(t("alert.bound_count", lang, count=result["bound"]))


# ── unbind all ────────────────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "unbind_provider_proxies"))
async def cb_unbind_provider_prompt(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        if provider is None:
            await callback.answer(t("common.not_found_provider", lang), show_alert=True)
            return
        coverage = await ProxyRepository(session).stats_for_provider(provider.id)

    bound = coverage.get("keys_bound", 0)
    if bound == 0:
        await callback.answer(t("alert.no_proxies_bound", lang), show_alert=True)
        return

    await _edit(
        callback,
        texts.provider_unbind_confirm_text(provider, bound, lang),
        keyboards.provider_unbind_confirm_keyboard(provider.id, lang),
    )
    await callback.answer()


@router.callback_query(ProviderCB.filter(F.action == "unbind_provider_yes"))
async def cb_unbind_provider_yes(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        if provider is None:
            await callback.answer(t("common.not_found_provider", lang), show_alert=True)
            return
        released = await ProxyRepository(session).unbind_all_for_provider(provider.id)

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        coverage = await ProxyRepository(session).stats_for_provider(provider.id)
        counts = await ProxyRepository(session).counts()

    await _edit(
        callback,
        texts.provider_unbind_result_text(provider, released, lang)
        + "\n\n"
        + texts.provider_proxy_menu_text(provider, coverage, counts, lang),
        keyboards.provider_proxy_keyboard(provider, lang),
    )
    await callback.answer(t("alert.released_count", lang, count=released))


# ── per-key bind / unbind ─────────────────────────────────────
@router.callback_query(KeyCB.filter(F.action == "assign_proxy"))
async def cb_key_assign_proxy(
    callback: CallbackQuery, callback_data: KeyCB, lang: str = "en"
) -> None:
    """Bind one available proxy to this single key (1:1, permanent)."""
    async with session_scope() as session:
        repo = ProxyRepository(session)
        available = await repo.list_available()
        if not available:
            await callback.answer(t("alert.no_available_proxies", lang), show_alert=True)
            return
        ok, message = await repo.assign_to_key(available[0].id, callback_data.key_id)

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        key = await ApiKeyRepository(session).get(callback_data.key_id)
        proxy = (
            await ProxyRepository(session).get(key.proxy_id)
            if key is not None and key.proxy_id is not None
            else None
        )

    if provider is None or key is None:
        await callback.answer(t("common.not_found_key", lang), show_alert=True)
        return

    await _edit(
        callback,
        texts.proxy_assign_result_text(ok, message, lang)
        + "\n\n"
        + texts.key_detail_text(key, provider, proxy, lang),
        keyboards.key_detail_keyboard(key, provider.id, lang),
    )
    await callback.answer(
        t("alert.assigned_ok", lang) if ok else t("alert.not_assigned", lang)
    )


@router.callback_query(KeyCB.filter(F.action == "unbind_proxy"))
async def cb_key_unbind_proxy(
    callback: CallbackQuery, callback_data: KeyCB, lang: str = "en"
) -> None:
    """Release this key's proxy back to the global pool."""
    async with session_scope() as session:
        released = await ProxyRepository(session).unbind_key(callback_data.key_id)

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        key = await ApiKeyRepository(session).get(callback_data.key_id)

    if provider is None or key is None:
        await callback.answer(t("common.not_found_key", lang), show_alert=True)
        return

    await _edit(
        callback,
        (
            t("text.proxy_unbound_msg", lang)
            if released
            else t("text.proxy_no_proxy_msg", lang)
        )
        + "\n\n"
        + texts.key_detail_text(key, provider, None, lang),
        keyboards.key_detail_keyboard(key, provider.id, lang),
    )
    await callback.answer(
        t("alert.unbound", lang) if released else t("alert.no_proxy_bound", lang)
    )
