"""Model management: add, inspect, toggle, delete and the live tester."""

from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.callbacks import ModelCB, ProviderCB, TestCB
from app.bot.i18n import code, escape as _esc, t
from app.bot.states import ModelStates
from app.core.tester import (
    TEST_PROMPT,
    TestResult,
    test_model,
    verify_proxy_with_model,
)
from app.core.utils import mask_key
from app.database.repository import (
    ApiKeyRepository,
    ModelRepository,
    ProviderRepository,
    ProxyRepository,
)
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
        keyboards.test_result_keyboard(result, model, provider.id, lang),
    )


# ── proxy recovery picker (from a proxy-caused test failure) ──
PROXY_PICK_PAGE_SIZE = 8


def _proxy_is_healthy(proxy) -> bool:
    return proxy.last_check_ok is not False and not (proxy.last_error or "").strip()


@router.callback_query(TestCB.filter(F.action == "noop"))
async def cb_test_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(TestCB.filter(F.action == "proxy_pick"))
async def cb_proxy_pick(
    callback: CallbackQuery,
    callback_data: TestCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    """Show healthy available proxies to replace a failing bound proxy."""
    await state.clear()
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        model = await ModelRepository(session).get(callback_data.model_pk)
        key = await ApiKeyRepository(session).get(callback_data.key_id)
        current = None
        if key is not None and key.proxy_id is not None:
            current = await ProxyRepository(session).get(key.proxy_id)
        available = await ProxyRepository(session).list_available()
    if provider is None or model is None or key is None:
        await callback.answer(t("common.not_found_model", lang), show_alert=True)
        return

    healthy = [proxy for proxy in available if _proxy_is_healthy(proxy)]
    skipped = len(available) - len(healthy)
    total = len(healthy)
    total_pages = max(1, (total + PROXY_PICK_PAGE_SIZE - 1) // PROXY_PICK_PAGE_SIZE)
    page = min(max(0, callback_data.page), total_pages - 1)
    start = page * PROXY_PICK_PAGE_SIZE
    page_items = healthy[start : start + PROXY_PICK_PAGE_SIZE]

    await _edit(
        callback,
        texts.proxy_picker_text(
            provider,
            key,
            current,
            healthy_total=total,
            skipped=skipped,
            page=page,
            total_pages=total_pages,
            lang=lang,
        ),
        keyboards.proxy_picker_keyboard(
            page_items,
            model_pk=model.id,
            provider_id=provider.id,
            key_id=key.id,
            page=page,
            total_pages=total_pages,
            lang=lang,
        ),
    )
    await callback.answer()


@router.callback_query(TestCB.filter(F.action == "proxy_try"))
async def cb_proxy_try(
    callback: CallbackQuery,
    callback_data: TestCB,
    lang: str = "en",
) -> None:
    """Verify a candidate proxy end-to-end, bind it, then retest the model."""
    await callback.answer(t("prompt.proxy_verify_running", lang))

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(callback_data.provider_id)
        model = await ModelRepository(session).get(callback_data.model_pk)
        key = await ApiKeyRepository(session).get(callback_data.key_id)
        proxy = await ProxyRepository(session).get(callback_data.proxy_id)
    if provider is None or model is None or key is None:
        await callback.answer(t("common.not_found_model", lang), show_alert=True)
        return
    if proxy is None or proxy.assigned_key_id not in (None, key.id):
        await callback.answer(t("common.not_found_proxy", lang), show_alert=True)
        return

    await _edit(
        callback,
        texts.proxy_verify_running_text(proxy, key, provider, lang),
        None,
    )

    from app.bot.handlers.proxies import check_proxy

    ok, _latency_ms, detail = await check_proxy(proxy.url)
    if not ok:
        async with session_scope() as session:
            await ProxyRepository(session).record_check(
                proxy.id, ok=False, error=detail
            )
        await _edit(
            callback,
            texts.proxy_verify_failed_text(
                proxy,
                key,
                provider,
                stage="tunnel",
                detail=detail,
                lang=lang,
            ),
            keyboards.proxy_verify_failed_keyboard(
                model_pk=model.id,
                provider_id=provider.id,
                key_id=key.id,
                lang=lang,
            ),
        )
        return

    upstream_model_id = model.upstream_model_id or model.model_id
    ok, proxy_fault, detail, verify_latency_ms = await verify_proxy_with_model(
        base_url=provider.base_url,
        api_path=provider.api_path,
        api_key=key.key_value,
        model_id=model.model_id,
        upstream_model_id=upstream_model_id,
        proxy_url=proxy.url,
    )
    if not ok:
        async with session_scope() as session:
            repo = ProxyRepository(session)
            if proxy_fault:
                await repo.record_check(proxy.id, ok=False, error=detail)
            else:
                await repo.record_check(proxy.id, ok=True)
        await _edit(
            callback,
            texts.proxy_verify_failed_text(
                proxy,
                key,
                provider,
                stage="provider",
                detail=detail,
                lang=lang,
            ),
            keyboards.proxy_verify_failed_keyboard(
                model_pk=model.id,
                provider_id=provider.id,
                key_id=key.id,
                lang=lang,
            ),
        )
        return

    async with session_scope() as session:
        repo = ProxyRepository(session)
        await repo.record_check(proxy.id, ok=True)
        rebound, message = await repo.rebind_key_proxy(key.id, proxy.id)
    if not rebound:
        await _edit(
            callback,
            texts.proxy_verify_failed_text(
                proxy,
                key,
                provider,
                stage="provider",
                detail=message,
                lang=lang,
            ),
            keyboards.proxy_verify_failed_keyboard(
                model_pk=model.id,
                provider_id=provider.id,
                key_id=key.id,
                lang=lang,
            ),
        )
        return

    # The verification above was already a real successful model request;
    # reuse it so we do not fire a second immediate request (free tiers often
    # answer the second one with HTTP 429).
    async with session_scope() as session:
        await ModelRepository(session).record_test(
            model.id, ok=True, latency_ms=verify_latency_ms
        )
    result = TestResult(
        ok=True,
        model_id=model.model_id,
        provider_name=provider.name,
        status_code=200,
        latency_ms=verify_latency_ms,
        key_used=mask_key(key.key_value),
        response_text=(detail or "(empty response)")[:200],
    )
    prefix = t(
        "text.proxy_rebound_msg",
        lang,
        proxy=code(f"#{proxy.id} {proxy.host}:{proxy.port}"),
        key=code(mask_key(key.key_value)),
    )
    await _edit(
        callback,
        prefix + "\n\n" + texts.test_result_text(result, lang),
        keyboards.test_result_keyboard(result, model, provider.id, lang),
    )
