"""Inline keyboards for every bot screen (bilingual, RTL-aware).

Every button label comes from the i18n catalog via ``t(key, lang)``. Two-column
rows place the primary/confirm action first, so in Arabic (RTL) it renders on
the right and the cancel/back action on the left.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import (
    AdminCB,
    GatewayKeyCB,
    KeyCB,
    ModelCB,
    NavCB,
    ProviderCB,
    ProxyCB,
    TestCB,
)
from app.bot.i18n import t
from app.core.tester import TestResult
from app.core.utils import mask_key, status_dot
from app.database.models import (
    AdminUser,
    ApiKey,
    GatewayKey,
    Model,
    Provider,
    Proxy,
    RoutingStrategy,
)


def _btn(text: str, callback_data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback_data)


# ── shared ────────────────────────────────────────────────────
def cancel_keyboard(lang: str = "en", callback: str = "nav:home") -> InlineKeyboardMarkup:
    """A single ❌ Cancel button, present on every conversational step."""
    builder = InlineKeyboardBuilder()
    builder.row(_btn(t("common.cancel", lang), NavCB(action="cancel").pack()))
    return builder.as_markup()


def back_keyboard(
    action: str, provider_id: int = 0, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Back + Cancel pair used on intermediate screens.

    The primary action (Back) comes first so it sits on the right in RTL.
    """
    builder = InlineKeyboardBuilder()
    if provider_id:
        builder.row(
            _btn(
                t("common.back", lang),
                ProviderCB(action=action, provider_id=provider_id).pack(),
            ),
            _btn(t("common.cancel", lang), NavCB(action="cancel").pack()),
        )
    else:
        builder.row(
            _btn(t("common.back", lang), NavCB(action=action).pack()),
            _btn(t("common.cancel", lang), NavCB(action="cancel").pack()),
        )
    return builder.as_markup()


# ── main menu ─────────────────────────────────────────────────
def main_menu_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Root menu."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(t("menu.providers", lang), NavCB(action="providers").pack()),
        _btn(t("menu.gateway_keys", lang), NavCB(action="gateway_keys").pack()),
    )
    builder.row(
        _btn(t("menu.proxies", lang), NavCB(action="proxies").pack()),
        _btn(t("menu.dashboard", lang), NavCB(action="dashboard").pack()),
    )
    builder.row(
        _btn(t("menu.admins", lang), NavCB(action="admins").pack()),
        _btn(t("menu.gateway_info", lang), NavCB(action="gateway_info").pack()),
    )
    builder.row(
        _btn(t("menu.backup", lang), NavCB(action="backup").pack()),
        _btn(t("menu.language", lang), NavCB(action="language").pack()),
    )
    return builder.as_markup()


def backup_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """📦 Backup screen: take a snapshot now, or go back."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(t("menu.backup", lang), NavCB(action="backup_now").pack()),
        _btn(t("common.back", lang), NavCB(action="home").pack()),
    )
    return builder.as_markup()


def language_keyboard(current: str = "en", lang: str = "en") -> InlineKeyboardMarkup:
    """Language picker: ✅ marks the active language."""
    builder = InlineKeyboardBuilder()
    en_mark = "✅ " if current == "en" else ""
    ar_mark = "✅ " if current == "ar" else ""
    builder.row(
        _btn(f"{en_mark}{t('menu.lang_en', lang)}", NavCB(action="lang_en").pack()),
        _btn(f"{ar_mark}{t('menu.lang_ar', lang)}", NavCB(action="lang_ar").pack()),
    )
    builder.row(_btn(t("common.back", lang), NavCB(action="home").pack()))
    return builder.as_markup()


# ── providers ─────────────────────────────────────────────────
def providers_keyboard(
    providers: list[Provider], lang: str = "en"
) -> InlineKeyboardMarkup:
    """List of providers with status dots."""
    builder = InlineKeyboardBuilder()
    for provider in providers:
        dot = "🟢" if provider.is_active else "🔴"
        builder.row(
            _btn(
                f"{dot} {provider.name} · {len(provider.keys)}🔑 · {len(provider.models)}🧠",
                ProviderCB(action="view", provider_id=provider.id).pack(),
            )
        )
    builder.row(_btn(t("btn.add_provider", lang), ProviderCB(action="add").pack()))
    builder.row(_btn(t("common.back", lang), NavCB(action="home").pack()))
    return builder.as_markup()


def provider_detail_keyboard(
    provider: Provider, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Actions available for a single provider."""
    builder = InlineKeyboardBuilder()
    toggle_label = (
        t("btn.deactivate", lang) if provider.is_active else t("btn.activate", lang)
    )
    builder.row(
        _btn(
            t("btn.api_keys", lang),
            ProviderCB(action="keys", provider_id=provider.id).pack(),
        ),
        _btn(
            t("btn.models", lang),
            ProviderCB(action="models", provider_id=provider.id).pack(),
        ),
    )
    builder.row(
        _btn(
            t("btn.routing_mode", lang),
            ProviderCB(action="strategy", provider_id=provider.id).pack(),
        ),
        _btn(toggle_label, ProviderCB(action="toggle", provider_id=provider.id).pack()),
    )
    builder.row(
        _btn(
            t("btn.proxies", lang),
            ProviderCB(action="proxy_menu", provider_id=provider.id).pack(),
        )
    )
    builder.row(
        _btn(
            t("btn.edit_base_url", lang),
            ProviderCB(action="edit_url", provider_id=provider.id).pack(),
        ),
        _btn(
            t("btn.proxy", lang),
            ProviderCB(action="proxy", provider_id=provider.id).pack(),
        ),
    )
    builder.row(
        _btn(
            t("btn.delete_provider", lang),
            ProviderCB(action="delete", provider_id=provider.id).pack(),
        )
    )
    builder.row(_btn(t("common.back", lang), NavCB(action="providers").pack()))
    return builder.as_markup()


