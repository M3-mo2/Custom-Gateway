"""Core layer: adapters, routing engine, strategies and model testing."""

from app.core.adapters import (
    ChatResult,
    OpenAICompatibleAdapter,
    ProviderAdapter,
    UpstreamError,
    available_adapters,
    get_adapter,
    register_adapter,
)
from app.core.routing import Attempt, RoutedResult, RoutingEngine, RoutingError, RouteTarget, engine
from app.core.strategies import (
    KeySelectionStrategy,
    RoundRobinStrategy,
    SequentialStrategy,
    available_strategies,
    get_strategy,
    is_usable,
    register_strategy,
)
from app.core.tester import TEST_PROMPT, TestResult, quick_validate_key, test_model
from app.core.utils import (
    humanize_seconds,
    mask_key,
    normalize_base_url,
    normalize_proxy_url,
    status_badge,
    status_dot,
    strategy_label,
    truncate,
)

__all__ = [
    "Attempt",
    "ChatResult",
    "KeySelectionStrategy",
    "OpenAICompatibleAdapter",
    "ProviderAdapter",
    "RoutedResult",
    "RouteTarget",
    "RoundRobinStrategy",
    "RoutingEngine",
    "RoutingError",
    "SequentialStrategy",
    "TEST_PROMPT",
    "TestResult",
    "UpstreamError",
    "available_adapters",
    "available_strategies",
    "engine",
    "get_adapter",
    "get_strategy",
    "humanize_seconds",
    "is_usable",
    "mask_key",
    "normalize_base_url",
    "normalize_proxy_url",
    "quick_validate_key",
    "register_adapter",
    "register_strategy",
    "status_badge",
    "status_dot",
    "strategy_label",
    "test_model",
    "truncate",
]
