"""Live model tester used by the Telegram bot."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from app.core.adapters import UpstreamError, get_adapter
from app.core.routing import RoutingError, engine
from app.core.utils import mask_key, truncate
from app.database.repository import ModelRepository
from app.database.session import session_scope

logger = logging.getLogger(__name__)

#: The exact prompt required by the in-bot model tester.
TEST_PROMPT = "Reply with only the word: OK"


@dataclass(slots=True)
class TestResult:
    """Outcome of a live model test."""

    ok: bool
    model_id: str
    provider_name: str
    status_code: int | None
    latency_ms: int
    key_used: str
    response_text: str
    error: str | None = None
    failure_cause: str | None = None
    failure_details: list[str] = field(default_factory=list)
    key_id: int | None = None
    proxy_id: int | None = None
    cooldown_seconds: int | None = None


async def test_model(model_pk: int) -> TestResult:
    """Send a real completion request through the routing engine.

    Exercises the provider's configured routing strategy end-to-end and
    reports the response text, HTTP status, masked key and latency.
    """
    async with session_scope() as session:
        model = await ModelRepository(session).get(model_pk)
        if model is None:
            return TestResult(
                ok=False,
                model_id="—",
                provider_name="—",
                status_code=None,
                latency_ms=0,
                key_used="—",
                response_text="",
                error="Model no longer exists.",
            )
        model_id = model.model_id
        provider_id = model.provider_id

    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": TEST_PROMPT}],
        "max_tokens": 16,
        "temperature": 0,
        "stream": False,
    }

    started = time.perf_counter()
    try:
        result = await engine.route_chat_completion(
            model_id=model_id, payload=payload, ignore_cooldown=True
        )
    except RoutingError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await _record(model_pk, ok=False, latency_ms=latency_ms)
        diagnosis = exc.diagnosis
        return TestResult(
            ok=False,
            model_id=model_id,
            provider_name=await _provider_name(provider_id),
            status_code=exc.status_code,
            latency_ms=latency_ms,
            key_used="—",
            response_text="",
            error=exc.message,
            failure_cause=diagnosis.cause if diagnosis else None,
            failure_details=list(diagnosis.details) if diagnosis else [],
            key_id=diagnosis.key_id if diagnosis else None,
            proxy_id=diagnosis.proxy_id if diagnosis else None,
            cooldown_seconds=diagnosis.cooldown_seconds if diagnosis else None,
        )
    except Exception as exc:  # pragma: no cover - defensive
        latency_ms = int((time.perf_counter() - started) * 1000)
        await _record(model_pk, ok=False, latency_ms=latency_ms)
        logger.exception("Unexpected error while testing model %s", model_id)
        return TestResult(
            ok=False,
            model_id=model_id,
            provider_name=await _provider_name(provider_id),
            status_code=None,
            latency_ms=latency_ms,
            key_used="—",
            response_text="",
            error=f"Unexpected error: {exc}",
        )

    adapter = get_adapter()
    text = adapter.extract_text(result.payload)
    await _record(model_pk, ok=True, latency_ms=result.latency_ms)

    return TestResult(
        ok=True,
        model_id=model_id,
        provider_name=result.provider_name,
        status_code=result.status_code,
        latency_ms=result.latency_ms,
        key_used=result.key_used,
        response_text=truncate(text, 200) if text else "(empty response)",
    )


async def _record(model_pk: int, ok: bool, latency_ms: int) -> None:
    async with session_scope() as session:
        await ModelRepository(session).record_test(model_pk, ok=ok, latency_ms=latency_ms)


async def _provider_name(provider_id: int) -> str:
    from app.database.repository import ProviderRepository

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        return provider.name if provider else "—"


async def verify_proxy_with_model(
    *,
    base_url: str,
    api_path: str,
    api_key: str,
    model_id: str,
    upstream_model_id: str | None = None,
    proxy_url: str,
) -> tuple[bool, bool, str, int]:
    """Verify a candidate proxy with a real model request before binding.

    Returns ``(ok, proxy_fault, detail, latency_ms)``. ``proxy_fault`` is True
    when the failure happened on the proxy/transport leg (so the proxy can be
    marked faulty); an upstream HTTP error means the tunnel worked.
    """
    adapter = get_adapter()
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": TEST_PROMPT}],
        "max_tokens": 16,
        "temperature": 0,
        "stream": False,
    }
    started = time.perf_counter()
    try:
        data, status_code, latency_ms = await adapter.chat_completion(
            base_url=base_url,
            api_path=api_path,
            api_key=api_key,
            payload=payload,
            model_id=upstream_model_id or model_id,
            proxy_url=proxy_url,
        )
    except UpstreamError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        proxy_fault = exc.status_code is None or exc.status_code >= 500
        return (
            False,
            proxy_fault,
            f"{exc.message} (key {mask_key(api_key)})",
            latency_ms,
        )
    text = adapter.extract_text(data)
    return True, False, text or "(empty response)", latency_ms


async def quick_validate_key(
    *,
    base_url: str,
    api_path: str,
    api_key: str,
    proxy_url: str | None = None,
) -> tuple[bool, str]:
    """Validate a key by listing upstream models (used when adding keys)."""
    adapter = get_adapter()
    try:
        models = await adapter.list_models(
            base_url=base_url,
            api_path=api_path,
            api_key=api_key,
            proxy_url=proxy_url,
        )
    except UpstreamError as exc:
        return False, f"{exc.message} (key {mask_key(api_key)})"
    return True, f"{len(models)} model(s) visible"
