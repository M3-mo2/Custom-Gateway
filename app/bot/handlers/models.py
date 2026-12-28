"""Model management: add, inspect, toggle, delete and the live tester."""

from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.callbacks import ModelCB, ProviderCB
from app.bot.i18n import code, escape as _esc, t
from app.bot.states import ModelStates
from app.core.tester import TEST_PROMPT, test_model
from app.database.repository import ModelRepository, ProviderRepository
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="models")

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
@router.callback_query(ProviderCB.filter(F.action == "models"))
async def cb_models(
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
        models = await ModelRepository(session).list_for_provider(provider.id)

    await _edit(
        callback,
        texts.models_list_text(provider, models, lang),
        keyboards.models_keyboard(provider, models, lang),
    )
    await callback.answer()


# ── add models ────────────────────────────────────────────────
@router.callback_query(ModelCB.filter(F.action == "add"))
async def cb_add_models(
    callback: CallbackQuery,
    callback_data: ModelCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return

    await state.set_state(ModelStates.waiting_model_ids)
    await state.update_data(provider_id=provider.id)
    await _edit(
        callback,
        "\n".join(
            [
                t("title.add_models", lang),
                texts.SEPARATOR,
                t("field.provider", lang, value=f"<b>{_esc(provider.name)}</b>"),
                "",
                t(
                    "prompt.add_models",
                    lang,
                    example=code(
                        "gpt-4o\ngpt-4o-mini\nclaude-3-5-sonnet\ndeepseek-chat"
                    ),
                    model=code("model"),
                ),
            ]
        ),
        keyboards.cancel_keyboard(lang),
    )
    await callback.answer()


@router.message(ModelStates.waiting_model_ids, F.text)
async def msg_add_models(message: Message, state: FSMContext, lang: str = "en") -> None:
    parts = [p for p in _SPLIT_RE.split((message.text or "").strip()) if p]
    if not parts:
        await message.answer(
            t("valid.no_models", lang), reply_markup=keyboards.cancel_keyboard(lang)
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
        added, skipped = await ModelRepository(session).add_models(
            provider_id=provider_id, model_ids=parts
        )
        added_count = len(added)
        skipped_count = len(skipped)

    await state.clear()
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        models = await ModelRepository(session).list_for_provider(provider_id)

    await message.answer(
        texts.models_added_text(added_count, skipped_count, provider, lang)
        + "\n\n"
        + texts.models_list_text(provider, models, lang),
        reply_markup=keyboards.models_keyboard(provider, models, lang),
    )


# ── view one model ────────────────────────────────────────────
@router.callback_query(ModelCB.filter(F.action == "view"))
async def cb_view_model(
    callback: CallbackQuery, callback_data: ModelCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        model = await ModelRepository(session).get(callback_data.model_pk)
    if provider is None or model is None:
        await callback.answer(t("common.not_found_model", lang), show_alert=True)
        return
    await _edit(
        callback,
        texts.model_detail_text(model, provider, lang),
        keyboards.model_detail_keyboard(model, provider.id, lang),
    )
    await callback.answer()


# ── toggle / delete ───────────────────────────────────────────
@router.callback_query(ModelCB.filter(F.action == "toggle"))
async def cb_toggle_model(
    callback: CallbackQuery, callback_data: ModelCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        repo = ModelRepository(session)
        model = await repo.get(callback_data.model_pk)
        if model is None:
            await callback.answer(t("common.not_found_model", lang), show_alert=True)
            return
        await repo.set_active(model.id, not model.is_active)
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        model = await ModelRepository(session).get(callback_data.model_pk)
    await _edit(
        callback,
        texts.model_detail_text(model, provider, lang),
        keyboards.model_detail_keyboard(model, provider.id, lang),
    )
    await callback.answer(
        t("btn.model_enabled" if model.is_active else "btn.model_disabled", lang)
    )


@router.callback_query(ModelCB.filter(F.action == "delete"))
async def cb_delete_model(
    callback: CallbackQuery, callback_data: ModelCB, lang: str = "en"
) -> None:
    async with session_scope() as session:
        await ModelRepository(session).delete(callback_data.model_pk)
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        models = await ModelRepository(session).list_for_provider(
            callback_data.provider_id
        )
    if provider is None:
        await callback.answer(t("common.not_found_provider", lang), show_alert=True)
        return
    await _edit(
        callback,
        t("text.model_deleted_msg", lang)
        + "\n\n"
        + texts.models_list_text(provider, models, lang),
        keyboards.models_keyboard(provider, models, lang),
    )
    await callback.answer(t("btn.model_deleted", lang))


# ── live tester ───────────────────────────────────────────────
@router.callback_query(ModelCB.filter(F.action == "test"))
async def cb_test_model(
    callback: CallbackQuery, callback_data: ModelCB, lang: str = "en"
) -> None:
    """Send a real request through the routing engine and report the result."""
    await callback.answer(t("prompt.proxy_test_running", lang))

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        model = await ModelRepository(session).get(callback_data.model_pk)
    if provider is None or model is None:
        await callback.answer(t("common.not_found_model", lang), show_alert=True)
        return

    if callback.message is not None:
        try:
            await callback.message.edit_text(
                "\n".join(
                    [
                        t("text.testing_model", lang, model=_esc(model.model_id)),
                        texts.SEPARATOR,
                        t("field.provider", lang, value=f"<b>{_esc(provider.name)}</b>"),
                        t("text.testing_prompt", lang, prompt=code(TEST_PROMPT)),
                    ]
                ),
                reply_markup=None,
            )
        except Exception:
            pass

    result = await test_model(callback_data.model_pk)

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        model = await ModelRepository(session).get(callback_data.model_pk)

    if model is None or provider is None:
        if callback.message is not None:
            await callback.message.answer(texts.test_result_text(result, lang))
        return

    await _edit(
        callback,
        texts.test_result_text(result, lang),
        keyboards.model_detail_keyboard(model, provider.id, lang),
    )
