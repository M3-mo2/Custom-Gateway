"""Gateway package: FastAPI app, auth, schemas and OpenAI-compatible routes."""

from app.gateway.app import app, create_app
from app.gateway.auth import require_gateway_key
from app.gateway.errors import GatewayHTTPError, error_response
from app.gateway.schemas import (
    ChatCompletionRequest,
    ErrorDetail,
    ErrorResponse,
    ModelCard,
    ModelListResponse,
)

__all__ = [
    "ChatCompletionRequest",
    "ErrorDetail",
    "ErrorResponse",
    "GatewayHTTPError",
    "ModelCard",
    "ModelListResponse",
    "app",
    "create_app",
    "error_response",
    "require_gateway_key",
]
