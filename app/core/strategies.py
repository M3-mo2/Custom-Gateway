"""Key-selection strategies (Strategy pattern).

A strategy decides *which* healthy key to try next for a provider. New
algorithms (weighted, least-used, latency-based, …) can be added by
subclassing :class:`KeySelectionStrategy` and registering it — the routing
engine never needs to change.
"""

from __future__ import annotations

import logging
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.core.utils import humanize_seconds
from app.database.models import ApiKey, KeyStatus, Provider, RoutingStrategy, utcnow

logger = logging.getLogger(__name__)

_PROVIDER_MESSAGE_RE = re.compile(r'"message"\s*:\s*"([^"]+)"')


def _provider_reason(last_error: str | None) -> str | None:
    """Extract the provider's human message from a stored upstream error."""
    if not last_error:
        return None
    match = _PROVIDER_MESSAGE_RE.search(last_error)
    if match:
        return match.group(1)[:200]
    return None

#: Machine-readable root-cause categories surfaced to the bot.
CAUSE_MISSING_KEYS = "missing_keys"
CAUSE_API_KEY = "api_key"
CAUSE_PROXY = "proxy"


@dataclass(slots=True)
class KeyRejection:
    """Why one API key was skipped by :func:`is_usable`."""

    key_id: int
    cause: str
    code: str
    detail: str
    cooldown_seconds: int | None = None
    proxy_id: int | None = None


@dataclass(slots=True)
class RoutingDiagnosis:
    """Aggregated root-cause report for a provider with no usable keys."""

    cause: str
    summary: str
    details: list[str] = field(default_factory=list)
    key_id: int | None = None
    proxy_id: int | None = None
    cooldown_seconds: int | None = None


def _proxy_rejection(key: ApiKey) -> KeyRejection | None:
    """Check the proxy permanently bound to ``key``, if any."""
    proxy_id = getattr(key, "proxy_id", None)
    if proxy_id is None:
        return None
    proxy = getattr(key, "proxy", None)
    if proxy is None:
        return KeyRejection(
            key_id=key.id,
            cause=CAUSE_PROXY,
            code="proxy_missing",
            detail=f"Proxy #{proxy_id} missing (bound to key #{key.id})",
            proxy_id=proxy_id,
        )
    last_error = (proxy.last_error or "").strip()
    failed_check = getattr(proxy, "last_check_ok", None) is False
    # ``last_error`` holds the most recent proxy failure and is cleared by a
    # successful proxy request or a successful proxy check, so any current
    # error means the bound proxy is still failing regardless of old successes.
    if failed_check or last_error:
        reason = last_error or "last proxy check failed"
        return KeyRejection(
            key_id=key.id,
            cause=CAUSE_PROXY,
            code="proxy_failing",
            detail=f"Proxy #{proxy_id} failed: {reason} (bound to key #{key.id})",
            proxy_id=proxy_id,
        )
    return None


def rejection_for_key(
    key: ApiKey, now=None, *, ignore_cooldown: bool = False
) -> KeyRejection | None:
    """Return the specific reason ``key`` cannot be used right now, if any.

    ``ignore_cooldown`` lets a manual model test bypass an RATE_LIMITED
    cooldown and perform a real upstream request instead of being blocked.
    """
    now = now or utcnow()
    if key.status == KeyStatus.FAILED:
        return KeyRejection(
            key_id=key.id,
            cause=CAUSE_API_KEY,
            code="key_failed",
            detail=f"Key #{key.id} marked as FAILED",
        )
    if key.status != KeyStatus.ACTIVE:
        # Proxy failures are usually the root cause of a cooldown right after
        # an upstream/proxy error, so report them ahead of the cooldown.
        proxy_issue = _proxy_rejection(key)
        if proxy_issue is not None:
            return proxy_issue
        if key.status == KeyStatus.RATE_LIMITED:
            if ignore_cooldown:
                return None
            if key.cooldown_until is not None and key.cooldown_until > now:
                remaining = max(
                    1, math.ceil((key.cooldown_until - now).total_seconds())
                )
                detail = (
                    f"Key #{key.id} rate-limited "
                    f"(cooldown {humanize_seconds(remaining)} remaining)"
                )
                reason = _provider_reason(key.last_error)
                if reason:
                    detail += f" — {reason}"
                return KeyRejection(
                    key_id=key.id,
                    cause=CAUSE_API_KEY,
                    code="key_rate_limited",
                    detail=detail,
                    cooldown_seconds=remaining,
                )
            if key.cooldown_until is None:
                return KeyRejection(
                    key_id=key.id,
                    cause=CAUSE_API_KEY,
                    code="key_rate_limited",
                    detail=f"Key #{key.id} rate-limited (no cooldown set)",
                )
            # Cooldown elapsed — eligible again; still check for a dead proxy.
            return _proxy_rejection(key)
        status = getattr(key.status, "value", key.status)
        return KeyRejection(
            key_id=key.id,
            cause=CAUSE_API_KEY,
            code="key_inactive",
            detail=f"Key #{key.id} is {status}",
        )
    # ACTIVE key: still unusable when its bound proxy is dead/failing.
    return _proxy_rejection(key)


