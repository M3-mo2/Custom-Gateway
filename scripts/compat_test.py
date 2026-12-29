"""Regression checks for thinking-off payloads and model-id compatibility."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP_DB = Path(tempfile.mkdtemp(prefix="aigw-compat-")) / "test.db"
os.environ["DATABASE_PATH"] = str(TMP_DB)
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["INITIAL_ADMIN_ID"] = "6508129575"

import httpx  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from app.core.routing import RoutingError, engine  # noqa: E402
from app.core.thinking import payload_variants, thinking_disabled  # noqa: E402
from app.database.models import KeyStatus  # noqa: E402
from app.database.repository import (  # noqa: E402
    ApiKeyRepository,
    ModelRepository,
    ProviderRepository,
)
from app.database.session import init_database, session_scope  # noqa: E402

PASS, FAIL = [], []
GOOD_KEY = "sk-compat-good-000000000000"


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(name)
        print(f"  OK {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL {name} {detail}")


upstream = FastAPI()
CALLS: list[dict] = []


@upstream.post("/v1/chat/completions")
async def chat(request: Request):
    body = await request.json()
    CALLS.append(body)
    model = body.get("model")

    if model == "bad-request-model":
        return JSONResponse(
            status_code=400,
            content={"error": {"message": "messages must not be empty"}},
        )
    if body.get("strict_thinking") or body.get("thinking") or body.get("enable_thinking"):
        return JSONResponse(
            status_code=400,
            content={"error": {"message": "Unsupported parameter: thinking"}},
        )
    if body.get("reasoning") == {"effort": "none"}:
        return JSONResponse(
            status_code=400,
            content={"error": {"message": "Unsupported parameter: reasoning"}},
        )
    meta = body.get("metadata") or {}
    if meta.get("ok_model") and model != "deepseek-ai/DeepSeek-V4.1-Flash-1017":
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "message": "Invalid model id: DeepSeek-V4.1-Flash-1017"
                }
            },
        )
    return {
        "id": "chatcmpl-compat",
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "OK"},
                "finish_reason": "stop",
            }
        ],
    }


@upstream.get("/v1/models")
async def models(request: Request):
    return {
        "object": "list",
        "data": [
            {"id": "gpt-4o"},
            {"id": "deepseek-v4.1-flash:free"},
            {"id": "deepseek-ai/DeepSeek-V4.1-Flash-1017"},
        ],
    }


async def main() -> int:
    await init_database()
    import uvicorn

    config = uvicorn.Config(
        upstream, host="127.0.0.1", port=8947, log_level="error", access_log=False
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    for _ in range(100):
        if server.started:
            break
        await asyncio.sleep(0.05)

    async with session_scope() as session:
        provider = await ProviderRepository(session).create(
            name="CompatUpstream", base_url="http://127.0.0.1:8947"
        )
        provider_id = provider.id
    async with session_scope() as session:
        await ApiKeyRepository(session).add_keys(provider_id, [GOOD_KEY])
    async with session_scope() as session:
        models_added, _ = await ModelRepository(session).add_models(
            provider_id,
            ["deepseek-v4.1-flash:free", "bad-request-model"],
        )
        await ModelRepository(session).add_models(provider_id, ["wrong-model"])
        wrong = next(m for m in models_added if m.model_id != "wrong-model")
        _ = wrong
    async with session_scope() as session:
        repo = ModelRepository(session)
        for row in await repo.list_for_provider(provider_id):
            if row.model_id == "wrong-model":
                row.upstream_model_id = "wrong-model"
            elif row.model_id == "deepseek-v4.1-flash:free":
                row.upstream_model_id = None
        await session.flush()

    print("\n=== thinking helpers ===")
    for name, payload in {
        "reasoning_effort none": {"reasoning_effort": "none", "messages": []},
        "reasoning effort none": {"reasoning": {"effort": "none"}, "messages": []},
        "thinking disabled": {"thinking": {"type": "disabled"}, "messages": []},
        "thinking false": {"thinking": False, "messages": []},
        "enable_thinking false": {"enable_thinking": False, "messages": []},
        "chat_template_kwargs": {
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [],
        },
    }.items():
        check(name, thinking_disabled(payload))
    check("thinking enabled not disabled", not thinking_disabled({"reasoning_effort": "high"}))
    variants = list(payload_variants({"messages": [], "reasoning": {"effort": "none"}}))
    check("variants produced", len(variants) == 3 and variants[-1] == {"messages": []})

    print("\n=== model id prefix resolution ===")
    result = await engine.route_chat_completion(
        model_id="cm/deepseek-v4.1-flash:free",
        payload={
            "model": "cm/deepseek-v4.1-flash:free",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    check("prefixed model resolves", result.payload["choices"][0]["message"]["content"] == "OK")

    print("\n=== thinking disabled dialect fallback ===")
    CALLS.clear()
    result = await engine.route_chat_completion(
        model_id="deepseek-v4.1-flash:free",
        payload={
            "model": "deepseek-v4.1-flash:free",
            "messages": [{"role": "user", "content": "hi"}],
            "thinking": {"type": "disabled"},
        },
    )
    check("thinking disabled request succeeds", result.payload["choices"][0]["message"]["content"] == "OK")
    check("retried with normalized payload", CALLS[-1].get("reasoning_effort") == "none", str(CALLS[-1]))
    check("payload variants max 3 calls", len(CALLS) == 2, str(len(CALLS)))

    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        check("healthy key not cooled down", keys[0].status == KeyStatus.ACTIVE, str(keys[0].status))

    print("\n=== invalid upstream model id auto-fallback ===")
    CALLS.clear()
    result = await engine.route_chat_completion(
        model_id="wrong-model",
        payload={
            "model": "wrong-model",
            "messages": [{"role": "user", "content": "hi"}],
            "metadata": {"ok_model": True},
            "max_tokens": 5,
        },
    )
    check("invalid model id recovered", result.payload["choices"][0]["message"]["content"] == "OK")
    check(
        "retried with provider-valid id",
        CALLS[-1].get("model") == "deepseek-ai/DeepSeek-V4.1-Flash-1017",
        str(CALLS),
    )

    print("\n=== non-retryable 400 is not a key failure ===")
    CALLS.clear()
    try:
        await engine.route_chat_completion(
            model_id="bad-request-model",
            payload={
                "model": "bad-request-model",
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
        check("client 400 raised", False)
    except RoutingError as exc:
        check("client 400 status preserved", exc.status_code == 400, str(exc.status_code))
        check("upstream message surfaced", "messages must not be empty" in exc.message, exc.message)
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        check("key still ACTIVE after client 400", keys[0].status == KeyStatus.ACTIVE, str(keys[0].status))
        check("key error count unchanged", keys[0].error_count == 0, str(keys[0].error_count))

    server.should_exit = True
    await task
    print(f"\nPASSED: {len(PASS)}   FAILED: {len(FAIL)}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
