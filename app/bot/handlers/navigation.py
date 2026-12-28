"""Navigation, dashboard, gateway info, language switcher and global commands."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.callbacks import NavCB
from app.bot.i18n import t
from app.database.models import KeyStatus
from app.database.repository import (
    AdminRepository,
    GatewayKeyRepository,
    ModelRepository,
    ProviderRepository,
    ProxyRepository,
    RequestLogRepository,
)
from app.database.session import session_scope

logger = logging.getLogger(__name__)

router = Router(name="navigation")


async def _edit_or_send(event: CallbackQuery | Message, text: str, markup) -> None:
    """Edit the existing message when possible, otherwise send a new one."""
    if isinstance(event, CallbackQuery) and event.message is not None:
        try:
            await event.message.edit_text(
                text, reply_markup=markup, disable_web_page_preview=True
            )
            return
        except Exception:  # message may be too old / unchanged
            pass
    if isinstance(event, Message):
        await event.answer(text, reply_markup=markup, disable_web_page_preview=True)
    elif isinstance(event, CallbackQuery) and event.message is not None:
        await event.message.answer(text, reply_markup=markup, disable_web_page_preview=True)


async def show_home(
    event: CallbackQuery | Message, telegram_id: int, lang: str = "en"
) -> None:
    """Render the main menu."""
    await _edit_or_send(
        event,
        texts.welcome_text(telegram_id, lang),
        keyboards.main_menu_keyboard(lang),
    )


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, lang: str = "en") -> None:
    await state.clear()
    await show_home(message, message.from_user.id, lang)


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, lang: str = "en") -> None:
    await state.clear()
    await show_home(message, message.from_user.id, lang)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, lang: str = "en") -> None:
    await state.clear()
    await message.answer(
        texts.cancelled_text(lang), reply_markup=keyboards.main_menu_keyboard(lang)
    )


@router.message(Command("help"))
async def cmd_help(message: Message, lang: str = "en") -> None:
    await message.answer(
        texts.help_text(lang), reply_markup=keyboards.main_menu_keyboard(lang)
    )


@router.message(Command("lang", "language"))
async def cmd_lang(message: Message, lang: str = "en") -> None:
    """Show the language picker."""
    await message.answer(
        texts.language_menu_text(lang, lang),
        reply_markup=keyboards.language_keyboard(lang, lang),
    )


@router.callback_query(NavCB.filter(F.action == "home"))
async def cb_home(callback: CallbackQuery, state: FSMContext, lang: str = "en") -> None:
    await state.clear()
    await show_home(callback, callback.from_user.id, lang)
    await callback.answer()


@router.callback_query(NavCB.filter(F.action == "cancel"))
async def cb_cancel(callback: CallbackQuery, state: FSMContext, lang: str = "en") -> None:
    await state.clear()
    await _edit_or_send(
        callback, texts.cancelled_text(lang), keyboards.main_menu_keyboard(lang)
    )
    await callback.answer(t("alert.cancelled", lang))


@router.callback_query(NavCB.filter(F.action == "noop"))
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()


# ── language switcher ─────────────────────────────────────────
@router.callback_query(NavCB.filter(F.action == "language"))
async def cb_language_menu(callback: CallbackQuery, lang: str = "en") -> None:
    await _edit_or_send(
        callback,
        texts.language_menu_text(lang, lang),
        keyboards.language_keyboard(lang, lang),
    )
    await callback.answer()


async def _switch_language(
    callback: CallbackQuery, new_lang: str, old_lang: str
) -> None:
    """Persist the new language and re-render the menu in it."""
    telegram_id = callback.from_user.id
    async with session_scope() as session:
        await AdminRepository(session).set_language(telegram_id, new_lang)

    await _edit_or_send(
        callback,
        texts.welcome_text(telegram_id, new_lang),
        keyboards.main_menu_keyboard(new_lang),
    )
    await callback.answer(
        t(f"menu.lang_switched_{new_lang}", new_lang), show_alert=True
    )


@router.callback_query(NavCB.filter(F.action == "lang_en"))
async def cb_lang_en(callback: CallbackQuery, lang: str = "en") -> None:
    await _switch_language(callback, "en", lang)


@router.callback_query(NavCB.filter(F.action == "lang_ar"))
async def cb_lang_ar(callback: CallbackQuery, lang: str = "en") -> None:
    await _switch_language(callback, "ar", lang)


@router.callback_query(NavCB.filter(F.action == "gateway_info"))
async def cb_gateway_info(callback: CallbackQuery, lang: str = "en") -> None:
    await _edit_or_send(
        callback,
        texts.gateway_info_text(lang),
        keyboards.gateway_info_keyboard(lang),
    )
    await callback.answer()


@router.callback_query(NavCB.filter(F.action == "dashboard"))
async def cb_dashboard(callback: CallbackQuery, lang: str = "en") -> None:
    async with session_scope() as session:
        providers = await ProviderRepository(session).list_all()
        models = await ModelRepository(session).list_active()
        gateway_keys = await GatewayKeyRepository(session).list_all()
        proxy_counts = await ProxyRepository(session).counts()
        logs = RequestLogRepository(session)
        stats = await logs.stats()
        recent = await logs.recent(limit=5)

        key_count = 0
        healthy = 0
        for provider in providers:
            for key in provider.keys:
                key_count += 1
                if key.status == KeyStatus.ACTIVE:
                    healthy += 1

        text = texts.dashboard_text(
            provider_count=len(providers),
            active_providers=sum(1 for p in providers if p.is_active),
            key_count=key_count,
            healthy_keys=healthy,
            model_count=len(models),
            gateway_key_count=len(gateway_keys),
            stats=stats,
            recent=recent,
            proxy_counts=proxy_counts,
            lang=lang,
        )

    await _edit_or_send(callback, text, keyboards.dashboard_keyboard(lang))
    await callback.answer(t("btn.refreshed", lang))


@router.message(StateFilter(None), F.text)
async def fallback_message(message: Message, lang: str = "en") -> None:
    """Any stray text outside a flow lands here — guide the user back to the menu."""
    await message.answer(
        t("help.fallback", lang),
        reply_markup=keyboards.main_menu_keyboard(lang),
    )
