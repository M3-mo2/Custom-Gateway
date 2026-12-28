"""OpenAI-compatible provider adapter (the default wire format)."""

from __future__ import annotations

from typing import Any

from app.core.adapters.base import ProviderAdapter


class OpenAICompatibleAdapter(ProviderAdapter):
    """Speaks the standard ``/v1/chat/completions`` OpenAI protocol."""

    name = "openai_compatible"

    def endpoint(self, base_url: str, api_path: str, path: str) -> str:
        base = (base_url or "").rstrip("/")
        prefix = (api_path or "").strip()
        if prefix and not prefix.startswith("/"):
            prefix = "/" + prefix
        prefix = prefix.rstrip("/")
        if prefix and base.endswith(prefix):
            prefix = ""
        return f"{base}{prefix}{path}"

    def auth_headers(self, api_key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {api_key}"}

    def prepare_chat_payload(
        self, payload: dict[str, Any], model_id: str
    ) -> dict[str, Any]:
        body = dict(payload)
        body["model"] = model_id
        if body.get("stream"):
            # Ask upstreams that support it to emit a trailing usage chunk.
            body.setdefault("stream_options", {"include_usage": True})
        else:
            body.pop("stream_options", None)
        return body

    def extract_text(self, payload: dict[str, Any]) -> str:
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            return ""
        first = choices[0] or {}
        message = first.get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            return "".join(parts)
        if isinstance(first.get("text"), str):
            return first["text"]
        return ""

    def parse_models(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw, list):
            return []
        models: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, str):
                models.append({"id": item, "object": "model", "owned_by": "upstream"})
            elif isinstance(item, dict) and item.get("id"):
                models.append(
                    {
                        "id": str(item["id"]),
                        "object": "model",
                        "owned_by": str(item.get("owned_by", "upstream")),
                    }
                )
        return models
