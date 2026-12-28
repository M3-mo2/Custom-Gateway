"""Shared helpers: key masking, URL normalization, status badges."""

from __future__ import annotations

import re
from urllib.parse import quote, unquote, urlparse

from app.database.models import KeyStatus

_URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)


def mask_key(value: str, visible: int = 4) -> str:
    """Mask a secret, keeping a short recognizable prefix and suffix.

    ``sk-1234567890abcdef`` -> ``sk-****cdef``
    """
    if not value:
        return "—"
    value = value.strip()
    if len(value) <= visible * 2:
        return value[:1] + "****" + value[-1:] if len(value) > 2 else "****"
    prefix = value[:3] if value[:3].isalnum() or "-" in value[:3] else value[:2]
    return f"{prefix}****{value[-visible:]}"


def normalize_base_url(raw: str) -> str:
    """Validate and normalize a provider base URL (no trailing slash)."""
    url = (raw or "").strip()
    if not url:
        raise ValueError("Base URL cannot be empty.")
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Base URL must start with http:// or https://")
    if not parsed.netloc or "." not in parsed.netloc and parsed.netloc != "localhost":
        raise ValueError("Base URL host looks invalid.")
    if not _URL_RE.match(url):
        raise ValueError("Base URL is not a valid URL.")
    return url.rstrip("/")


def normalize_proxy_url(raw: str) -> str | None:
    """Validate an optional proxy URL (http/https/socks5)."""
    url = (raw or "").strip()
    if not url or url.lower() in ("none", "-", "skip"):
        return None
    if "://" not in url:
        url = "http://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https", "socks5", "socks5h", "socks4"):
        raise ValueError("Proxy must use http://, https:// or socks5://")
    if not parsed.netloc:
        raise ValueError("Proxy URL host is missing.")
    return url


# ── proxy pool parsing ────────────────────────────────────────
class ProxyParseError(ValueError):
    """Raised when a proxy line cannot be parsed into a usable proxy."""


#: Protocols accepted in the global proxy pool.
PROXY_PROTOCOLS = ("http", "https", "socks5", "socks5h", "socks4")
DEFAULT_PROXY_PROTOCOL = "http"

_HOST_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def parse_proxy_line(raw: str, default_protocol: str = DEFAULT_PROXY_PROTOCOL) -> dict:
    """Parse one proxy definition into its normalized components.

    Accepted inputs::

        45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9      # IP:PORT:USER:PASS
        45.38.107.97:6014                            # IP:PORT (no auth)
        http://user:pass@45.38.107.97:6014           # URL form
        socks5://user:pass@45.38.107.97:6014         # URL form with protocol
        user:pass@45.38.107.97:6014                  # scheme-less URL form

    Returns a dict with ``url``, ``protocol``, ``host``, ``port``, ``username``
    and ``password``. Raises :class:`ProxyParseError` on invalid input.
    """
    line = (raw or "").strip()
    if not line:
        raise ProxyParseError("Empty proxy line.")

    protocol = (default_protocol or DEFAULT_PROXY_PROTOCOL).lower()
    if protocol not in PROXY_PROTOCOLS:
        protocol = DEFAULT_PROXY_PROTOCOL

    username: str | None = None
    password: str | None = None
    host: str
    port: int

    if "://" in line:
        parsed = urlparse(line)
        scheme = (parsed.scheme or "").lower()
        if scheme not in PROXY_PROTOCOLS:
            raise ProxyParseError(f"Unsupported proxy protocol '{scheme}'.")
        protocol = scheme
        host = parsed.hostname or ""
        try:
            port = parsed.port or 0
        except ValueError as exc:
            raise ProxyParseError("Invalid proxy port.") from exc
        if parsed.username:
            username = unquote(parsed.username)
        if parsed.password:
            password = unquote(parsed.password)
    else:
        # Bare forms: IP:PORT, IP:PORT:USER:PASS, or USER:PASS@IP:PORT
        if "@" in line:
            credentials, _, hostport = line.rpartition("@")
            host, _, port_str = hostport.rpartition(":")
            if not host or not port_str.isdigit():
                raise ProxyParseError("Invalid host:port in proxy URL.")
            port = int(port_str)
            if ":" in credentials:
                username, _, password = credentials.partition(":")
            else:
                username = credentials or None
        else:
            parts = line.split(":")
            if len(parts) == 2:
                host, port_str = parts
                if not port_str.isdigit():
                    raise ProxyParseError("Invalid proxy port.")
                port = int(port_str)
            elif len(parts) == 4:
                host, port_str, username, password = parts
                if not port_str.isdigit():
                    raise ProxyParseError("Invalid proxy port.")
                port = int(port_str)
            elif len(parts) == 3:
                # IP:PORT:USER (no password)
                host, port_str, username = parts
                if not port_str.isdigit():
                    raise ProxyParseError("Invalid proxy port.")
                port = int(port_str)
            else:
                raise ProxyParseError(
                    "Unrecognized proxy format. Use IP:PORT:USER:PASS or a proxy URL."
                )

    host = (host or "").strip()
    if not host or not _HOST_RE.match(host):
        raise ProxyParseError("Invalid proxy host.")
    if not (0 < port <= 65535):
        raise ProxyParseError("Proxy port out of range.")
    if username is not None and username == "":
        username = None
    if password is not None and password == "":
        password = None

    url = build_proxy_url(protocol, host, port, username, password)
    return {
        "url": url,
        "protocol": protocol,
        "host": host,
        "port": port,
        "username": username,
        "password": password,
    }