def confirm_delete_provider_keyboard(
    provider_id: int, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Two-step delete confirmation (confirm on the right in RTL)."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(
            t("btn.delete_yes", lang),
            ProviderCB(action="delete_yes", provider_id=provider_id).pack(),
        ),
        _btn(
            t("common.cancel", lang),
            ProviderCB(action="view", provider_id=provider_id).pack(),
        ),
    )
    return builder.as_markup()


def strategy_keyboard(provider: Provider, lang: str = "en") -> InlineKeyboardMarkup:
    """Routing-mode picker."""
    builder = InlineKeyboardBuilder()
    sequential = "✅ " if provider.strategy == RoutingStrategy.SEQUENTIAL else ""
    round_robin = "✅ " if provider.strategy == RoutingStrategy.ROUND_ROBIN else ""
    builder.row(
        _btn(
            f"{sequential}{t('strategy.sequential.btn', lang)}",
            ProviderCB(action="set_strategy_seq", provider_id=provider.id).pack(),
        )
    )
    builder.row(
        _btn(
            f"{round_robin}{t('strategy.round_robin.btn', lang)}",
            ProviderCB(action="set_strategy_rr", provider_id=provider.id).pack(),
        )
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ProviderCB(action="view", provider_id=provider.id).pack(),
        )
    )
    return builder.as_markup()


# ── API keys ──────────────────────────────────────────────────
def keys_keyboard(
    provider: Provider, keys: list[ApiKey], lang: str = "en"
) -> InlineKeyboardMarkup:
    """Key list with per-key health dots."""
    builder = InlineKeyboardBuilder()
    for key in keys:
        builder.row(
            _btn(
                f"{status_dot(key.status)} {mask_key(key.key_value)} · ⚠️{key.error_count}",
                KeyCB(action="view", key_id=key.id, provider_id=provider.id).pack(),
            )
        )
    builder.row(
        _btn(t("btn.add_keys", lang), KeyCB(action="add", provider_id=provider.id).pack())
    )
    builder.row(
        _btn(
            t("btn.reset_failed", lang),
            KeyCB(action="reset", provider_id=provider.id).pack(),
        )
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ProviderCB(action="view", provider_id=provider.id).pack(),
        )
    )
    return builder.as_markup()


