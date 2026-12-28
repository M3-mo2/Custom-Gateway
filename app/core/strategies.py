"""Key-selection strategies (Strategy pattern).

A strategy decides *which* healthy key to try next for a provider. New
algorithms (weighted, least-used, latency-based, …) can be added by
subclassing :class:`KeySelectionStrategy` and registering it — the routing
engine never needs to change.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from app.database.models import ApiKey, KeyStatus, Provider, RoutingStrategy, utcnow

logger = logging.getLogger(__name__)


def is_usable(key: ApiKey, now=None) -> bool:
    """Whether a key may currently be selected for a request."""
    now = now or utcnow()
    if key.status == KeyStatus.ACTIVE:
        return True
    if key.status == KeyStatus.RATE_LIMITED:
        # Rate-limited keys become eligible again once the cooldown elapses.
        return key.cooldown_until is not None and key.cooldown_until <= now
    # FAILED keys require an explicit reset from the bot.
    return False


class KeySelectionStrategy(ABC):
    """Base class for key selection strategies."""

    name: str = "base"

    @abstractmethod
    def order(self, provider: Provider, exclude_ids: set[int] | None = None) -> list[ApiKey]:
        """Return the ordered list of candidate keys for one request."""

    @abstractmethod
    def advance(self, provider: Provider, used_key: ApiKey) -> None:
        """Update provider state after a key was selected (e.g. cursor move)."""


class SequentialStrategy(KeySelectionStrategy):
    """Pin all traffic to the first healthy key; fail over on error."""

    name = RoutingStrategy.SEQUENTIAL.value

    def order(self, provider: Provider, exclude_ids: set[int] | None = None) -> list[ApiKey]:
        exclude_ids = exclude_ids or set()
        now = utcnow()
        candidates = [
            key
            for key in provider.keys
            if key.id not in exclude_ids and is_usable(key, now)
        ]
        # Keep insertion order (primary key first) so failover walks the list.
        candidates.sort(key=lambda k: (k.consecutive_failures, k.id))
        return candidates

    def advance(self, provider: Provider, used_key: ApiKey) -> None:
        # Sequential mode has no cursor to move.
        return None


class RoundRobinStrategy(KeySelectionStrategy):
    """Rotate evenly across all healthy keys."""

    name = RoutingStrategy.ROUND_ROBIN.value

    def order(self, provider: Provider, exclude_ids: set[int] | None = None) -> list[ApiKey]:
        exclude_ids = exclude_ids or set()
        now = utcnow()
        usable = [
            key
            for key in provider.keys
            if key.id not in exclude_ids and is_usable(key, now)
        ]
        if not usable:
            return []
        usable.sort(key=lambda k: k.id)
        cursor = (provider.rr_cursor or 0) % len(usable)
        return usable[cursor:] + usable[:cursor]

    def advance(self, provider: Provider, used_key: ApiKey) -> None:
        """Move the cursor one slot past the key that was actually used.

        Called once per request (not per retry) so a failed key does not
        consume an extra rotation slot.
        """
        now = utcnow()
        usable = [key for key in provider.keys if is_usable(key, now)]
        if not usable:
            provider.rr_cursor = 0
            return
        usable.sort(key=lambda k: k.id)
        try:
            index = next(i for i, k in enumerate(usable) if k.id == used_key.id)
        except StopIteration:
            provider.rr_cursor = (provider.rr_cursor or 0) % len(usable)
            return
        provider.rr_cursor = (index + 1) % len(usable)


_STRATEGIES: dict[str, KeySelectionStrategy] = {
    RoutingStrategy.SEQUENTIAL.value: SequentialStrategy(),
    RoutingStrategy.ROUND_ROBIN.value: RoundRobinStrategy(),
}


def register_strategy(strategy: KeySelectionStrategy) -> None:
    """Register (or replace) a routing strategy."""
    _STRATEGIES[strategy.name] = strategy


def get_strategy(strategy: RoutingStrategy | str | None) -> KeySelectionStrategy:
    """Resolve the strategy object for a provider's configured mode."""
    value = getattr(strategy, "value", strategy) or RoutingStrategy.SEQUENTIAL.value
    return _STRATEGIES.get(str(value), _STRATEGIES[RoutingStrategy.SEQUENTIAL.value])


def available_strategies() -> list[str]:
    """Names of all registered strategies."""
    return sorted(_STRATEGIES)
