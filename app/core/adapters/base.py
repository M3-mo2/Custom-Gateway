"""Provider adapter abstraction (Adapter pattern).

An adapter knows how to talk to one family of upstream APIs. Today every
provider is OpenAI-compatible, but new wire formats (Anthropic, Gemini, …)
can be added by registering another :class:`ProviderAdapter` subclass
without touching the routing engine or the gateway routes.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def _mask_proxy_url(proxy_url: str) -> str:
    """Render a proxy URL without credentials for logs and error messages."""
    try:
        parsed = httpx.URL(proxy_url)
        host = parsed.host or "proxy"
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://{host}{port}"
    except Exception:  # pragma: no cover - defensive
        return "proxy"


class UpstreamError(Exception):
    """Raised when an upstream provider call fails.

    Carries enough metadata for the key-health layer to decide how to react.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = True,
        body: str | None = None,
        via_proxy: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retryable = retryable
        self.body = body
        #: True when the failure happened on the proxy leg, not at the upstream.
        self.via_proxy = via_proxy


@dataclass(slots=True)
class ChatResult:
    """Result of a non-streaming chat completion."""

    payload: dict[str, Any]
    status_code: int
    latency_ms: int
    key_used: str = ""
    provider_name: str = ""
    model_id: str = ""
    text: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class ProviderAdapter(ABC):
    """Base class for upstream provider adapters."""

    #: Short identifier used for registry lookups.
    name: str = "base"

    def __init__(self, timeout: float | None = None) -> None:
        self.timeout = timeout or settings.upstream_timeout_seconds

    # ── client construction ───────────────────────────────────
    def build_client(self, proxy_url: str | None = None) -> httpx.AsyncClient:
        """Create an HTTP client, optionally routed through a proxy.

        ``proxy_url`` may carry credentials (``http://user:pass@host:port`` or
        ``socks5://user:pass@host:port``); httpx performs the proxy handshake
        and authentication itself. SOCKS support comes from the ``httpx[socks]``
        extra pinned in ``requirements.txt``.
        """
        limits = httpx.Limits(
            max_connections=200,
            max_keepalive_connections=50,
            keepalive_expiry=30.0,
        )
        timeout = httpx.Timeout(self.timeout, connect=15.0)
        if proxy_url:
            return httpx.AsyncClient(
                proxy=proxy_url,
                timeout=timeout,
                limits=limits,
                follow_redirects=True,
            )
        return httpx.AsyncClient(timeout=timeout, limits=limits, follow_redirects=True)

    @staticmethod
    def is_proxy_error(exc: BaseException) -> bool:
        """Whether an exception looks like a proxy/transport failure."""
        text = str(exc).lower()
        markers = (
            "proxy",
            "socks",
            "tunnel",
            "407",
            "connection refused",
            "connection reset",
            "timed out",
            "getaddrinfo",
            "name or service not known",
        )
        return any(marker in text for marker in markers)

    @staticmethod
    def _transport_message(base: str, proxy_url: str | None) -> str:
        """Annotate a transport error so proxy problems are obvious."""
        if not proxy_url:
            return base
        return f"{base} (via proxy {_mask_proxy_url(proxy_url)})"

    # ── request building ──────────────────────────────────────
    @abstractmethod
    def endpoint(self, base_url: str, api_path: str, path: str) -> str:
        """Compose the absolute URL for an upstream endpoint."""

    @abstractmethod
    def auth_headers(self, api_key: str) -> dict[str, str]:
        """Return the authentication headers for a key."""

    @abstractmethod
    def prepare_chat_payload(self, payload: dict[str, Any], model_id: str) -> dict[str, Any]:
        """Translate a unified OpenAI-style payload into upstream form."""

    @abstractmethod
    def extract_text(self, payload: dict[str, Any]) -> str:
        """Pull the assistant text out of a completion payload."""

    @abstractmethod
    def parse_models(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Normalize an upstream ``/models`` payload into OpenAI shape."""

    # ── calls ─────────────────────────────────────────────────
    async def chat_completion(
        self,
        *,
        base_url: str,
        api_path: str,
        api_key: str,
        payload: dict[str, Any],
        model_id: str,
        proxy_url: str | None = None,
    ) -> tuple[dict[str, Any], int, int]:
        """Perform a non-streaming chat completion.

        Returns ``(payload, status_code, latency_ms)``.
        """
        import time

        url = self.endpoint(base_url, api_path, "/chat/completions")
        body = self.prepare_chat_payload(payload, model_id)
        headers = {"Content-Type": "application/json", **self.auth_headers(api_key)}

        started = time.perf_counter()
        try:
            async with self.build_client(proxy_url) as client:
                response = await client.post(url, json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise UpstreamError(
                self._transport_message(f"Upstream timeout: {exc}", proxy_url),
                retryable=True,
                via_proxy=bool(proxy_url),
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamError(
                self._transport_message(f"Upstream connection error: {exc}", proxy_url),
                retryable=True,
                via_proxy=bool(proxy_url),
            ) from exc

        latency_ms = int((time.perf_counter() - started) * 1000)

        if response.status_code >= 400:
            raise UpstreamError(
                f"Upstream returned HTTP {response.status_code}",
                status_code=response.status_code,
                body=response.text[:2000],
                retryable=self.is_retryable_status(response.status_code),
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise UpstreamError(
                "Upstream returned a non-JSON response",
                status_code=response.status_code,
                body=response.text[:2000],
                retryable=True,
            ) from exc

        return data, response.status_code, latency_ms

    async def stream_chat_completion(
        self,
        *,
        base_url: str,
        api_path: str,
        api_key: str,
        payload: dict[str, Any],
        model_id: str,
        proxy_url: str | None = None,
    ) -> AsyncIterator[bytes]:
        """Stream raw SSE bytes from the upstream provider.

        The connection is opened eagerly so that authentication / routing
        failures surface *before* any byte reaches the client, which is what
        makes transparent mid-flight retries possible.
        """
        url = self.endpoint(base_url, api_path, "/chat/completions")
        body = self.prepare_chat_payload(payload, model_id)
        body["stream"] = True
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            **self.auth_headers(api_key),
        }

        client = self.build_client(proxy_url)
        try:
            request = client.build_request("POST", url, json=body, headers=headers)
            response = await client.send(request, stream=True)
        except httpx.TimeoutException as exc:
            await client.aclose()
            raise UpstreamError(
                self._transport_message(f"Upstream timeout: {exc}", proxy_url),
                retryable=True,
                via_proxy=bool(proxy_url),
            ) from exc
        except httpx.HTTPError as exc:
            await client.aclose()
            raise UpstreamError(
                self._transport_message(f"Upstream connection error: {exc}", proxy_url),
                retryable=True,
                via_proxy=bool(proxy_url),
            ) from exc

        if response.status_code >= 400:
            raw = await response.aread()
            await response.aclose()
            await client.aclose()
            raise UpstreamError(
                f"Upstream returned HTTP {response.status_code}",
                status_code=response.status_code,
                body=raw.decode("utf-8", errors="replace")[:2000],
                retryable=self.is_retryable_status(response.status_code),
                via_proxy=bool(proxy_url),
            )

        async def _iterator() -> AsyncIterator[bytes]:
            try:
                async for chunk in response.aiter_bytes():
                    if chunk:
                        yield chunk
            finally:
                await response.aclose()
                await client.aclose()

        return _iterator()

    async def list_models(
        self,
        *,
        base_url: str,
        api_path: str,
        api_key: str,
        proxy_url: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch the upstream model list."""
        url = self.endpoint(base_url, api_path, "/models")
        headers = self.auth_headers(api_key)
        try:
            async with self.build_client(proxy_url) as client:
                response = await client.get(url, headers=headers)
        except httpx.TimeoutException as exc:
            raise UpstreamError(f"Upstream timeout: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Upstream connection error: {exc}", retryable=True) from exc

        if response.status_code >= 400:
            raise UpstreamError(
                f"Upstream returned HTTP {response.status_code}",
                status_code=response.status_code,
                body=response.text[:2000],
                retryable=self.is_retryable_status(response.status_code),
            )
        try:
            return self.parse_models(response.json())
        except ValueError as exc:
            raise UpstreamError(
                "Upstream returned a non-JSON model list", retryable=True
            ) from exc

    # ── helpers ───────────────────────────────────────────────
    @staticmethod
    def is_retryable_status(status_code: int) -> bool:
        """Whether a status code should trigger a failover to another key."""
        return status_code in (401, 403, 408, 409, 425, 429) or status_code >= 500
