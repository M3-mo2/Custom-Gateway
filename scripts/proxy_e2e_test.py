"""End-to-end test: real HTTP proxy in the middle of gateway -> upstream.

Starts:
  * a fake upstream provider (port 8951)
  * a real forwarding HTTP proxy that requires Basic auth (port 8952)
  * the gateway app in-process

Then verifies that a key with a bound proxy reaches the upstream *through* the
proxy, that proxy auth is honoured, and that a broken proxy fails over cleanly.
"""

from __future__ import annotations

import asyncio
import base64
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP_DB = Path(tempfile.mkdtemp(prefix="aigw-proxy-")) / "proxy.db"
os.environ["DATABASE_PATH"] = str(TMP_DB)
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["INITIAL_ADMIN_ID"] = "6508129575"
os.environ["MAX_RETRY_ATTEMPTS"] = "4"

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from app.core.routing import engine  # noqa: E402
from app.core.utils import parse_proxy_line  # noqa: E402
from app.database.models import ProxyStatus  # noqa: E402
from app.database.repository import (  # noqa: E402
    ApiKeyRepository,
    GatewayKeyRepository,
    ModelRepository,
    ProviderRepository,
    ProxyRepository,
)
from app.database.session import init_database, session_scope  # noqa: E402
from app.gateway.app import create_app  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append(name)
    print(f"  {'✅' if cond else '❌'} {name} {'' if cond else detail}")


# ──────────────────────────────────────────────────────────────
#  Fake upstream
# ──────────────────────────────────────────────────────────────
upstream = FastAPI()
UPSTREAM_HITS = {"n": 0}


