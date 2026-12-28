"""Adapter registry — maps provider kinds to adapter instances."""

from __future__ import annotations

from app.core.adapters.base import ProviderAdapter, UpstreamError
from app.core.adapters.openai_compat import OpenAICompatibleAdapter

_ADAPTERS: dict[str, ProviderAdapter] = {
    OpenAICompatibleAdapter.name: OpenAICompatibleAdapter(),
}

#: Adapter used when a provider does not declare a specific kind.
DEFAULT_ADAPTER = OpenAICompatibleAdapter.name


def register_adapter(adapter: ProviderAdapter) -> None:
    """Register (or replace) an adapter implementation."""
    _ADAPTERS[adapter.name] = adapter


def get_adapter(name: str | None = None) -> ProviderAdapter:
    """Return the adapter for ``name``, defaulting to OpenAI-compatible."""
    key = (name or DEFAULT_ADAPTER).strip().lower()
    adapter = _ADAPTERS.get(key)
    if adapter is None:
        raise UpstreamError(
            f"Unknown provider adapter '{name}'", retryable=False, status_code=500
        )
    return adapter


def available_adapters() -> list[str]:
    """Names of all registered adapters."""
    return sorted(_ADAPTERS)
