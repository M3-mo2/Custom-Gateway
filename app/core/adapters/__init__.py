"""Provider adapters package."""

from app.core.adapters.base import ChatResult, ProviderAdapter, UpstreamError
from app.core.adapters.openai_compat import OpenAICompatibleAdapter
from app.core.adapters.registry import (
    DEFAULT_ADAPTER,
    available_adapters,
    get_adapter,
    register_adapter,
)

__all__ = [
    "ChatResult",
    "DEFAULT_ADAPTER",
    "OpenAICompatibleAdapter",
    "ProviderAdapter",
    "UpstreamError",
    "available_adapters",
    "get_adapter",
    "register_adapter",
]
