"""Pydantic schemas for the OpenAI-compatible gateway API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ChatCompletionRequest(BaseModel):
    """OpenAI-compatible chat completion request.

    Extra fields (``temperature``, ``top_p``, ``tools``, …) are passed through
    to the upstream provider untouched.
    """

    model_config = ConfigDict(extra="allow")

    model: str = Field(..., description="Model ID as configured in the bot")
    messages: list[dict[str, Any]] = Field(..., description="Chat messages")
    stream: bool = Field(default=False, description="Return SSE stream")
    max_tokens: int | None = Field(default=None, ge=1)
    temperature: float | None = Field(default=None, ge=0, le=2)
    n: int | None = Field(default=None, ge=1)

    def upstream_payload(self) -> dict[str, Any]:
        """Serialize to a plain dict, keeping unknown OpenAI fields."""
        return self.model_dump(exclude_none=True)


class ModelCard(BaseModel):
    """One entry of the ``/v1/models`` response."""

    id: str
    object: str = "model"
    created: int = 0
    owned_by: str = "gateway"


class ModelListResponse(BaseModel):
    """OpenAI-compatible model list envelope."""

    object: str = "list"
    data: list[ModelCard]


class ErrorDetail(BaseModel):
    message: str
    type: str = "invalid_request_error"
    code: str | None = None


class ErrorResponse(BaseModel):
    """OpenAI-compatible error envelope."""

    error: ErrorDetail
