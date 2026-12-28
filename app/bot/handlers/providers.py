"""Provider management: add, view, edit, toggle, delete, routing mode."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.callbacks import NavCB, ProviderCB
from app.bot.i18n import code, escape as _esc, t
from app.bot.states import ProviderStates
from app.core.utils import normalize_base_url, normalize_proxy_url
from app.database.models import RoutingStrategy
from app.database.repository import ProviderRepository, RepositoryError
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="providers")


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
@router.callback_query(NavCB.filter(F.action == "providers"))
async def cb_providers(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.clear()
    async with session_scope() as session:
        providers = await ProviderRepository(session).list_all()
    await _edit(
        callback,
        texts.providers_list_text(providers, lang),
        keyboards.providers_keyboard(providers, lang),
    )
    await callback.answer()


# ── add provider flow ─────────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "add"))
async def cb_add_provider(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.set_state(ProviderStates.waiting_name)
    await _edit(
        callback,
        "\n".join(
            [
                t("title.add_provider_1", lang),
                texts.SEPARATOR,
                t("prompt.provider_name", lang, example=code("OpenAI")),
            ]
        ),
        keyboards.cancel_keyboard(lang),
    )
    await callback.answer()


@router.message(ProviderStates.waiting_name, F.text)
async def msg_provider_name(message: Message, state: FSMContext, lang: str = "en") -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer(
            t("valid.name_empty", lang), reply_markup=keyboards.cancel_keyboard(lang)
        )
        return
    if len(name) > 120:
        await message.answer(
            t("valid.name_too_long", lang),
            reply_markup=keyboards.cancel_keyboard(lang),
        )
        return

    async with session_scope() as session:
        existing = await ProviderRepository(session).get_by_name(name)
    if existing is not None:
        await message.answer(
            t("valid.name_exists", lang, name=f"<b>{_esc(name)}</b>"),
            reply_markup=keyboards.cancel_keyboard(lang),
        )
        return

    await state.update_data(provider_name=name)
    await state.set_state(ProviderStates.waiting_base_url)
    await message.answer(
        "\n".join(
            [
                t("title.add_provider_2", lang),
                texts.SEPARATOR,
                t("field.name", lang, value=f"<b>{_esc(name)}</b>"),
                "",
                t(
                    "prompt.provider_base_url",
                    lang,
                    ex1=code("https://api.openai.com"),
                    ex2=code("https://api.deepseek.com/v1"),
                ),
            ]
        ),
        reply_markup=keyboards.cancel_keyboard(lang),
    )


@router.message(ProviderStates.waiting_base_url, F.text)
async def msg_provider_base_url(
    message: Message, state: FSMContext, lang: str = "en"
) -> None:
    try:
        base_url = normalize_base_url(message.text or "")
    except ValueError as exc:
        await message.answer(
            t(
                "valid.url_invalid",
                lang,
                error=_esc(str(exc)),
                example=code("https://api.openai.com"),
            ),
            reply_markup=keyboards.cancel_keyboard(lang),
        )
        return

    data = await state.get_data()
    name = data.get("provider_name", "Provider")

    async with session_scope() as session:
        try:
            provider = await ProviderRepository(session).create(
                name=name, base_url=base_url
            )
        except RepositoryError as exc:
            await state.clear()
            await message.answer(
                f"❌ {_esc(str(exc))}",
                reply_markup=keyboards.main_menu_keyboard(lang),
            )
            return
        provider_id = provider.id

    await state.clear()
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)

    await message.answer(
        texts.provider_detail_text(provider, lang),
        reply_markup=keyboards.provider_detail_keyboard(provider, lang),
    )


# ── view / toggle / delete ────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "view"))
async def cb_view_provider(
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
    await _edit(
        callback,
        texts.provider_detail_text(provider, lang),
        keyboards.provider_detail_keyboard(provider, lang),
    )
    await callback.answer()


@router.callback_query(ProviderCB.filter(F.action == "toggle"))
async def cb_toggle_provider(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        repo = ProviderRepository(session)
        provider = await repo.get(callback_data.provider_id)
        if provider is None:
            await callback.answer(t("common.not_found_provider", lang), show_alert=True)
            return
        await repo.set_active(provider.id, not provider.is_active)
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
    await _edit(
        callback,
        texts.provider_detail_text(provider, lang),
        keyboards.provider_detail_keyboard(provider, lang),
    )
    await callback.answer(
        t(
            "btn.provider_activated" if provider.is_active else "btn.provider_deactivated",
            lang,
        )
    )


@router.callback_query(ProviderCB.filter(F.action == "delete"))
async def cb_delete_provider(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await _edit(
        callback,
        "\n".join(
            [
                t("title.delete_provider_confirm", lang),
                texts.SEPARATOR,
                f"<b>{_esc(provider.name)}</b>",
                code(provider.base_url),
                "",
                t(
                    "text.delete_provider_confirm",
                    lang,
                    keys=len(provider.keys),
                    models=len(provider.models),
                ),
            ]
        ),
        keyboards.confirm_delete_provider_keyboard(provider.id, lang),
    )
    await callback.answer()


@router.callback_query(ProviderCB.filter(F.action == "delete_yes"))
async def cb_delete_provider_confirm(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        deleted = await ProviderRepository(session).delete(callback_data.provider_id)
    async with session_scope() as session:
        providers = await ProviderRepository(session).list_all()
    await _edit(
        callback,
        (
            t("btn.provider_deleted", lang)
            if deleted
            else t("btn.provider_already_gone", lang)
        )
        + "\n\n"
        + texts.providers_list_text(providers, lang),
        keyboards.providers_keyboard(providers, lang),
    )
    await callback.answer(
        t("common.deleted", lang) if deleted else t("common.not_found", lang)
    )


# ── edit base url ─────────────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "edit_url"))
async def cb_edit_url(
    callback: CallbackQuery,
    callback_data: ProviderCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await state.set_state(ProviderStates.waiting_edit_base_url)
    await state.update_data(provider_id=provider.id)
    await _edit(
        callback,
        "\n".join(
            [
                t("title.edit_base_url", lang),
                texts.SEPARATOR,
                t("field.current", lang, value=code(provider.base_url)),
                "",
                t("prompt.new_base_url", lang),
            ]
        ),
        keyboards.back_keyboard("view", provider.id, lang),
    )
    await callback.answer()


@router.message(ProviderStates.waiting_edit_base_url, F.text)
async def msg_edit_base_url(
    message: Message, state: FSMContext, lang: str = "en"
) -> None:
    try:
        base_url = normalize_base_url(message.text or "")
    except ValueError as exc:
        await message.answer(
            t("valid.url_invalid_short", lang, error=_esc(str(exc))),
            reply_markup=keyboards.cancel_keyboard(lang),
        )
        return

    data = await state.get_data()
    provider_id = data.get("provider_id")
    await state.clear()

    async with session_scope() as session:
        await ProviderRepository(session).update(provider_id, base_url=base_url)
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)

    await message.answer(
        t("btn.base_url_updated", lang)
        + "\n\n"
        + texts.provider_detail_text(provider, lang),
        reply_markup=keyboards.provider_detail_keyboard(provider, lang),
    )


# ── proxy ─────────────────────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "proxy"))
async def cb_proxy(
    callback: CallbackQuery,
    callback_data: ProviderCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await state.set_state(ProviderStates.waiting_edit_proxy)
    await state.update_data(provider_id=provider.id)
    await _edit(
        callback,
        "\n".join(
            [
                t("title.provider_proxy", lang),
                texts.SEPARATOR,
                t(
                    "field.current",
                    lang,
                    value=(
                        code(provider.proxy_url)
                        if provider.proxy_url
                        else t("common.direct", lang)
                    ),
                ),
                "",
                t(
                    "prompt.provider_proxy",
                    lang,
                    http=code("http://…"),
                    https=code("https://…"),
                    socks=code("socks5://…"),
                    none=code("none"),
                ),
            ]
        ),
        keyboards.back_keyboard("view", provider.id, lang),
    )
    await callback.answer()


@router.message(ProviderStates.waiting_edit_proxy, F.text)
async def msg_edit_proxy(message: Message, state: FSMContext, lang: str = "en") -> None:
    raw = (message.text or "").strip()
    try:
        proxy_url = normalize_proxy_url(raw)
    except ValueError as exc:
        await message.answer(
            f"⚠️ {_esc(str(exc))}", reply_markup=keyboards.cancel_keyboard(lang)
        )
        return

    data = await state.get_data()
    provider_id = data.get("provider_id")
    await state.clear()

    async with session_scope() as session:
        await ProviderRepository(session).update(provider_id, proxy_url=proxy_url)
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)

    await message.answer(
        t("btn.proxy_updated", lang)
        + "\n\n"
        + texts.provider_detail_text(provider, lang),
        reply_markup=keyboards.provider_detail_keyboard(provider, lang),
    )


# ── routing strategy ──────────────────────────────────────────
@router.callback_query(ProviderCB.filter(F.action == "strategy"))
async def cb_strategy(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await _edit(
        callback,
        "\n".join(
            [
                t("title.routing_mode", lang),
                texts.SEPARATOR,
                t("field.provider", lang, value=f"<b>{_esc(provider.name)}</b>"),
                t(
                    "field.current",
                    lang,
                    value=f"<b>{_esc(texts.strategy_label(provider.strategy, lang))}</b>",
                ),
                "",
                t("text.strategy_help", lang),
            ]
        ),
        keyboards.strategy_keyboard(provider, lang),
    )
    await callback.answer()


@router.callback_query(
    ProviderCB.filter(F.action.in_({"set_strategy_seq", "set_strategy_rr"}))
)
async def cb_set_strategy(
    callback: CallbackQuery, callback_data: ProviderCB, lang: str = "en"
) -> None:
    strategy = (
        RoutingStrategy.SEQUENTIAL
        if callback_data.action == "set_strategy_seq"
        else RoutingStrategy.ROUND_ROBIN
    )
    async with session_scope() as session:
        repo = ProviderRepository(session)
        provider = await repo.get(callback_data.provider_id)
        if provider is None:
            await callback.answer(t("common.not_found_provider", lang), show_alert=True)
            return
        await repo.set_strategy(provider.id, strategy)
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)

    await _edit(
        callback,
        t("btn.routing_updated", lang)
        + "\n\n"
        + texts.provider_detail_text(provider, lang),
        keyboards.provider_detail_keyboard(provider, lang),
    )
    await callback.answer(
        t("btn.mode_set", lang, mode=texts.strategy_label(strategy, lang))
    )
