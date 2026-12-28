"""Gateway authentication dependency (unified API keys)."""

from __future__ import annotations

import logging

from fastapi import Header, Request

from app.database.models import GatewayKey
from app.database.repository import GatewayKeyRepository
from app.database.session import session_scope
from app.gateway.errors import GatewayHTTPError

logger = logging.getLogger(__name__)


def _extract_bearer(authorization: str | None, x_api_key: str | None) -> str | None:
    """Pull the API key out of ``Authorization`` or ``x-api-key`` headers."""
    if authorization:
        parts = authorization.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
        if len(parts) == 1 and parts[0].strip():
            return parts[0].strip()
    if x_api_key:
        return x_api_key.strip()
    return None


async def require_gateway_key(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
) -> GatewayKey:
    """Validate the unified gateway key and attach it to the request state."""
    raw = _extract_bearer(authorization, x_api_key)
    if not raw:
        raise GatewayHTTPError(
            status_code=401,
            message="Missing API key. Send 'Authorization: Bearer <gateway-key>'.",
            error_type="authentication_error",
            code="missing_api_key",
        )

    async with session_scope() as session:
        key = await GatewayKeyRepository(session).get_by_value(raw)
        if key is None:
            raise GatewayHTTPError(
                status_code=401,
                message="Invalid gateway API key.",
                error_type="authentication_error",
                code="invalid_api_key",
            )
        if not key.is_active:
            raise GatewayHTTPError(
                status_code=403,
                message="This gateway API key has been disabled.",
                error_type="permission_error",
                code="disabled_api_key",
            )
        request.state.gateway_key_id = key.id
        request.state.gateway_key_value = key.key_value
        return key
