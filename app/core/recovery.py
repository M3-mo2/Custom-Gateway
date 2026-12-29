"""Smart background recovery for rate-limited or failed API keys.

Instead of leaving a key blocked until a user manually tests or resets it, the
background worker sends a real lightweight request to the provider when the
key's cooldown elapses. A working key is promoted back to ACTIVE immediately;
a still-blocked key simply refreshes its provider-supplied retry window.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.core.adapters import UpstreamError, get_adapter
from app.database.models import ApiKey, KeyStatus, Provider, utcnow
from app.database.repository import (
    ApiKeyRepository,
    ModelRepository,
    ProxyRepository,
)
from app.database.session import session_scope

logger = logging.getLogger(__name__)

PROBE_PROMPT = "Reply with only the word: OK"


@dataclass(slots=True)
class _Probe:
    key_id: int
    base_url: str
    api_path: str
    api_key: str
    model_pk: int | None
    model_id: str | None
    upstream_model_id: str | None
    proxy_url: str | None
    proxy_id: int | None


def _resolve_proxy(key: ApiKey, provider: Provider) -> tuple[str | None, int | None]:
    if key.proxy_id is not None and key.proxy is not None:
        return key.proxy.url, key.proxy.id
    if key.proxy_url:
        return key.proxy_url, None
    if provider.proxy_url:
        return provider.proxy_url, None
    return None, None


async def recover_due_keys(engine) -> list[int]:
    """Probe non-active keys whose cooldown elapsed and reactivate working ones."""
    now = utcnow()
    async with session_scope() as session:
        result = await session.execute(
            select(ApiKey)
            .options(selectinload(ApiKey.provider))
            .where(
                ApiKey.status != KeyStatus.ACTIVE,
                or_(ApiKey.cooldown_until.is_(None), ApiKey.cooldown_until <= now),
            )
            .order_by(ApiKey.id)
        )
        keys = list(result.scalars().all())
        if not keys:
            return []

        model_cache: dict[int, object | None] = {}
        models_repo = ModelRepository(session)
        probes: list[_Probe] = []
        for key in keys:
            provider = key.provider
            if provider is None or not provider.is_active:
                continue
            if provider.id not in model_cache:
                models = await models_repo.list_for_provider(provider.id)
                model_cache[provider.id] = next(
                    (model for model in models if model.is_active), None
                )
            model = model_cache[provider.id]
            proxy_url, proxy_id = _resolve_proxy(key, provider)
            probes.append(
                _Probe(
                    key_id=key.id,
                    base_url=provider.base_url,
                    api_path=provider.api_path,
                    api_key=key.key_value,
                    model_pk=model.id if model is not None else None,
                    model_id=model.model_id if model is not None else None,
                    upstream_model_id=(
                        (model.upstream_model_id or model.model_id)
                        if model is not None
                        else None
                    ),
                    proxy_url=proxy_url,
                    proxy_id=proxy_id,
                )
            )

    adapter = get_adapter()
    recovered: list[int] = []
    for probe in probes:
        try:
            if probe.model_id is not None:
                payload = {
                    "model": probe.model_id,
                    "messages": [{"role": "user", "content": PROBE_PROMPT}],
                    "max_tokens": 16,
                    "temperature": 0,
                    "stream": False,
                }
                await adapter.chat_completion(
                    base_url=probe.base_url,
                    api_path=probe.api_path,
                    api_key=probe.api_key,
                    payload=payload,
                    model_id=probe.upstream_model_id or probe.model_id,
                    proxy_url=probe.proxy_url,
                )
            else:
                await adapter.list_models(
                    base_url=probe.base_url,
                    api_path=probe.api_path,
                    api_key=probe.api_key,
                    proxy_url=probe.proxy_url,
                )
        except UpstreamError as exc:
            status, cooldown = engine.classify_failure(exc)
            error_text = exc.message + (
                f" — {exc.body[:300]}" if exc.body else ""
            )
            async with session_scope() as session:
                await ApiKeyRepository(session).mark_probe_failure(
                    probe.key_id,
                    status=status,
                    error=error_text,
                    error_code=exc.status_code,
                    cooldown_seconds=cooldown,
                )
                if probe.proxy_id is not None and (
                    exc.status_code is None or exc.status_code >= 500
                ):
                    await ProxyRepository(session).record_failure(
                        probe.proxy_id, exc.message
                    )
            logger.info(
                "Key #%s still unavailable (%s); next probe in %ss.",
                probe.key_id,
                exc.message,
                cooldown,
            )
            continue
        except Exception:  # pragma: no cover - probes must never crash the app
            logger.exception(
                "Background probe failed unexpectedly for key #%s", probe.key_id
            )
            continue

        async with session_scope() as session:
            await ApiKeyRepository(session).mark_success(probe.key_id)
            if probe.proxy_id is not None:
                await ProxyRepository(session).record_success(probe.proxy_id)
            if probe.model_pk is not None:
                await ModelRepository(session).record_request(probe.model_pk, ok=True)
        recovered.append(probe.key_id)
        logger.info(
            "Key #%s recovered automatically (background probe succeeded).",
            probe.key_id,
        )

    return recovered