def key_detail_keyboard(
    key: ApiKey, provider_id: int, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Actions for one key, including its sticky proxy binding."""
    builder = InlineKeyboardBuilder()
    if key.proxy_id is not None:
        builder.row(
            _btn(
                t("btn.unbind_proxy", lang),
                KeyCB(
                    action="unbind_proxy", key_id=key.id, provider_id=provider_id
                ).pack(),
            )
        )
    else:
        builder.row(
            _btn(
                t("btn.assign_proxy", lang),
                KeyCB(
                    action="assign_proxy", key_id=key.id, provider_id=provider_id
                ).pack(),
            )
        )
    builder.row(
        _btn(
            t("btn.reset_status", lang),
            KeyCB(action="reset_one", key_id=key.id, provider_id=provider_id).pack(),
        ),
        _btn(
            t("btn.delete_key", lang),
            KeyCB(action="delete", key_id=key.id, provider_id=provider_id).pack(),
        ),
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ProviderCB(action="keys", provider_id=provider_id).pack(),
        )
    )
    return builder.as_markup()


# ── models ────────────────────────────────────────────────────
def models_keyboard(
    provider: Provider, models: list[Model], lang: str = "en"
) -> InlineKeyboardMarkup:
    """Model list for a provider."""
    builder = InlineKeyboardBuilder()
    for model in models:
        dot = "🟢" if model.is_active else "🔴"
        builder.row(
            _btn(
                f"{dot} {model.model_id}",
                ModelCB(
                    action="view", model_pk=model.id, provider_id=provider.id
                ).pack(),
            )
        )
    builder.row(
        _btn(
            t("btn.add_models", lang),
            ModelCB(action="add", provider_id=provider.id).pack(),
        )
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ProviderCB(action="view", provider_id=provider.id).pack(),
        )
    )
    return builder.as_markup()


def model_detail_keyboard(
    model: Model, provider_id: int, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Actions for one model, including the live tester."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(
            t("btn.test_model", lang),
            ModelCB(action="test", model_pk=model.id, provider_id=provider_id).pack(),
        )
    )
    toggle_label = (
        t("btn.model_disable", lang) if model.is_active else t("btn.model_enable", lang)
    )
    builder.row(
        _btn(
            toggle_label,
            ModelCB(action="toggle", model_pk=model.id, provider_id=provider_id).pack(),
        ),
        _btn(
            t("btn.delete", lang),
            ModelCB(action="delete", model_pk=model.id, provider_id=provider_id).pack(),
        ),
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ProviderCB(action="models", provider_id=provider_id).pack(),
        )
    )
    return builder.as_markup()


def test_result_keyboard(
    result: TestResult,
    model: Model,
    provider_id: int,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    """Actions after a model test: recover from a bad proxy or retest."""
    builder = InlineKeyboardBuilder()
    if (
        not result.ok
        and result.failure_cause == "proxy"
        and result.key_id is not None
    ):
        builder.row(
            _btn(
                t("btn.choose_another_proxy", lang),
                TestCB(
                    action="proxy_pick",
                    model_pk=model.id,
                    provider_id=provider_id,
                    key_id=result.key_id,
                    page=0,
                ).pack(),
            )
        )
    builder.row(
        _btn(
            t("btn.test_again", lang),
            ModelCB(
                action="test", model_pk=model.id, provider_id=provider_id
            ).pack(),
        )
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ModelCB(
                action="view", model_pk=model.id, provider_id=provider_id
            ).pack(),
        )
    )
    return builder.as_markup()


def proxy_picker_keyboard(
    proxies: list[Proxy],
    *,
    model_pk: int,
    provider_id: int,
    key_id: int,
    page: int,
    total_pages: int,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    """Interactive candidate proxy list for replacing a failing proxy."""
    builder = InlineKeyboardBuilder()
    for proxy in proxies:
        builder.row(
            _btn(
                f"🟢 #{proxy.id} {proxy.host}:{proxy.port}",
                TestCB(
                    action="proxy_try",
                    model_pk=model_pk,
                    provider_id=provider_id,
                    key_id=key_id,
                    proxy_id=proxy.id,
                    page=page,
                ).pack(),
            )
        )

    if total_pages > 1:
        nav: list[InlineKeyboardButton] = []
        if page > 0:
            nav.append(
                _btn(
                    t("btn.prev", lang),
                    TestCB(
                        action="proxy_pick",
                        model_pk=model_pk,
                        provider_id=provider_id,
                        key_id=key_id,
                        page=page - 1,
                    ).pack(),
                )
            )
        nav.append(
            _btn(
                f"· {page + 1}/{total_pages} ·",
                TestCB(
                    action="noop",
                    model_pk=model_pk,
                    provider_id=provider_id,
                    key_id=key_id,
                ).pack(),
            )
        )
        if page < total_pages - 1:
            nav.append(
                _btn(
                    t("btn.next", lang),
                    TestCB(
                        action="proxy_pick",
                        model_pk=model_pk,
                        provider_id=provider_id,
                        key_id=key_id,
                        page=page + 1,
                    ).pack(),
                )
            )
        builder.row(*nav)

    builder.row(
        _btn(
            t("btn.refresh", lang),
            TestCB(
                action="proxy_pick",
                model_pk=model_pk,
                provider_id=provider_id,
                key_id=key_id,
                page=page,
            ).pack(),
        ),
        _btn(
            t("menu.proxies", lang),
            ProxyCB(action="menu").pack(),
        ),
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ModelCB(
                action="view", model_pk=model_pk, provider_id=provider_id
            ).pack(),
        )
    )
    return builder.as_markup()


def proxy_verify_failed_keyboard(
    *,
    model_pk: int,
    provider_id: int,
    key_id: int,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    """After a candidate fails verification: try another or go back."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(
            t("btn.choose_another_proxy", lang),
            TestCB(
                action="proxy_pick",
                model_pk=model_pk,
                provider_id=provider_id,
                key_id=key_id,
                page=0,
            ).pack(),
        )
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ModelCB(
                action="view", model_pk=model_pk, provider_id=provider_id
            ).pack(),
        )
    )
    return builder.as_markup()