def is_usable(key: ApiKey, now=None, *, ignore_cooldown: bool = False) -> bool:
    """Whether a key may currently be selected for a request."""
    return rejection_for_key(key, now=now, ignore_cooldown=ignore_cooldown) is None


def diagnose_provider(
    provider: Provider,
    exclude_ids: set[int] | None = None,
    now=None,
    *,
    ignore_cooldown: bool = False,
) -> RoutingDiagnosis:
    """Explain exactly why a provider currently has no selectable API key."""
    exclude_ids = exclude_ids or set()
    keys = [key for key in (provider.keys or []) if key.id not in exclude_ids]
    if not keys:
        return RoutingDiagnosis(
            cause=CAUSE_MISSING_KEYS,
            summary=f"No keys linked to provider '{provider.name}'",
        )
    now = now or utcnow()
    rejections = [
        rejection
        for key in keys
        if (
            rejection := rejection_for_key(
                key, now, ignore_cooldown=ignore_cooldown
            )
        )
        is not None
    ]
    if not rejections:
        return RoutingDiagnosis(
            cause=CAUSE_API_KEY,
            summary=f"No healthy API key available for provider '{provider.name}'",
        )
    causes = {rejection.cause for rejection in rejections}
    cause = CAUSE_PROXY if causes == {CAUSE_PROXY} else CAUSE_API_KEY
    details = [rejection.detail for rejection in rejections]
    primary = next(
        (rejection for rejection in rejections if rejection.cause == cause),
        rejections[0],
    )
    return RoutingDiagnosis(
        cause=cause,
        summary="No healthy API key available: " + "; ".join(details),
        details=details,
        key_id=primary.key_id,
        proxy_id=primary.proxy_id,
        cooldown_seconds=primary.cooldown_seconds,
    )


class KeySelectionStrategy(ABC):
    """Base class for key selection strategies."""

    name: str = "base"

    @abstractmethod
    def order(
        self,
        provider: Provider,
        exclude_ids: set[int] | None = None,
        *,
        ignore_cooldown: bool = False,
    ) -> list[ApiKey]:
        """Return the ordered list of candidate keys for one request."""

    @abstractmethod
    def advance(self, provider: Provider, used_key: ApiKey) -> None:
        """Update provider state after a key was selected (e.g. cursor move)."""


class SequentialStrategy(KeySelectionStrategy):
    """Pin all traffic to the first healthy key; fail over on error."""

    name = RoutingStrategy.SEQUENTIAL.value

    def order(
        self,
        provider: Provider,
        exclude_ids: set[int] | None = None,
        *,
        ignore_cooldown: bool = False,
    ) -> list[ApiKey]:
        exclude_ids = exclude_ids or set()
        now = utcnow()
        candidates = [
            key
            for key in provider.keys
            if key.id not in exclude_ids
            and is_usable(key, now, ignore_cooldown=ignore_cooldown)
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

    def order(
        self,
        provider: Provider,
        exclude_ids: set[int] | None = None,
        *,
        ignore_cooldown: bool = False,
    ) -> list[ApiKey]:
        exclude_ids = exclude_ids or set()
        now = utcnow()
        usable = [
            key
            for key in provider.keys
            if key.id not in exclude_ids
            and is_usable(key, now, ignore_cooldown=ignore_cooldown)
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
