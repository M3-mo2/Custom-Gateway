"""Callback data factories for inline keyboards."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class NavCB(CallbackData, prefix="nav"):
    """Top-level navigation callbacks."""

    action: str


class ProviderCB(CallbackData, prefix="prov"):
    """Provider-level actions."""

    action: str
    provider_id: int = 0


class KeyCB(CallbackData, prefix="key"):
    """API key actions."""

    action: str
    key_id: int = 0
    provider_id: int = 0


class ModelCB(CallbackData, prefix="mdl"):
    """Model actions."""

    action: str
    model_pk: int = 0
    provider_id: int = 0


class GatewayKeyCB(CallbackData, prefix="gwk"):
    """Unified gateway key actions."""

    action: str
    key_pk: int = 0


class AdminCB(CallbackData, prefix="adm"):
    """Admin whitelist actions."""

    action: str
    telegram_id: int = 0


class TestCB(CallbackData, prefix="tst"):
    """Model test actions, including the proxy recovery picker."""

    action: str
    model_pk: int = 0
    provider_id: int = 0
    key_id: int = 0
    proxy_id: int = 0
    page: int = 0


class ProxyCB(CallbackData, prefix="prx"):
    """Global proxy pool actions."""

    action: str
    proxy_id: int = 0
    page: int = 0
    provider_id: int = 0
    key_id: int = 0