# ── gateway keys ──────────────────────────────────────────────
def gateway_keys_keyboard(
    keys: list[GatewayKey], lang: str = "en"
) -> InlineKeyboardMarkup:
    """Unified gateway key management."""
    builder = InlineKeyboardBuilder()
    for key in keys:
        dot = "🟢" if key.is_active else "🔴"
        builder.row(
            _btn(
                f"{dot} {mask_key(key.key_value)} · {key.request_count} req",
                GatewayKeyCB(action="view", key_pk=key.id).pack(),
            )
        )
    builder.row(
        _btn(t("btn.generate_key", lang), GatewayKeyCB(action="create").pack())
    )
    builder.row(_btn(t("common.back", lang), NavCB(action="home").pack()))
    return builder.as_markup()


def gateway_key_detail_keyboard(
    key: GatewayKey, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Actions for one gateway key."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(
            t("btn.regenerate", lang),
            GatewayKeyCB(action="regenerate", key_pk=key.id).pack(),
        )
    )
    toggle_label = t("btn.model_disable", lang) if key.is_active else t("btn.model_enable", lang)
    builder.row(
        _btn(toggle_label, GatewayKeyCB(action="toggle", key_pk=key.id).pack()),
        _btn(t("btn.delete", lang), GatewayKeyCB(action="delete", key_pk=key.id).pack()),
    )
    builder.row(
        _btn(t("common.back", lang), NavCB(action="gateway_keys").pack())
    )
    return builder.as_markup()


# ── admins ────────────────────────────────────────────────────
def admins_keyboard(
    admins: list[AdminUser], lang: str = "en"
) -> InlineKeyboardMarkup:
    """Whitelist management: one row per admin with an explicit Remove button."""
    builder = InlineKeyboardBuilder()
    for admin in admins:
        role = "👑" if admin.is_super else "👤"
        if admin.is_super:
            builder.row(
                _btn(
                    f"{role} {admin.telegram_id} ({t('text.role_super_admin', lang)})",
                    AdminCB(action="noop", telegram_id=admin.telegram_id).pack(),
                )
            )
        else:
            builder.row(
                _btn(
                    f"{role} {admin.telegram_id}",
                    AdminCB(action="noop", telegram_id=admin.telegram_id).pack(),
                ),
                _btn(
                    t("btn.remove", lang),
                    AdminCB(action="remove", telegram_id=admin.telegram_id).pack(),
                ),
            )
    builder.row(_btn(t("btn.add_admin", lang), AdminCB(action="add").pack()))
    builder.row(_btn(t("common.back", lang), NavCB(action="home").pack()))
    return builder.as_markup()


def dashboard_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Dashboard refresh + back."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(t("btn.refresh", lang), NavCB(action="dashboard").pack()),
        _btn(t("common.back", lang), NavCB(action="home").pack()),
    )
    return builder.as_markup()


def gateway_info_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Gateway info screen."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(t("menu.dashboard", lang), NavCB(action="dashboard").pack()),
        _btn(t("common.back", lang), NavCB(action="home").pack()),
    )
    return builder.as_markup()


