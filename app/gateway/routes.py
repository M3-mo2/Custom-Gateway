"""OpenAI-compatible gateway routes: /v1/chat/completions and /v1/models."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.routing import RoutingError, engine
from app.database.models import GatewayKey
from app.database.repository import GatewayKeyRepository, RequestLogRepository
from app.database.session import session_scope
from app.gateway.auth import require_gateway_key
from app.gateway.errors import GatewayHTTPError
from app.gateway.schemas import ChatCompletionRequest, ModelCard, ModelListResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1", tags=["openai"])


# ──────────────────────────────────────────────────────────────
#  GET /v1/models
# ──────────────────────────────────────────────────────────────
@router.get("/models", response_model=ModelListResponse)
async def list_models(
    _key: GatewayKey = Depends(require_gateway_key),
) -> ModelListResponse:
    """Dynamically list every active model across all active providers."""
    models = await engine.list_public_models()
    return ModelListResponse(data=[ModelCard(**m) for m in models])


@router.get("/models/{model_id:path}")
async def retrieve_model(
    model_id: str,
    _key: GatewayKey = Depends(require_gateway_key),
) -> JSONResponse:
    """Retrieve a single model card (OpenAI parity)."""
    models = await engine.list_public_models()
    for model in models:
        if model["id"].lower() == model_id.lower():
            return JSONResponse(content=model)
    raise GatewayHTTPError(
        status_code=404,
        message=f"The model '{model_id}' does not exist.",
        error_type="invalid_request_error",
        code="model_not_found",
    )


# ──────────────────────────────────────────────────────────────
#  POST /v1/chat/completions
# ──────────────────────────────────────────────────────────────
@router.post("/chat/completions")
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    key: GatewayKey = Depends(require_gateway_key),
):
    """Unified chat completion endpoint (JSON or SSE streaming)."""
    payload = body.upstream_payload()
    started = time.perf_counter()

    if body.stream:
        return await _handle_stream(body, payload, key, started)
    return await _handle_json(body, payload, key, started)


async def _handle_json(
    body: ChatCompletionRequest,
    payload: dict,
    key: GatewayKey,
    started: float,
) -> JSONResponse:
    """Non-streaming completion with transparent key failover."""
    try:
        result = await engine.route_chat_completion(
            model_id=body.model, payload=payload
        )
    except RoutingError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await _log_request(
            gateway_key_id=key.id,
            provider_id=None,
            model_id=body.model,
            status_code=exc.status_code,
            latency_ms=latency_ms,
            stream=False,
            attempts=0,
            error=exc.message,
        )
        await _bump_usage(key.id, ok=False)
        raise GatewayHTTPError(
            status_code=exc.status_code,
            message=exc.message,
            error_type="api_error",
            code="routing_failed",
        ) from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    await _log_request(
        gateway_key_id=key.id,
        provider_id=result.provider_id,
        model_id=body.model,
        status_code=result.status_code,
        latency_ms=latency_ms,
        stream=False,
        attempts=len(result.attempts),
    )
    await _bump_usage(key.id, ok=True)

    response = JSONResponse(content=result.payload, status_code=result.status_code)
    response.headers["X-Gateway-Provider"] = result.provider_name
    response.headers["X-Gateway-Key-Used"] = result.key_used
    response.headers["X-Gateway-Latency-Ms"] = str(latency_ms)
    response.headers["X-Gateway-Attempts"] = str(len(result.attempts))
    return response


async def _handle_stream(
    body: ChatCompletionRequest,
    payload: dict,
    key: GatewayKey,
    started: float,
) -> StreamingResponse:
    """Streaming completion: failover happens before the first byte is sent."""
    try:
        iterator, masked_key, provider_name = await engine.route_stream(
            model_id=body.model, payload=payload
        )
    except RoutingError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await _log_request(
            gateway_key_id=key.id,
            provider_id=None,
            model_id=body.model,
            status_code=exc.status_code,
            latency_ms=latency_ms,
            stream=True,
            attempts=0,
            error=exc.message,
        )
        await _bump_usage(key.id, ok=False)
        raise GatewayHTTPError(
            status_code=exc.status_code,
            message=exc.message,
            error_type="api_error",
            code="routing_failed",
        ) from exc

    async def event_stream() -> AsyncIterator[bytes]:
        error: str | None = None
        try:
            async for chunk in iterator:
                yield chunk
        except Exception as exc:  # pragma: no cover - upstream mid-stream failure
            error = f"Stream interrupted: {exc}"
            logger.warning("Stream interrupted for model=%s: %s", body.model, exc)
            yield _sse_error(f"Upstream stream interrupted: {exc}")
        finally:
            latency_ms = int((time.perf_counter() - started) * 1000)
            await _log_request(
                gateway_key_id=key.id,
                provider_id=None,
                model_id=body.model,
                status_code=200 if error is None else 502,
                latency_ms=latency_ms,
                stream=True,
                attempts=1,
                error=error,
            )
            await _bump_usage(key.id, ok=error is None)

    response = StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Gateway-Provider": provider_name,
            "X-Gateway-Key-Used": masked_key,
        },
    )
    return response


def _sse_error(message: str) -> bytes:
    """Render an OpenAI-style error as a single SSE frame."""
    payload = {
        "error": {"message": message, "type": "api_error", "code": "stream_error"}
    }
    return f"data: {json.dumps(payload)}\n\n".encode()


# ──────────────────────────────────────────────────────────────
#  bookkeeping helpers
# ──────────────────────────────────────────────────────────────
async def _log_request(
    *,
    gateway_key_id: int | None,
    provider_id: int | None,
    model_id: str | None,
    status_code: int | None,
    latency_ms: int | None,
    stream: bool,
    attempts: int,
    error: str | None = None,
) -> None:
    try:
        async with session_scope() as session:
            await RequestLogRepository(session).add(
                gateway_key_id=gateway_key_id,
                provider_id=provider_id,
                model_id=model_id,
                status_code=status_code,
                latency_ms=latency_ms,
                stream=stream,
                attempts=attempts,
                error=error,
            )
    except Exception:  # pragma: no cover - logging must never break requests
        logger.exception("Failed to persist request log")


async def _bump_usage(gateway_key_id: int, ok: bool) -> None:
    try:
        async with session_scope() as session:
            await GatewayKeyRepository(session).record_usage(gateway_key_id, ok=ok)
    except Exception:  # pragma: no cover
        logger.exception("Failed to record gateway key usage")


# ──────────────────────────────────────────────────────────────
#  Health / meta
# ──────────────────────────────────────────────────────────────
health_router = APIRouter(tags=["meta"])


@health_router.get("/health")
async def health() -> dict:
    """Liveness probe."""
    return {"status": "ok", "service": "ai-gateway"}


@health_router.get("/")
async def root() -> dict:
    """Service banner with the endpoints clients need."""
    return {
        "service": "AI Gateway",
        "version": "1.0.0",
        "endpoints": {
            "chat": "POST /v1/chat/completions",
            "models": "GET /v1/models",
            "health": "GET /health",
        },
        "auth": "Authorization: Bearer <gateway-api-key>",
    }
