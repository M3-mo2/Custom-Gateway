"""FastAPI application factory for the unified AI gateway."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.gateway.errors import GatewayHTTPError, error_response
from app.gateway.routes import health_router, router

logger = logging.getLogger(__name__)


def create_app(lifespan=None) -> FastAPI:
    """Build and configure the gateway FastAPI application.

    ``lifespan`` lets the entry point attach startup/shutdown hooks (database
    init, bot task, background sweepers) without creating a circular import.
    """
    app = FastAPI(
        title="AI Gateway",
        description=(
            "Unified OpenAI-compatible proxy with multi-provider key rotation, "
            "failover and Telegram-based administration."
        ),
        version=__version__,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── exception handlers ────────────────────────────────────
    @app.exception_handler(GatewayHTTPError)
    async def _handle_gateway_error(_request: Request, exc: GatewayHTTPError):
        return exc.to_response()

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(p) for p in first.get("loc", [])[1:]) or "body"
        message = f"Invalid request: {location} — {first.get('msg', 'validation error')}"
        return error_response(422, message, error_type="invalid_request_error", code="validation_error")

    @app.exception_handler(Exception)
    async def _handle_unexpected(_request: Request, exc: Exception):
        logger.exception("Unhandled gateway error: %s", exc)
        return error_response(
            500,
            "Internal gateway error.",
            error_type="api_error",
            code="internal_error",
        )

    # ── routes ────────────────────────────────────────────────
    app.include_router(router)
    app.include_router(health_router)

    return app


app = create_app()
