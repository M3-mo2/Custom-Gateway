"""FSM states for the conversational bot flows."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class ProviderStates(StatesGroup):
    """Adding / editing providers."""

    waiting_name = State()
    waiting_base_url = State()
    waiting_proxy = State()
    waiting_edit_base_url = State()
    waiting_edit_proxy = State()


class KeyStates(StatesGroup):
    """Adding provider API keys."""

    waiting_keys = State()
    waiting_label = State()


class ModelStates(StatesGroup):
    """Adding provider models."""

    waiting_model_ids = State()
    waiting_upstream_id = State()


class AdminStates(StatesGroup):
    """Managing the Telegram admin whitelist."""

    waiting_admin_id = State()


class ProxyStates(StatesGroup):
    """Bulk-importing proxies into the global pool."""

    waiting_proxies = State()
    waiting_protocol = State()