@upstream.post("/v1/chat/completions")
async def upstream_chat(request: Request):
    body = await request.json()
    UPSTREAM_HITS["n"] += 1
    return {
        "id": "chatcmpl-proxy",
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


@upstream.get("/v1/models")
async def upstream_models():
    return {"object": "list", "data": [{"id": "gpt-4o", "owned_by": "proxy-test"}]}


# ──────────────────────────────────────────────────────────────
#  Real forwarding HTTP proxy with Basic auth
# ──────────────────────────────────────────────────────────────
PROXY_USER = "tlvkfzgu"
PROXY_PASS = "ku94pujyyfe9"
PROXY_HITS = {"n": 0, "auth_ok": 0, "auth_bad": 0}

proxy_app = FastAPI()


@proxy_app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def forward(request: Request, path: str):
    """Minimal HTTP forward proxy: authenticate, then relay the request."""
    header = request.headers.get("proxy-authorization", "")
    expected = "Basic " + base64.b64encode(
        f"{PROXY_USER}:{PROXY_PASS}".encode()
    ).decode()

    if header != expected:
        PROXY_HITS["auth_bad"] += 1
        return JSONResponse(
            status_code=407,
            content={"error": "Proxy Authentication Required"},
            headers={"Proxy-Authenticate": 'Basic realm="test-proxy"'},
        )

    PROXY_HITS["auth_ok"] += 1
    PROXY_HITS["n"] += 1

    target = request.url
    # httpx sends absolute-form URLs to a proxy; rebuild the upstream URL.
    if not str(target).startswith("http"):
        host = request.headers.get("host", "")
        target = httpx.URL(f"http://{host}/{path}")

    body = await request.body()
    forward_headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in ("host", "proxy-authorization", "proxy-connection", "content-length")
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        upstream_response = await client.request(
            request.method,
            str(target),
            headers=forward_headers,
            content=body,
        )

    return JSONResponse(
        status_code=upstream_response.status_code,
        content=upstream_response.json(),
    )


async def serve(app, port: int) -> uvicorn.Server:
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    for _ in range(120):
        if server.started:
            break
        await asyncio.sleep(0.05)
    server._task = task  # keep a reference for teardown
    return server


async def main() -> int:
    await init_database()

    print("\n=== 1. Boot upstream + authenticated proxy ===")
    upstream_server = await serve(upstream, 8951)
    proxy_server = await serve(proxy_app, 8952)
    check("upstream listening :8951", upstream_server.started)
    check("proxy listening :8952", proxy_server.started)

    print("\n=== 2. Seed provider, keys, model, gateway key ===")
    async with session_scope() as session:
        provider = await ProviderRepository(session).create(
            name="ProxiedProvider", base_url="http://127.0.0.1:8951"
        )
        pid = provider.id
    async with session_scope() as session:
        await ApiKeyRepository(session).add_keys(pid, ["sk-proxied-key-0001"])
        await ModelRepository(session).add_models(pid, ["gpt-4o"])
    async with session_scope() as session:
        gw = await GatewayKeyRepository(session).create()
        gw_value = gw.key_value

    print("\n=== 3. Import proxy in IP:PORT:USER:PASS form ===")
    entry = parse_proxy_line("127.0.0.1:8952:tlvkfzgu:ku94pujyyfe9")
    check(
        "parsed to http URL with credentials",
        entry["url"] == "http://tlvkfzgu:ku94pujyyfe9@127.0.0.1:8952",
        entry["url"],
    )
    async with session_scope() as session:
        added, dups = await ProxyRepository(session).add_proxies([entry])
        check("proxy stored", len(added) == 1 and not dups)
        proxy_id = added[0].id

    print("\n=== 4. Auto-assign 1:1 to the key ===")
    async with session_scope() as session:
        result = await ProxyRepository(session).auto_assign(pid)
        check("bound 1 proxy to 1 key", result["bound"] == 1, str(result))
        check("no keys left without proxy", result["keys_without_proxy"] == 0, str(result))
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(pid)
        check("key holds proxy_id", keys[0].proxy_id == proxy_id, str(keys[0].proxy_id))
        proxy = await ProxyRepository(session).get(proxy_id)
        check("proxy marked ASSIGNED", proxy.status == ProxyStatus.ASSIGNED, str(proxy.status))
        check("proxy points back at the key", proxy.assigned_key_id == keys[0].id)

    print("\n=== 5. Request routes THROUGH the proxy ===")
    before_proxy_hits = PROXY_HITS["n"]
    before_upstream_hits = UPSTREAM_HITS["n"]

    routed = await engine.route_chat_completion(
        model_id="gpt-4o",
        payload={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
    )
    check("completion succeeded", routed.payload["choices"][0]["message"]["content"] == "OK")
    check(
        "proxy was traversed",
        PROXY_HITS["n"] == before_proxy_hits + 1,
        f"{before_proxy_hits} -> {PROXY_HITS['n']}",
    )
    check(
        "proxy authenticated the request",
        PROXY_HITS["auth_ok"] >= 1 and PROXY_HITS["auth_bad"] == 0,
        str(PROXY_HITS),
    )
    check(
        "upstream reached exactly once",
        UPSTREAM_HITS["n"] == before_upstream_hits + 1,
        str(UPSTREAM_HITS),
    )

    print("\n=== 6. Sticky: the same proxy is reused on every request ===")
    hits_before = PROXY_HITS["n"]
    for _ in range(3):
        await engine.route_chat_completion(
            model_id="gpt-4o",
            payload={"model": "gpt-4o", "messages": [{"role": "user", "content": "again"}]},
        )
    check(
        "proxy used 3 more times (sticky, no rotation)",
        PROXY_HITS["n"] == hits_before + 3,
        f"{hits_before} -> {PROXY_HITS['n']}",
    )
    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(proxy_id)
        check("proxy success counter tracked", proxy.success_count >= 4, str(proxy.success_count))
        keys = await ApiKeyRepository(session).list_for_provider(pid)
        check("binding unchanged after requests", keys[0].proxy_id == proxy_id)

    print("\n=== 7. Gateway HTTP surface through the proxy ===")
    gateway_app = create_app()
    transport = httpx.ASGITransport(app=gateway_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://gw") as client:
        r = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {gw_value}"},
            json={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
        )
        check("gateway returns 200 via proxy", r.status_code == 200, r.text[:200])
        check("gateway response is correct", r.json()["choices"][0]["message"]["content"] == "OK")

    print("\n=== 8. Broken proxy fails over / reports clearly ===")
    # Swap the bound proxy for one pointing at a dead port.
    async with session_scope() as session:
        repo = ProxyRepository(session)
        await repo.unbind_key((await ApiKeyRepository(session).list_for_provider(pid))[0].id)
    async with session_scope() as session:
        dead = parse_proxy_line("127.0.0.1:8999:user:pass")
        added, _ = await ProxyRepository(session).add_proxies([dead])
        dead_id = added[0].id
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(pid)
        ok, _ = await ProxyRepository(session).assign_to_key(dead_id, keys[0].id)
        check("dead proxy assigned", ok)

    from app.core.routing import RoutingError

    try:
        await engine.route_chat_completion(
            model_id="gpt-4o",
            payload={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
        )
        check("dead proxy surfaces an error", False, "request unexpectedly succeeded")
    except RoutingError as exc:
        check("dead proxy surfaces an error", True)
        check(
            "error mentions the proxy",
            "proxy" in exc.message.lower(),
            exc.message[:160],
        )

    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(dead_id)
        check("proxy failure recorded", proxy.error_count >= 1, str(proxy.error_count))

    print("\n=== 8b. Live model tester uses the bound proxy ===")
    from app.core.tester import test_model

    async with session_scope() as session:
        models = await ModelRepository(session).list_for_provider(pid)
        model_pk = models[0].id

    # Section 8 left the key in cooldown from the dead-proxy failure; clear it
    # so the tester exercises the proxy path rather than "no healthy key".
    async with session_scope() as session:
        await ApiKeyRepository(session).reset_statuses(pid)

    # The dead proxy is still bound: the tester must fail through it.
    dead_result = await test_model(model_pk)
    check("tester fails when the bound proxy is dead", not dead_result.ok)
    check(
        "tester error names the proxy",
        "proxy" in (dead_result.error or "").lower(),
        (dead_result.error or "")[:120],
    )

    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(pid)
        await ProxyRepository(session).unbind_key(keys[0].id)
        await ApiKeyRepository(session).reset_statuses(pid)

    live_result = await test_model(model_pk)
    check("tester succeeds once the dead proxy is unbound", live_result.ok, live_result.error or "")
    check("tester response is OK", live_result.response_text.strip() == "OK", live_result.response_text)
    check("tester reports latency in ms", live_result.latency_ms >= 0)

    # Now bind the working proxy and confirm the tester goes through it again.
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(pid)
        ok, _ = await ProxyRepository(session).assign_to_key(proxy_id, keys[0].id)
        check("working proxy re-assigned to the key", ok)

    hits_before = PROXY_HITS["n"]
    proxied_result = await test_model(model_pk)
    check("tester succeeds through the working proxy", proxied_result.ok, proxied_result.error or "")
    check(
        "tester request traversed the proxy",
        PROXY_HITS["n"] == hits_before + 1,
        f"{hits_before} -> {PROXY_HITS['n']}",
    )

    print("\n=== 9. Unbinding restores direct routing ===")
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(pid)
        released = await ProxyRepository(session).unbind_key(keys[0].id)
        check("unbind returned True", released)
        await ApiKeyRepository(session).reset_statuses(pid)
    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(dead_id)
        check("proxy back to AVAILABLE", proxy.status == ProxyStatus.AVAILABLE, str(proxy.status))
        check("proxy detached from key", proxy.assigned_key_id is None)

    hits_before = UPSTREAM_HITS["n"]
    direct = await engine.route_chat_completion(
        model_id="gpt-4o",
        payload={"model": "gpt-4o", "messages": [{"role": "user", "content": "direct"}]},
    )
    check("direct request succeeds after unbind", direct.payload["choices"][0]["message"]["content"] == "OK")
    check("upstream hit directly", UPSTREAM_HITS["n"] == hits_before + 1)

    for server in (upstream_server, proxy_server):
        server.should_exit = True
        await server._task

    print("\n" + "=" * 60)
    print(f"PASSED: {len(PASS)}   FAILED: {len(FAIL)}")
    for f in FAIL:
        print("  -", f)
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
