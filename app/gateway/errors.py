"""Gateway error types and OpenAI-compatible error responses."""

from __future__ import annotations

from fastapi.responses import JSONResponse


class GatewayHTTPError(Exception):
    """An error that renders as an OpenAI-compatible JSON error envelope."""

    def __init__(
        self,
        status_code: int,
        message: str,
        error_type: str = "invalid_request_error",
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.error_type = error_type
        self.code = code

    def to_response(self) -> JSONResponse:
        return JSONResponse(
            status_code=self.status_code,
            content={
                "error": {
                    "message": self.message,
                    "type": self.error_type,
                    "code": self.code,
                    "param": None,
                }
            },
        )


def error_response(
    status_code: int,
    message: str,
    error_type: str = "invalid_request_error",
    code: str | None = None,
) -> JSONResponse:
    """Build an OpenAI-compatible error response."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "code": code,
                "param": None,
            }
        },
    )
