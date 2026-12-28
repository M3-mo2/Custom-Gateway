"""Global proxy pool management: bulk import, inventory, test, unbind, delete."""

from __future__ import annotations

import logging
import time

import httpx
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.callbacks import NavCB, ProxyCB
from app.bot.i18n import t
from app.bot.states import ProxyStates
from app.core.utils import count_block_duplicates, parse_proxy_lines
from app.database.repository import (
    ApiKeyRepository,
    ProviderRepository,
    ProxyRepository,
)
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="proxies")

#: Proxies shown per inventory page.
PAGE_SIZE = 8

#: Timeout for a single proxy connectivity check (seconds).
PROXY_TEST_TIMEOUT = 10.0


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


async def _key_label_map(proxies) -> dict[int, str]:
    """Map proxy id -> masked key label for the inventory listing."""
    from app.core.utils import mask_key

    labels: dict[int, str] = {}
    async with session_scope() as session:
        keys = ApiKeyRepository(session)
        for proxy in proxies:
            if proxy.assigned_key_id is None:
                continue
            key = await keys.get(proxy.assigned_key_id)
            labels[proxy.id] = mask_key(key.key_value) if key else "—"
    return labels


# ── global pool menu ──────────────────────────────────────────
@router.callback_query(NavCB.filter(F.action == "proxies"))
async def cb_proxies_menu(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.clear()
    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()
    await _edit(
        callback,
        texts.proxies_menu_text(counts, lang),
        keyboards.proxies_menu_keyboard(lang),
    )
    await callback.answer()


@router.callback_query(ProxyCB.filter(F.action == "menu"))
async def cb_proxy_menu(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.clear()
    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()
    await _edit(
        callback,
        texts.proxies_menu_text(counts, lang),
        keyboards.proxies_menu_keyboard(lang),
    )
    await callback.answer()


@router.callback_query(ProxyCB.filter(F.action == "noop"))
async def cb_proxy_noop(callback: CallbackQuery) -> None:
    await callback.answer()


# ── bulk add ──────────────────────────────────────────────────
@router.callback_query(ProxyCB.filter(F.action == "add"))
async def cb_proxy_add(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.set_state(ProxyStates.waiting_proxies)
    await state.update_data(default_protocol="http")
    await _edit(
        callback,
        texts.proxy_add_prompt("http", lang),
        keyboards.proxy_protocol_keyboard(lang),
    )
    await callback.answer()


@router.callback_query(ProxyCB.filter(F.action == "proto_http"))
async def cb_proxy_proto_http(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.update_data(default_protocol="http")
    await _edit(
        callback,
        texts.proxy_add_prompt("http", lang),
        keyboards.cancel_keyboard(lang),
    )
    await callback.answer(t("alert.proto_http", lang))


@router.callback_query(ProxyCB.filter(F.action == "proto_socks5"))
async def cb_proxy_proto_socks5(
    callback: CallbackQuery, state: FSMContext, lang: str = "en"
) -> None:
    await state.update_data(default_protocol="socks5")
    await _edit(
        callback,
        texts.proxy_add_prompt("socks5", lang),
        keyboards.cancel_keyboard(lang),
    )
    await callback.answer(t("alert.proto_socks5", lang))


@router.message(ProxyStates.waiting_proxies, F.text)
async def msg_proxy_add(message: Message, state: FSMContext, lang: str = "en") -> None:
    data = await state.get_data()
    default_protocol = data.get("default_protocol", "http")
    raw = message.text or ""

    parsed, invalid = parse_proxy_lines(raw, default_protocol)
    if not parsed and not invalid:
        await message.answer(
            t("valid.no_proxies", lang), reply_markup=keyboards.cancel_keyboard(lang)
        )
        return

    # Lines that repeat an earlier line in the same block are duplicates too.
    block_duplicates = count_block_duplicates(raw, default_protocol)

    async with session_scope() as session:
        added, duplicates = await ProxyRepository(session).add_proxies(parsed)

    await state.clear()
    summary = texts.proxy_import_result_text(
        added=len(added),
        duplicates=len(duplicates) + block_duplicates,
        invalid=len(invalid),
        invalid_samples=invalid,
        lang=lang,
    )

    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()

    await message.answer(
        summary + "\n\n" + texts.proxies_menu_text(counts, lang),
        reply_markup=keyboards.proxies_menu_keyboard(lang),
    )


# ── inventory ─────────────────────────────────────────────────
@router.callback_query(ProxyCB.filter(F.action == "list"))
async def cb_proxy_list(
    callback: CallbackQuery,
    callback_data: ProxyCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    await state.clear()
    page = max(0, callback_data.page)

    async with session_scope() as session:
        repo = ProxyRepository(session)
        all_proxies = await repo.list_all()

    total = len(all_proxies)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, total_pages - 1)
    start = page * PAGE_SIZE
    page_items = all_proxies[start : start + PAGE_SIZE]

    key_labels = await _key_label_map(page_items)

    await _edit(
        callback,
        texts.proxies_list_text(page_items, page, total_pages, total, key_labels, lang),
        keyboards.proxy_list_keyboard(page_items, page, total_pages, lang),
    )
    await callback.answer()


# ── detail / test / unbind / delete ───────────────────────────
@router.callback_query(ProxyCB.filter(F.action == "view"))
async def cb_proxy_view(
    callback: CallbackQuery,
    callback_data: ProxyCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    await state.clear()
    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(callback_data.proxy_id)
    if proxy is None:
        await callback.answer(t("common.not_found_proxy", lang), show_alert=True)
        return

    key_label: str | None = None
    provider_name: str | None = None
    if proxy.assigned_key_id is not None:
        from app.core.utils import mask_key

        async with session_scope() as session:
            key = await ApiKeyRepository(session).get(proxy.assigned_key_id)
            if key is not None:
                key_label = mask_key(key.key_value)
                provider = await ProviderRepository(session).get(key.provider_id)
                provider_name = provider.name if provider else None

    await _edit(
        callback,
        texts.proxy_detail_text(proxy, key_label, provider_name, lang),
        keyboards.proxy_detail_keyboard(proxy, page=callback_data.page, lang=lang),
    )
    await callback.answer()


@router.callback_query(ProxyCB.filter(F.action == "test"))
async def cb_proxy_test(
    callback: CallbackQuery, callback_data: ProxyCB, lang: str = "en"
) -> None:
    """Check that a proxy actually accepts connections."""
    await callback.answer(t("prompt.proxy_test_running", lang))

    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(callback_data.proxy_id)
    if proxy is None:
        await callback.answer(t("common.not_found_proxy", lang), show_alert=True)
        return

    ok, latency_ms, detail = await check_proxy(proxy.url)

    async with session_scope() as session:
        await ProxyRepository(session).record_check(
            proxy.id, ok=ok, error=None if ok else detail
        )
    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(callback_data.proxy_id)

    await _edit(
        callback,
        texts.proxy_test_result_text(proxy, ok, latency_ms, detail, lang),
        keyboards.proxy_detail_keyboard(proxy, page=callback_data.page, lang=lang),
    )


async def check_proxy(proxy_url: str) -> tuple[bool, int, str]:
    """Attempt a real connection through the proxy.

    Uses a lightweight ``GET`` to a well-known endpoint; any HTTP response
    proves the tunnel works, while a transport error means it does not.
    """
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(
            proxy=proxy_url, timeout=PROXY_TEST_TIMEOUT, follow_redirects=True
        ) as client:
            response = await client.get("http://api.ipify.org/?format=json")
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code < 400:
            return True, latency_ms, f"HTTP {response.status_code} — tunnel works"
        return False, latency_ms, f"HTTP {response.status_code} from proxy"
    except httpx.TimeoutException:
        return False, int((time.perf_counter() - started) * 1000), "Connection timed out"
    except httpx.HTTPError as exc:
        return False, int((time.perf_counter() - started) * 1000), f"{type(exc).__name__}: {exc}"


@router.callback_query(ProxyCB.filter(F.action == "unbind"))
async def cb_proxy_unbind(
    callback: CallbackQuery,
    callback_data: ProxyCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    async with session_scope() as session:
        repo = ProxyRepository(session)
        proxy = await repo.get(callback_data.proxy_id)
        if proxy is None:
            await callback.answer(t("common.not_found_proxy", lang), show_alert=True)
            return
        released = await repo.unbind_proxy(proxy.id)
    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(callback_data.proxy_id)

    await _edit(
        callback,
        (
            t("text.proxy_released_msg", lang)
            if released
            else t("text.proxy_already_free_msg", lang)
        )
        + "\n\n"
        + texts.proxy_detail_text(proxy, None, None, lang),
        keyboards.proxy_detail_keyboard(proxy, page=callback_data.page, lang=lang),
    )
    await callback.answer(
        t("alert.unbound", lang) if released else t("alert.already_free", lang)
    )


@router.callback_query(ProxyCB.filter(F.action == "delete"))
async def cb_proxy_delete(
    callback: CallbackQuery,
    callback_data: ProxyCB,
    state: FSMContext,
    lang: str = "en",
) -> None:
    async with session_scope() as session:
        deleted = await ProxyRepository(session).delete(callback_data.proxy_id)
    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()

    await _edit(
        callback,
        (
            t("text.proxy_deleted_msg", lang)
            if deleted
            else t("common.already_gone", lang)
        )
        + "\n\n"
        + texts.proxies_menu_text(counts, lang),
        keyboards.proxies_menu_keyboard(lang),
    )
    await callback.answer(
        t("common.deleted", lang) if deleted else t("common.not_found", lang)
    )


# ── clear unassigned ──────────────────────────────────────────
@router.callback_query(ProxyCB.filter(F.action == "clear"))
async def cb_proxy_clear(callback: CallbackQuery, lang: str = "en") -> None:
    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()

    if counts.get("available", 0) == 0:
        await callback.answer(t("alert.no_unassigned_proxies", lang), show_alert=True)
        return

    await _edit(
        callback,
        texts.proxy_clear_confirm_text(counts, lang),
        keyboards.proxy_clear_confirm_keyboard(lang),
    )
    await callback.answer()


@router.callback_query(ProxyCB.filter(F.action == "clear_yes"))
async def cb_proxy_clear_yes(callback: CallbackQuery, lang: str = "en") -> None:
    async with session_scope() as session:
        removed = await ProxyRepository(session).clear_available()
    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()

    await _edit(
        callback,
        t("text.proxy_cleared_msg", lang, count=removed)
        + "\n\n"
        + texts.proxies_menu_text(counts, lang),
        keyboards.proxies_menu_keyboard(lang),
    )
    await callback.answer(t("alert.removed_count", lang, count=removed))
