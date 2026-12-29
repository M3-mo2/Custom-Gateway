"""Routing engine: model resolution, key selection, failover and retries."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from app.config import settings
from app.core.adapters import UpstreamError, get_adapter
from app.core.strategies import (
    CAUSE_PROXY,
    RoutingDiagnosis,
    diagnose_provider,
    get_strategy,
)
from app.core.thinking import has_thinking_fields, payload_variants
from app.core.utils import mask_key
from app.database.models import KeyStatus, Model, Provider
from app.database.repository import (
    ApiKeyRepository,
    ModelRepository,
    ProviderRepository,
    ProxyRepository,
)
from app.database.session import session_scope

logger = logging.getLogger(__name__)

_RETRY_IN_RE = re.compile(
    r"next request in\s+(?:(\d+)\s*h)?\s*(?:(\d+)\s*min)?\s*(?:(\d+)\s*s)?",
    re.IGNORECASE,
)
_RETRY_AFTER_RE = re.compile(r"retry[-_ ]after[^0-9]{0,12}(\d+)", re.IGNORECASE)


_INVALID_MODEL_RE = re.compile(
    r"(?:invalid|unknown|unsupported)\s+model(?:\s*id)?\s*[:=\-]?\s*['\"]?([^\s'\",}]+)",
    re.IGNORECASE,
)
_MODEL_ERROR_MARKERS = (
    "invalid model",
    "model id",
    "model_not_found",
    "model not found",
    "unknown model",
    "unsupported model",
    "model does not exist",
)
_PARAM_ERROR_MARKERS = (
    "thinking",
    "reasoning",
    "unsupported",
    "not support",
    "not allowed",
    "unknown",
    "unexpected",
    "unrecognized",
    "additional",
    "extra",
    "parameter",
    "param ",
    "field",
    "property",
    "invalid_request",
)


def _upstream_error_text(error: UpstreamError) -> str:
    return " ".join(part for part in (error.body or "", error.message or "") if part)


def _extract_upstream_message(error: UpstreamError) -> str:
    """Pull the human-readable message out of an upstream error body."""
    body = (error.body or "").strip()
    if body:
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                message = err.get("message")
                if isinstance(message, str) and message.strip():
                    return message.strip()
            elif isinstance(err, str) and err.strip():
                return err.strip()
            for key in ("message", "detail"):
                message = data.get(key)
                if isinstance(message, str) and message.strip():
                    return message.strip()
        if len(body) <= 500:
            return body
        return body[:500]
    return error.message


def _looks_like_invalid_model(error: UpstreamError) -> bool:
    if error.status_code not in (400, 404, 422):
        return False
    text = _upstream_error_text(error).lower()
    return any(marker in text for marker in _MODEL_ERROR_MARKERS)


def _extract_invalid_model_id(error: UpstreamError) -> str | None:
    match = _INVALID_MODEL_RE.search(_extract_upstream_message(error))
    if match:
        return match.group(1).strip("'\".:") or None
    return None


def _looks_like_param_error(error: UpstreamError) -> bool:
    if error.status_code not in (400, 422):
        return False
    if _looks_like_invalid_model(error):
        return False
    text = _upstream_error_text(error).lower()
    return any(marker in text for marker in _PARAM_ERROR_MARKERS)


def _normalize_model_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _parse_rate_limit_cooldown(error: UpstreamError) -> int | None:
    """Extract the provider's requested retry delay (seconds) from a 429."""
    text = " ".join(part for part in (error.body or "", error.message or "") if part)
    match = _RETRY_IN_RE.search(text)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(g or 0) for g in match.groups())
        total = hours * 3600 + minutes * 60 + seconds
        if total > 0:
            return total
    match = _RETRY_AFTER_RE.search(text)
    if match:
        seconds = int(match.group(1))
        if seconds > 0:
            return seconds
    return None


