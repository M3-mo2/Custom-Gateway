"""Reasoning / thinking control normalization helpers.

OpenAI-compatible clients express "turn thinking off" (and thinking effort) in
several incompatible shapes: ``reasoning_effort``, ``reasoning``, ``thinking``,
``enable_thinking`` or ``chat_template_kwargs.enable_thinking``.  A gateway
must not let a harmless extra dialect break an otherwise valid request against
an upstream that understands a different one.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

#: Values that mean "do not think" across the supported dialects.
_DISABLED_STRINGS = {"none", "off", "disabled", "false"}

#: Top-level fields that only exist to control reasoning.
THINKING_FIELDS = (
    "reasoning_effort",
    "reasoning",
    "thinking",
    "enable_thinking",
    "include_reasoning",
    "reasoning_budget",
    "thinking_budget",
    "thinking_config",
    "reasoning_config",
)

#: Zero-valued budget aliases that also mean "no thinking".
_BUDGET_FIELDS = (
    "reasoning_budget",
    "thinking_budget",
    "budget_tokens",
    "max_tokens",
    "max_thinking_tokens",
)


def _is_disabled_value(value: Any) -> bool:
    if value is False:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
        return True
    if isinstance(value, str):
        return value.strip().lower() in _DISABLED_STRINGS
    return False


def _nested_disabled(value: Any) -> bool:
    """Whether a ``thinking`` / ``reasoning`` object asks for no thinking."""
    if _is_disabled_value(value):
        return True
    if not isinstance(value, dict):
        return False
    for key in ("enabled", "enable", "include_reasoning"):
        if key in value and _is_disabled_value(value.get(key)):
            return True
    if "type" in value and _is_disabled_value(value.get("type")):
        return True
    for key in ("effort", "mode", "level"):
        if key in value and _is_disabled_value(value.get(key)):
            return True
    for key in _BUDGET_FIELDS:
        if key in value and _is_disabled_value(value.get(key)):
            return True
    return False


def thinking_disabled(payload: dict[str, Any]) -> bool:
    """True when the client asked for reasoning/thinking to be turned off."""
    if "reasoning_effort" in payload and _is_disabled_value(
        payload.get("reasoning_effort")
    ):
        return True
    if "enable_thinking" in payload and _is_disabled_value(
        payload.get("enable_thinking")
    ):
        return True
    for key in ("reasoning", "thinking", "thinking_config", "reasoning_config"):
        if key in payload and _nested_disabled(payload.get(key)):
            return True
    for key in ("reasoning_budget", "thinking_budget"):
        if key in payload and _is_disabled_value(payload.get(key)):
            return True
    template = payload.get("chat_template_kwargs")
    if isinstance(template, dict) and _is_disabled_value(
        template.get("enable_thinking")
    ):
        return True
    return False


def has_thinking_fields(payload: dict[str, Any]) -> bool:
    """True when the payload carries any reasoning/thinking control field."""
    if any(key in payload for key in THINKING_FIELDS):
        return True
    template = payload.get("chat_template_kwargs")
    return isinstance(template, dict) and "enable_thinking" in template


def strip_thinking_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``payload`` without any thinking/reasoning controls."""
    cleaned = dict(payload)
    for key in THINKING_FIELDS:
        cleaned.pop(key, None)
    template = cleaned.get("chat_template_kwargs")
    if isinstance(template, dict):
        template = {k: v for k, v in template.items() if k != "enable_thinking"}
        if template:
            cleaned["chat_template_kwargs"] = template
        else:
            cleaned.pop("chat_template_kwargs", None)
    return cleaned


def normalized_disabled_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Canonical OpenAI-compatible form for an explicit "thinking off"."""
    cleaned = strip_thinking_fields(payload)
    cleaned["reasoning_effort"] = "none"
    return cleaned


def payload_variants(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield progressively more conservative payload shapes.

    The original payload is always tried first so providers that understand the
    client's dialect receive it untouched.  If an upstream rejects it because
    of a thinking/reasoning parameter, callers retry with the remaining shapes.
    """
    seen: list[dict[str, Any]] = [copy.deepcopy(payload)]
    yield seen[0]

    if not has_thinking_fields(payload):
        return

    if thinking_disabled(payload):
        candidate = normalized_disabled_payload(payload)
        if candidate not in seen:
            seen.append(candidate)
            yield candidate

    candidate = strip_thinking_fields(payload)
    if candidate not in seen:
        yield candidate
