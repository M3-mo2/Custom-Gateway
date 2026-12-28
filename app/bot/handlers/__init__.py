"""Router registration for the Telegram bot."""

from __future__ import annotations

from aiogram import Router

from app.bot.handlers import (
    admins,
    backup,
    gateway_keys,
    keys,
    models,
    navigation,
    provider_proxies,
    providers,
    proxies,
)


def build_root_router() -> Router:
    """Compose every feature router into one root router.

    Order matters: specific flows are registered before the catch-all
    fallback message handler in ``navigation``.
    """
    root = Router(name="root")
    # ``backup`` must come before ``navigation``: that router ends with a
    # catch-all text handler which would otherwise swallow /backup.
    root.include_router(backup.router)
    root.include_router(navigation.router)
    root.include_router(providers.router)
    root.include_router(keys.router)
    root.include_router(models.router)
    root.include_router(proxies.router)
    root.include_router(provider_proxies.router)
    root.include_router(gateway_keys.router)
    root.include_router(admins.router)
    return root


__all__ = ["build_root_router"]