# ── global proxy pool ─────────────────────────────────────────
def proxies_menu_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Root screen of the global proxy manager."""
    builder = InlineKeyboardBuilder()
    builder.row(_btn(t("btn.add_proxies", lang), ProxyCB(action="add").pack()))
    builder.row(
        _btn(t("btn.view_proxies", lang), ProxyCB(action="list", page=0).pack())
    )
    builder.row(
        _btn(t("btn.clear_unassigned", lang), ProxyCB(action="clear").pack())
    )
    builder.row(_btn(t("common.back", lang), NavCB(action="home").pack()))
    return builder.as_markup()


def proxy_list_keyboard(
    proxies: list[Proxy], page: int, total_pages: int, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Paginated proxy list; each row opens the proxy's detail screen."""
    builder = InlineKeyboardBuilder()
    for proxy in proxies:
        mark = "🔗" if proxy.assigned_key_id is not None else "🟢"
        builder.row(
            _btn(
                f"{mark} {proxy.host}:{proxy.port}",
                ProxyCB(action="view", proxy_id=proxy.id, page=page).pack(),
            )
        )

    if total_pages > 1:
        nav: list[InlineKeyboardButton] = []
        if page > 0:
            nav.append(
                _btn(
                    t("btn.prev", lang),
                    ProxyCB(action="list", page=page - 1).pack(),
                )
            )
        nav.append(
            _btn(f"· {page + 1}/{total_pages} ·", ProxyCB(action="noop").pack())
        )
        if page < total_pages - 1:
            nav.append(
                _btn(
                    t("btn.next", lang),
                    ProxyCB(action="list", page=page + 1).pack(),
                )
            )
        builder.row(*nav)

    builder.row(
        _btn(t("btn.add_proxies", lang), ProxyCB(action="add").pack()),
        _btn(t("common.back", lang), ProxyCB(action="menu").pack()),
    )
    return builder.as_markup()


def proxy_detail_keyboard(
    proxy: Proxy, page: int = 0, provider_id: int = 0, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Actions for one proxy: test, unbind, delete."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(
            t("btn.test_proxy", lang),
            ProxyCB(action="test", proxy_id=proxy.id, page=page).pack(),
        )
    )
    if proxy.assigned_key_id is not None:
        builder.row(
            _btn(
                t("btn.unbind_from_key", lang),
                ProxyCB(action="unbind", proxy_id=proxy.id, page=page).pack(),
            )
        )
    builder.row(
        _btn(
            t("btn.delete_proxy", lang),
            ProxyCB(action="delete", proxy_id=proxy.id, page=page).pack(),
        )
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ProxyCB(action="list", page=page).pack(),
        )
    )
    return builder.as_markup()


def proxy_clear_confirm_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Confirmation for clearing every unassigned proxy."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(t("btn.yes_clear", lang), ProxyCB(action="clear_yes").pack()),
        _btn(t("common.cancel", lang), ProxyCB(action="menu").pack()),
    )
    return builder.as_markup()


def proxy_protocol_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Protocol picker for bulk import (defaults to http)."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(t("btn.proto_http", lang), ProxyCB(action="proto_http").pack()),
        _btn(t("btn.proto_socks5", lang), ProxyCB(action="proto_socks5").pack()),
    )
    builder.row(_btn(t("common.cancel", lang), NavCB(action="cancel").pack()))
    return builder.as_markup()


# ── provider-level proxy controls ─────────────────────────────
def provider_proxy_keyboard(
    provider: Provider, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Auto-assign / unbind-all controls for a provider."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(
            t("btn.auto_assign", lang),
            ProviderCB(action="auto_proxy", provider_id=provider.id).pack(),
        )
    )
    builder.row(
        _btn(
            t("btn.unbind_all_provider", lang),
            ProviderCB(
                action="unbind_provider_proxies", provider_id=provider.id
            ).pack(),
        )
    )
    builder.row(
        _btn(
            t("common.back", lang),
            ProviderCB(action="view", provider_id=provider.id).pack(),
        )
    )
    return builder.as_markup()


def provider_unbind_confirm_keyboard(
    provider_id: int, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Confirmation before releasing every proxy of a provider."""
    builder = InlineKeyboardBuilder()
    builder.row(
        _btn(
            t("btn.yes_unbind_all", lang),
            ProviderCB(action="unbind_provider_yes", provider_id=provider_id).pack(),
        ),
        _btn(
            t("common.cancel", lang),
            ProviderCB(action="proxy_menu", provider_id=provider_id).pack(),
        ),
    )
    return builder.as_markup()


def key_proxy_keyboard(
    key: ApiKey, provider_id: int, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Per-key proxy controls shown on the key detail screen."""
    builder = InlineKeyboardBuilder()
    if key.proxy_id is not None:
        builder.row(
            _btn(
                t("btn.unbind_proxy", lang),
                KeyCB(
                    action="unbind_proxy", key_id=key.id, provider_id=provider_id
                ).pack(),
            )
        )
    else:
        builder.row(
            _btn(
                t("btn.assign_proxy", lang),
                KeyCB(
                    action="assign_proxy", key_id=key.id, provider_id=provider_id
                ).pack(),
            )
        )
    builder.row(
        _btn(
            t("common.back", lang),
            ProviderCB(action="keys", provider_id=provider_id).pack(),
        )
    )
    return builder.as_markup()