def build_proxy_url(
    protocol: str,
    host: str,
    port: int,
    username: str | None = None,
    password: str | None = None,
) -> str:
    """Compose a normalized proxy URL with URL-escaped credentials."""
    auth = ""
    if username:
        auth = quote(username, safe="")
        if password:
            auth += ":" + quote(password, safe="")
        auth += "@"
    return f"{protocol}://{auth}{host}:{port}"


def parse_proxy_lines(
    raw: str, default_protocol: str = DEFAULT_PROXY_PROTOCOL
) -> tuple[list[dict], list[str]]:
    """Parse a newline-separated proxy block.

    Returns ``(parsed, invalid_lines)``. Blank lines are ignored; lines that
    repeat an earlier line in the same block are dropped (they are reported as
    duplicates by the repository layer, not as invalid).
    """
    parsed: list[dict] = []
    invalid: list[str] = []
    seen: set[str] = set()

    for line in (raw or "").splitlines():
        candidate = line.strip()
        if not candidate:
            continue
        try:
            entry = parse_proxy_line(candidate, default_protocol)
        except ProxyParseError:
            invalid.append(candidate)
            continue
        if entry["url"] in seen:
            continue
        seen.add(entry["url"])
        parsed.append(entry)

    return parsed, invalid


def count_block_duplicates(
    raw: str, default_protocol: str = DEFAULT_PROXY_PROTOCOL
) -> int:
    """Count lines that repeat an earlier line within the same pasted block."""
    seen: set[str] = set()
    duplicates = 0
    for line in (raw or "").splitlines():
        candidate = line.strip()
        if not candidate:
            continue
        try:
            entry = parse_proxy_line(candidate, default_protocol)
        except ProxyParseError:
            continue
        if entry["url"] in seen:
            duplicates += 1
        else:
            seen.add(entry["url"])
    return duplicates


def mask_proxy(host: str, port: int, username: str | None = None) -> str:
    """Display form of a proxy: ``host:port`` (credentials never shown)."""
    return f"{host}:{port}"


def proxy_display(proxy) -> str:
    """Display form for a Proxy row or proxy-like object."""
    host = getattr(proxy, "host", "")
    port = getattr(proxy, "port", "")
    return f"{host}:{port}" if host else "—"


def status_badge(status: KeyStatus | str) -> str:
    """Human-readable emoji badge for a key health status."""
    value = status.value if isinstance(status, KeyStatus) else str(status)
    return {
        KeyStatus.ACTIVE.value: "🟢 Active",
        KeyStatus.RATE_LIMITED.value: "🟡 Rate-Limited",
        KeyStatus.FAILED.value: "🔴 Failed",
    }.get(value, "⚪ Unknown")


def status_dot(status: KeyStatus | str) -> str:
    """Compact emoji dot for a key health status."""
    value = status.value if isinstance(status, KeyStatus) else str(status)
    return {
        KeyStatus.ACTIVE.value: "🟢",
        KeyStatus.RATE_LIMITED.value: "🟡",
        KeyStatus.FAILED.value: "🔴",
    }.get(value, "⚪")


def strategy_label(strategy) -> str:
    """Human-readable routing strategy name."""
    value = getattr(strategy, "value", str(strategy))
    return {
        "sequential": "Sequential (Failover)",
        "round_robin": "Round-Robin (Load Balance)",
    }.get(value, value)


def humanize_seconds(seconds: float) -> str:
    """Format a duration in seconds for UI display."""
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {secs}s" if secs else f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m"


def truncate(text: str, limit: int = 60) -> str:
    """Collapse whitespace and cut to limit with an ellipsis."""
    cleaned = " ".join((text or "").split())
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1] + "…"