class RoutingError(Exception):
    """Raised when a request cannot be routed to any healthy upstream key."""

    def __init__(
        self,
        message: str,
        status_code: int = 503,
        detail: str | None = None,
        diagnosis: RoutingDiagnosis | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.detail = detail or message
        self.diagnosis = diagnosis


@dataclass(slots=True)
class RouteTarget:
    """A resolved routing destination."""

    provider: Provider
    model: Model
    upstream_model_id: str


@dataclass(slots=True)
class Attempt:
    """One key attempt made during a routed request."""

    key_id: int
    masked_key: str
    ok: bool
    status_code: int | None = None
    error: str | None = None
    latency_ms: int | None = None


@dataclass(slots=True)
class RoutedResult:
    """Outcome of a routed (non-streaming) request."""

    payload: dict[str, Any]
    status_code: int
    latency_ms: int
    key_used: str
    provider_name: str
    provider_id: int
    model_id: str
    attempts: list[Attempt] = field(default_factory=list)


class RoutingEngine:
    """Selects providers and API keys, and transparently retries failures."""

    def __init__(self) -> None:
        self.max_attempts = max(1, settings.max_retry_attempts)

    # ── resolution ────────────────────────────────────────────
    async def resolve_target(self, model_id: str) -> RouteTarget:
        """Find the active provider + model row serving ``model_id``."""
        async with session_scope() as session:
            models = ModelRepository(session)
            providers = ProviderRepository(session)

            model = await models.resolve(model_id)
            if model is None:
                raise RoutingError(
                    f"Model '{model_id}' is not available on this gateway.",
                    status_code=404,
                )

            provider = await providers.get(model.provider_id)
            if provider is None or not provider.is_active:
                raise RoutingError(
                    f"Provider for model '{model_id}' is inactive.", status_code=503
                )

            upstream_model_id = model.upstream_model_id or model.model_id
            return RouteTarget(
                provider=provider, model=model, upstream_model_id=upstream_model_id
            )

    # ── proxy resolution ──────────────────────────────────────
    async def _resolve_proxy(
        self, session, key, provider
    ) -> tuple[str | None, int | None]:
        """Resolve the proxy URL to use for one key.

        Precedence, highest first:

        1. The **sticky global-pool proxy** bound 1:1 to this key
           (``api_keys.proxy_id`` → ``proxies.url``). This binding is permanent
           and never rotates between requests.
        2. A per-key inline proxy override (``api_keys.proxy_url``).
        3. The provider-level proxy (``providers.proxy_url``).
        4. ``None`` — direct connection.

        Returns ``(proxy_url, proxy_id)`` where ``proxy_id`` is set only when a
        global-pool proxy was used (so its usage stats can be updated).
        """
        if key.proxy_id is not None:
            proxy = await ProxyRepository(session).get(key.proxy_id)
            if proxy is not None:
                return proxy.url, proxy.id
        if key.proxy_url:
            return key.proxy_url, None
        if provider.proxy_url:
            return provider.proxy_url, None
        return None, None

    # ── health classification ─────────────────────────────────
    @staticmethod
    def classify_failure(error: UpstreamError) -> tuple[KeyStatus, int]:
        """Map an upstream failure to (key status, cooldown seconds)."""
        code = error.status_code
        if code == 429:
            parsed = _parse_rate_limit_cooldown(error)
            return (
                KeyStatus.RATE_LIMITED,
                parsed if parsed is not None else settings.cooldown_rate_limit_seconds,
            )
        if code in (401, 403):
            return KeyStatus.FAILED, settings.cooldown_auth_error_seconds
        if code is not None and code >= 500:
            return KeyStatus.RATE_LIMITED, settings.cooldown_server_error_seconds
        # Timeouts / connection errors / unknown 4xx: short cooldown, still retryable.
        return KeyStatus.RATE_LIMITED, settings.cooldown_server_error_seconds

    async def _fallback_model_candidates(
        self,
        adapter,
        *,
        base_url: str,
        api_path: str,
        api_key: str,
        proxy_url: str | None,
        invalid_id: str | None,
        target: RouteTarget,
        tried: set[str],
    ) -> list[str]:
        """Find upstream-valid model ids to retry after an invalid-model 400."""
        candidates: list[str] = []

        def add(value: str | None) -> None:
            if not value:
                return
            value = value.strip()
            if not value or value in tried or value in candidates:
                return
            candidates.append(value)

        # The requested row's own upstream id and exposed id are the first
        # alternatives when a configured remap is rejected upstream.
        add(target.model.upstream_model_id)
        add(target.model.model_id)

        seed = invalid_id or target.upstream_model_id or target.model.model_id
        token = _normalize_model_token(seed)
        if token:
            try:
                models = await adapter.list_models(
                    base_url=base_url,
                    api_path=api_path,
                    api_key=api_key,
                    proxy_url=proxy_url,
                )
            except UpstreamError:
                models = []
            ranked: list[tuple[int, str]] = []
            for model in models:
                model_id = model.get("id")
                if not isinstance(model_id, str) or not model_id:
                    continue
                normalized = _normalize_model_token(model_id)
                if not normalized:
                    continue
                if normalized == token:
                    rank = 0
                elif token in normalized:
                    rank = 1
                elif len(normalized) >= 6 and normalized in token:
                    rank = 2
                else:
                    continue
                if model_id not in tried:
                    ranked.append((rank, model_id))
            ranked.sort(key=lambda item: (item[0], len(item[1]), item[1]))
            for _, model_id in ranked[:4]:
                add(model_id)
        return candidates[:4]

    # ── non-streaming ─────────────────────────────────────────
    async def route_chat_completion(
        self,
        *,
        model_id: str,
        payload: dict[str, Any],
        max_attempts: int | None = None,
        ignore_cooldown: bool = False,
    ) -> RoutedResult:
        """Route a non-streaming chat completion with failover.

        ``ignore_cooldown`` is used by the manual model tester so it performs
        a real upstream attempt instead of being blocked by an earlier key
        cooldown.
        """
        target = await self.resolve_target(model_id)
        provider = target.provider
        adapter = get_adapter()
        strategy = get_strategy(provider.strategy)
        attempts_left = max_attempts or self.max_attempts
        variants = list(payload_variants(payload))

        tried: set[int] = set()
        attempt_log: list[Attempt] = []
        last_error: str = "no healthy API key available"
        diagnosis: RoutingDiagnosis | None = None
        cursor_advanced = False

        for attempt_no in range(attempts_left):
            async with session_scope() as session:
                fresh_provider = await ProviderRepository(session).get(provider.id)
                if fresh_provider is None:
                    raise RoutingError("Provider disappeared during routing.")
                candidates = strategy.order(
                    fresh_provider,
                    exclude_ids=tried,
                    ignore_cooldown=ignore_cooldown,
                )
                if not candidates:
                    if not tried:
                        diagnosis = diagnose_provider(
                            fresh_provider, ignore_cooldown=ignore_cooldown
                        )
                    break
                key = candidates[0]
                tried.add(key.id)
                # Rotate the cursor once per request, on the first key attempt.
                if not cursor_advanced:
                    strategy.advance(fresh_provider, key)
                    cursor_advanced = True
                proxy_url, proxy_id = await self._resolve_proxy(
                    session, key, fresh_provider
                )
                key_id = key.id
                masked = mask_key(key.key_value)
                key_value = key.key_value
                base_url = fresh_provider.base_url
                api_path = fresh_provider.api_path

            started = time.perf_counter()
            pending: deque[tuple[dict[str, Any], str]] = deque(
                (variant, target.upstream_model_id) for variant in variants
            )
            tried_models = {target.upstream_model_id}
            fallback_rounds = 0
            final_exc: UpstreamError | None = None
            result_data: dict[str, Any] | None = None
            result_status: int | None = None
            result_latency: int | None = None

            while pending:
                variant_payload, call_model = pending.popleft()
                try:
                    data, status_code, latency_ms = await adapter.chat_completion(
                        base_url=base_url,
                        api_path=api_path,
                        api_key=key_value,
                        payload=variant_payload,
                        model_id=call_model,
                        proxy_url=proxy_url,
                    )
                except UpstreamError as exc:
                    final_exc = exc
                    if _looks_like_invalid_model(exc) and fallback_rounds < 3:
                        fallback_rounds += 1
                        fallbacks = await self._fallback_model_candidates(
                            adapter,
                            base_url=base_url,
                            api_path=api_path,
                            api_key=key_value,
                            proxy_url=proxy_url,
                            invalid_id=_extract_invalid_model_id(exc),
                            target=target,
                            tried=tried_models,
                        )
                        for candidate in reversed(fallbacks):
                            tried_models.add(candidate)
                            pending.appendleft((variant_payload, candidate))
                        if fallbacks:
                            continue
                    if (
                        pending
                        and _looks_like_param_error(exc)
                        and has_thinking_fields(variant_payload)
                    ):
                        continue
                    break
                else:
                    result_data = data
                    result_status = status_code
                    result_latency = latency_ms
                    break

            if result_data is not None and result_status is not None:
                await self._record_success(
                    key_id, target.model.id, ok=True, proxy_id=proxy_id
                )
                attempt_log.append(
                    Attempt(
                        key_id=key_id,
                        masked_key=masked,
                        ok=True,
                        status_code=result_status,
                        latency_ms=result_latency,
                    )
                )
                return RoutedResult(
                    payload=result_data,
                    status_code=result_status,
                    latency_ms=result_latency or 0,
                    key_used=masked,
                    provider_name=provider.name,
                    provider_id=provider.id,
                    model_id=model_id,
                    attempts=attempt_log,
                )

            exc = final_exc or UpstreamError("Unknown upstream failure")
            latency_ms = int((time.perf_counter() - started) * 1000)
            if not exc.retryable:
                # Client-side errors (bad model id, unsupported parameter, …)
                # are not key-health failures: never cool down a healthy key
                # and surface the upstream's real message to the caller.
                raise RoutingError(
                    _extract_upstream_message(exc),
                    status_code=exc.status_code or 502,
                    detail=exc.body,
                ) from exc

            status, cooldown = self.classify_failure(exc)
            await self._record_failure(key_id, status, exc, cooldown, proxy_id)
            attempt_log.append(
                Attempt(
                    key_id=key_id,
                    masked_key=masked,
                    ok=False,
                    status_code=exc.status_code,
                    error=_extract_upstream_message(exc),
                    latency_ms=latency_ms,
                )
            )
            body = (exc.body or "").strip()
            last_error = f"{exc.message} (key {masked})"
            if body:
                last_error += f" — {body[:300]}"
            logger.warning(
                "Attempt %d/%d failed for model=%s key=%s status=%s: %s",
                attempt_no + 1,
                attempts_left,
                model_id,
                masked,
                exc.status_code,
                exc.message,
            )
            continue

        await self._record_model_failure(target.model.id)
        if diagnosis is None:
            diagnosis = await self._diagnose_proxy_failure(
                provider.id, ignore_cooldown=ignore_cooldown
            )
        if diagnosis is not None:
            raise RoutingError(
                diagnosis.summary,
                status_code=502,
                detail=diagnosis.summary,
                diagnosis=diagnosis,
            )
        raise RoutingError(
            f"All API keys failed for model '{model_id}'. Last error: {last_error}",
            status_code=502,
        )

    # ── streaming ─────────────────────────────────────────────
    async def route_stream(
        self,
        *,
        model_id: str,
        payload: dict[str, Any],
        max_attempts: int | None = None,
    ) -> tuple[AsyncIterator[bytes], str, str]:
        """Open a streaming completion, retrying before the first byte.

        Returns ``(byte_iterator, masked_key, provider_name)``.
        """
        target = await self.resolve_target(model_id)
        provider = target.provider
        adapter = get_adapter()
        strategy = get_strategy(provider.strategy)
        attempts_left = max_attempts or self.max_attempts
        variants = list(payload_variants(payload))

        tried: set[int] = set()
        last_error = "no healthy API key available"
        diagnosis: RoutingDiagnosis | None = None
        cursor_advanced = False

        for attempt_no in range(attempts_left):
            async with session_scope() as session:
                fresh_provider = await ProviderRepository(session).get(provider.id)
                if fresh_provider is None:
                    raise RoutingError("Provider disappeared during routing.")
                candidates = strategy.order(fresh_provider, exclude_ids=tried)
                if not candidates:
                    if not tried:
                        diagnosis = diagnose_provider(fresh_provider)
                    break
                key = candidates[0]
                tried.add(key.id)
                # Rotate the cursor once per request, on the first key attempt.
                if not cursor_advanced:
                    strategy.advance(fresh_provider, key)
                    cursor_advanced = True
                proxy_url, proxy_id = await self._resolve_proxy(
                    session, key, fresh_provider
                )
                key_id = key.id
                masked = mask_key(key.key_value)
                key_value = key.key_value
                base_url = fresh_provider.base_url
                api_path = fresh_provider.api_path

            pending: deque[tuple[dict[str, Any], str]] = deque(
                (variant, target.upstream_model_id) for variant in variants
            )
            tried_models = {target.upstream_model_id}
            fallback_rounds = 0
            final_exc: UpstreamError | None = None
            iterator: AsyncIterator[bytes] | None = None

            while pending:
                variant_payload, call_model = pending.popleft()
                try:
                    iterator = await adapter.stream_chat_completion(
                        base_url=base_url,
                        api_path=api_path,
                        api_key=key_value,
                        payload=variant_payload,
                        model_id=call_model,
                        proxy_url=proxy_url,
                    )
                except UpstreamError as exc:
                    final_exc = exc
                    if _looks_like_invalid_model(exc) and fallback_rounds < 3:
                        fallback_rounds += 1
                        fallbacks = await self._fallback_model_candidates(
                            adapter,
                            base_url=base_url,
                            api_path=api_path,
                            api_key=key_value,
                            proxy_url=proxy_url,
                            invalid_id=_extract_invalid_model_id(exc),
                            target=target,
                            tried=tried_models,
                        )
                        for candidate in reversed(fallbacks):
                            tried_models.add(candidate)
                            pending.appendleft((variant_payload, candidate))
                        if fallbacks:
                            continue
                    if (
                        pending
                        and _looks_like_param_error(exc)
                        and has_thinking_fields(variant_payload)
                    ):
                        continue
                    break
                else:
                    break

            if iterator is not None:
                await self._record_success(
                    key_id, target.model.id, ok=True, proxy_id=proxy_id
                )
                return iterator, masked, provider.name

            exc = final_exc or UpstreamError("Unknown upstream failure")
            if not exc.retryable:
                raise RoutingError(
                    _extract_upstream_message(exc),
                    status_code=exc.status_code or 502,
                    detail=exc.body,
                ) from exc
            status, cooldown = self.classify_failure(exc)
            await self._record_failure(key_id, status, exc, cooldown, proxy_id)
            body = (exc.body or "").strip()
            last_error = f"{exc.message} (key {masked})"
            if body:
                last_error += f" — {body[:300]}"
            logger.warning(
                "Stream attempt %d/%d failed for model=%s key=%s status=%s",
                attempt_no + 1,
                attempts_left,
                model_id,
                masked,
                exc.status_code,
            )
            continue

        await self._record_model_failure(target.model.id)
        if diagnosis is None:
            diagnosis = await self._diagnose_proxy_failure(provider.id)
        if diagnosis is not None:
            raise RoutingError(
                diagnosis.summary,
                status_code=502,
                detail=diagnosis.summary,
                diagnosis=diagnosis,
            )
        raise RoutingError(
            f"All API keys failed for model '{model_id}'. Last error: {last_error}",
            status_code=502,
        )

    async def _diagnose_proxy_failure(
        self, provider_id: int, *, ignore_cooldown: bool = False
    ) -> RoutingDiagnosis | None:
        """Explain a failed attempt when the bound proxy is the real cause."""
        async with session_scope() as session:
            provider = await ProviderRepository(session).get(provider_id)
            if provider is None:
                return None
            diagnosis = diagnose_provider(
                provider, ignore_cooldown=ignore_cooldown
            )
        if diagnosis.cause == CAUSE_PROXY:
            return diagnosis
        return None

    # ── bookkeeping ───────────────────────────────────────────
    async def _record_success(
        self, key_id: int, model_pk: int, ok: bool, proxy_id: int | None = None
    ) -> None:
        async with session_scope() as session:
            await ApiKeyRepository(session).mark_success(key_id)
            await ModelRepository(session).record_request(model_pk, ok=ok)
            if proxy_id is not None:
                await ProxyRepository(session).record_success(proxy_id)

    async def _record_model_failure(self, model_pk: int) -> None:
        async with session_scope() as session:
            await ModelRepository(session).record_request(model_pk, ok=False)

    async def _record_failure(
        self,
        key_id: int,
        status: KeyStatus,
        error: UpstreamError,
        cooldown_seconds: int,
        proxy_id: int | None = None,
    ) -> None:
        async with session_scope() as session:
            await ApiKeyRepository(session).mark_failure(
                key_id,
                status=status,
                error=error.message
                + (f" — {error.body[:300]}" if error.body else ""),
                error_code=error.status_code,
                cooldown_seconds=cooldown_seconds,
            )
            # Attribute transport timeouts/connection errors and 5xx responses
            # to the proxy; client-side 401/403/429 errors belong to the key.
            if proxy_id is not None and (
                error.status_code is None or error.status_code >= 500
            ):
                await ProxyRepository(session).record_failure(proxy_id, error.message)

    # ── housekeeping ──────────────────────────────────────────
    async def release_expired_cooldowns(self) -> int:
        """Promote keys whose cooldown elapsed back to ACTIVE."""
        async with session_scope() as session:
            released = await ApiKeyRepository(session).release_expired_cooldowns()
        if released:
            logger.info("Released %d key(s) from cooldown.", released)
        return released

    # ── introspection ─────────────────────────────────────────
    async def list_public_models(self) -> list[dict[str, Any]]:
        """Models exposed via ``GET /v1/models``."""
        async with session_scope() as session:
            models = await ModelRepository(session).list_active()
            providers = ProviderRepository(session)
            cache: dict[int, Provider | None] = {}
            exposed: list[dict[str, Any]] = []
            seen: set[str] = set()
            for model in models:
                if model.model_id.lower() in seen:
                    continue
                if model.provider_id not in cache:
                    cache[model.provider_id] = await providers.get(model.provider_id)
                provider = cache[model.provider_id]
                if provider is None or not provider.is_active:
                    continue
                seen.add(model.model_id.lower())
                exposed.append(
                    {
                        "id": model.model_id,
                        "object": "model",
                        "created": int(model.created_at.timestamp())
                        if model.created_at
                        else 0,
                        "owned_by": provider.name,
                    }
                )
            return exposed

    async def provider_has_healthy_key(self, provider: Provider) -> bool:
        """Whether a provider currently has at least one usable key."""
        strategy = get_strategy(provider.strategy)
        return bool(strategy.order(provider))


#: Process-wide routing engine instance.
engine = RoutingEngine()
