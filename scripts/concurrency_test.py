"""Concurrency test: parallel gateway requests against SQLite (WAL)."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP_DB = Path(tempfile.mkdtemp(prefix="aigw-conc-")) / "conc.db"
os.environ["DATABASE_PATH"] = str(TMP_DB)
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["INITIAL_ADMIN_ID"] = "6508129575"
os.environ["MAX_RETRY_ATTEMPTS"] = "6"

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402

from app.database.models import RoutingStrategy  # noqa: E402
from app.database.repository import (  # noqa: E402
    ApiKeyRepository,
    GatewayKeyRepository,
    ModelRepository,
    ProviderRepository,
)
from app.database.session import init_database, session_scope  # noqa: E402
from app.gateway.app import create_app  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append(name)
    print(f"  {'✅' if cond else '❌'} {name} {'' if cond else detail}")


upstream = FastAPI()
HITS = {"n": 0}


@upstream.post("/v1/chat/completions")
async def upstream_chat(request: Request):
    body = await request.json()
    HITS["n"] += 1
    await asyncio.sleep(0.02)
    return {
        "id": "chatcmpl-conc",
        "object": "chat.completion",
        "model": body["model"],
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "OK"},
                "finish_reason": "stop",
            }
        ],
    }


async def main() -> int:
    await init_database()

    config = uvicorn.Config(
        upstream, host="127.0.0.1", port=8932, log_level="error", access_log=False
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    for _ in range(100):
        if server.started:
            break
        await asyncio.sleep(0.05)
    check("upstream started", server.started)

    async with session_scope() as session:
        provider = await ProviderRepository(session).create(
            name="ConcProvider", base_url="http://127.0.0.1:8932"
        )
        pid = provider.id
    async with session_scope() as session:
        await ProviderRepository(session).set_strategy(pid, RoutingStrategy.ROUND_ROBIN)
        await ApiKeyRepository(session).add_keys(
            pid, [f"sk-conc-key-{i:04d}" for i in range(6)]
        )
        await ModelRepository(session).add_models(pid, ["conc-model"])
    async with session_scope() as session:
        gw = await GatewayKeyRepository(session).create()
        gw_value = gw.key_value

    app = create_app()
    transport = httpx.ASGITransport(app=app)

    print("\n=== 60 concurrent requests ===")
    async with httpx.AsyncClient(transport=transport, base_url="http://gw") as client:
        async def one(i: int):
            r = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {gw_value}"},
                json={
                    "model": "conc-model",
                    "messages": [{"role": "user", "content": f"req {i}"}],
                },
            )
            return r.status_code, r.json()

        results = await asyncio.gather(*[one(i) for i in range(60)], return_exceptions=True)

    errors = [r for r in results if isinstance(r, Exception)]
    check("no exceptions raised", not errors, str(errors[:2]))
    codes = [r[0] for r in results if not isinstance(r, Exception)]
    check("all 60 requests returned 200", all(c == 200 for c in codes), str(sorted(set(codes))))
    contents = [
        r[1]["choices"][0]["message"]["content"]
        for r in results
        if not isinstance(r, Exception)
    ]
    check("all responses correct", all(c == "OK" for c in contents))

    print("\n=== Round-robin distribution under load ===")
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(pid)
    counts = [k.success_count for k in keys]
    check("total successes == 60", sum(counts) == 60, str(counts))
    check("load spread across all 6 keys", all(c > 0 for c in counts), str(counts))
    check("distribution is even (±3)", max(counts) - min(counts) <= 3, str(counts))

    print("\n=== Counters persisted ===")
    async with session_scope() as session:
        gw = await GatewayKeyRepository(session).get_by_value(gw_value)
        check("gateway key counted 60", gw.request_count == 60, gw.request_count)
    async with session_scope() as session:
        from app.database.repository import RequestLogRepository

        stats = await RequestLogRepository(session).stats()
        check("60 request logs written", stats["total"] == 60, str(stats))
        check("no request errors logged", stats["errors"] == 0, str(stats))
    async with session_scope() as session:
        models = await ModelRepository(session).list_for_provider(pid)
        check("model request counter == 60", models[0].request_count == 60, models[0].request_count)

    check("upstream hit 60 times", HITS["n"] == 60, HITS["n"])

    server.should_exit = True
    await task

    print("\n" + "=" * 60)
    print(f"PASSED: {len(PASS)}   FAILED: {len(FAIL)}")
    for f in FAIL:
        print("  -", f)
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
