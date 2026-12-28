"""End-to-end smoke test: fake upstream provider + real gateway + routing."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Configure an isolated database before importing app modules.
TMP_DB = Path(tempfile.mkdtemp(prefix="aigw-")) / "test.db"
os.environ["DATABASE_PATH"] = str(TMP_DB)
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["INITIAL_ADMIN_ID"] = "6508129575"

import httpx  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse  # noqa: E402

from app.config import settings  # noqa: E402
from app.core.routing import engine  # noqa: E402
from app.core.tester import test_model  # noqa: E402
from app.core.utils import mask_key, normalize_base_url, status_badge  # noqa: E402
from app.database.models import KeyStatus, RoutingStrategy  # noqa: E402
from app.database.repository import (  # noqa: E402
    AdminRepository,
    ApiKeyRepository,
    GatewayKeyRepository,
    ModelRepository,
    ProviderRepository,
)
from app.database.session import init_database, session_scope  # noqa: E402
from app.gateway.app import create_app  # noqa: E402

PASS, FAIL = [], []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(name)
        print(f"  ✅ {name}")
    else:
        FAIL.append(name)
        print(f"  ❌ {name} {detail}")


# ──────────────────────────────────────────────────────────────
#  Fake upstream provider
# ──────────────────────────────────────────────────────────────
GOOD_KEY = "sk-upstream-good-0000000000001234"
BAD_KEY = "sk-upstream-bad-0000000000009999"
RATE_LIMITED_KEY = "sk-upstream-ratelimit-0000004321"

upstream = FastAPI()
CALL_COUNTER = {"n": 0}


def _auth(request: Request) -> str:
    header = request.headers.get("authorization", "")
    return header.replace("Bearer ", "").strip()


@upstream.post("/v1/chat/completions")
async def upstream_chat(request: Request):
    key = _auth(request)
    body = await request.json()
    CALL_COUNTER["n"] += 1

    if key == BAD_KEY:
        return JSONResponse(
            status_code=401,
            content={"error": {"message": "Incorrect API key provided"}},
        )
    if key == RATE_LIMITED_KEY:
        return JSONResponse(
            status_code=429, content={"error": {"message": "Rate limit reached"}}
        )

    if body.get("stream"):
        async def gen():
            for token in ["O", "K"]:
                chunk = {
                    "id": "chatcmpl-test",
                    "object": "chat.completion.chunk",
                    "model": body["model"],
                    "choices": [
                        {"index": 0, "delta": {"content": token}, "finish_reason": None}
                    ],
                }
                yield f"data: {json.dumps(chunk)}\n\n".encode()
            yield b"data: [DONE]\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": body["model"],
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "OK"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
    }


@upstream.get("/v1/models")
async def upstream_models(request: Request):
    if _auth(request) == BAD_KEY:
        return JSONResponse(status_code=401, content={"error": {"message": "bad key"}})
    return {"object": "list", "data": [{"id": "gpt-4o", "owned_by": "fake"}]}


# ──────────────────────────────────────────────────────────────
#  Test runner
# ──────────────────────────────────────────────────────────────
async def main() -> int:
    print("\n=== 1. Unit checks: utils ===")
    check("mask_key keeps prefix+suffix", mask_key("sk-1234567890abcdef") == "sk-****cdef")
    check("mask_key short value", mask_key("abc") == "a****c")
    check("normalize base url strips slash", normalize_base_url("https://api.openai.com/") == "https://api.openai.com")
    check("normalize base url adds scheme", normalize_base_url("api.openai.com") == "https://api.openai.com")
    try:
        normalize_base_url("not a url")
        check("normalize rejects garbage", False)
    except ValueError:
        check("normalize rejects garbage", True)
    check("status badge active", status_badge(KeyStatus.ACTIVE) == "🟢 Active")
    check("status badge rate limited", status_badge(KeyStatus.RATE_LIMITED) == "🟡 Rate-Limited")
    check("status badge failed", status_badge(KeyStatus.FAILED) == "🔴 Failed")

    print("\n=== 2. Database bootstrap ===")
    await init_database()
    async with session_scope() as session:
        admin = await AdminRepository(session).ensure_super_admin(settings.initial_admin_id)
        check("super admin created", admin.is_super and admin.telegram_id == 6508129575)
    async with session_scope() as session:
        allowed = await AdminRepository(session).is_allowed(6508129575)
        denied = await AdminRepository(session).is_allowed(999999)
        check("whitelist allows configured admin", allowed)
        check("whitelist blocks strangers", not denied)

    print("\n=== 3. Start fake upstream + gateway ===")
    gateway_app = create_app()
    gateway_transport = httpx.ASGITransport(app=gateway_app)

    # Bind the fake upstream to a real port so the gateway can reach it via httpx.
    import uvicorn

    upstream_config = uvicorn.Config(
        upstream, host="127.0.0.1", port=8931, log_level="error", access_log=False
    )
    upstream_server = uvicorn.Server(upstream_config)
    upstream_task = asyncio.create_task(upstream_server.serve())
    for _ in range(100):
        if upstream_server.started:
            break
        await asyncio.sleep(0.05)
    check("fake upstream listening on :8931", upstream_server.started)

    print("\n=== 4. Seed provider / keys / models ===")
    async with session_scope() as session:
        provider = await ProviderRepository(session).create(
            name="FakeUpstream", base_url="http://127.0.0.1:8931"
        )
        provider_id = provider.id
    async with session_scope() as session:
        added, skipped = await ApiKeyRepository(session).add_keys(
            provider_id, [GOOD_KEY, BAD_KEY, RATE_LIMITED_KEY]
        )
        check("3 keys added", len(added) == 3, f"got {len(added)}")
    async with session_scope() as session:
        added, skipped = await ApiKeyRepository(session).add_keys(provider_id, [GOOD_KEY])
        check("duplicate key skipped", len(added) == 0 and len(skipped) == 1)
    async with session_scope() as session:
        models_added, _ = await ModelRepository(session).add_models(
            provider_id, ["gpt-4o", "test-model"]
        )
        check("2 models added", len(models_added) == 2)

    print("\n=== 5. Sequential failover ===")
    # Make the first key the bad one so failover must kick in.
    async with session_scope() as session:
        repo = ApiKeyRepository(session)
        keys = await repo.list_for_provider(provider_id)
        # Swap values via a temporary placeholder so the UNIQUE constraint holds.
        keys[0].key_value = "tmp-0"
        keys[1].key_value = "tmp-1"
        keys[2].key_value = "tmp-2"
        await session.flush()
        keys[0].key_value = BAD_KEY
        keys[1].key_value = GOOD_KEY
        keys[2].key_value = RATE_LIMITED_KEY
        # Give them distinct statuses so ordering is deterministic.
        keys[0].status = KeyStatus.ACTIVE
        keys[1].status = KeyStatus.ACTIVE
        keys[2].status = KeyStatus.ACTIVE
        keys[0].consecutive_failures = 0
        keys[1].consecutive_failures = 0
        keys[2].consecutive_failures = 0

    result = await engine.route_chat_completion(
        model_id="gpt-4o",
        payload={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
    )
    check("failover produced a response", result.payload["choices"][0]["message"]["content"] == "OK")
    check("failover used ≥2 attempts", len(result.attempts) >= 2, f"attempts={len(result.attempts)}")
    check("first attempt failed", result.attempts[0].ok is False)
    check("second attempt succeeded", result.attempts[1].ok is True)

    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        bad = next(k for k in keys if k.key_value == BAD_KEY)
        check("bad key marked FAILED", bad.status == KeyStatus.FAILED, bad.status)
        check("bad key error counted", bad.error_count == 1)
        check("bad key error code stored", bad.last_error_code == 401)
        good = next(k for k in keys if k.key_value == GOOD_KEY)
        check("good key success counted", good.success_count == 1)

    print("\n=== 6. Sequential pins to the healthy primary ===")
    before = (await _key_success(provider_id, GOOD_KEY))
    result2 = await engine.route_chat_completion(
        model_id="gpt-4o",
        payload={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi again"}]},
    )
    after = (await _key_success(provider_id, GOOD_KEY))
    check("second request succeeded directly", len(result2.attempts) == 1, f"attempts={len(result2.attempts)}")
    check("same primary key reused", after == before + 1)

    print("\n=== 7. Round-robin load balancing ===")
    async with session_scope() as session:
        await ProviderRepository(session).set_strategy(provider_id, RoutingStrategy.ROUND_ROBIN)
        await ApiKeyRepository(session).reset_statuses(provider_id)
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        # Make all three keys good so rotation is observable.
        for k in keys:
            k.key_value = GOOD_KEY + str(k.id)
        await session.flush()

    # The upstream accepts any key except the exact bad/ratelimit values.
    seen_keys = []
    for _ in range(3):
        r = await engine.route_chat_completion(
            model_id="gpt-4o",
            payload={"model": "gpt-4o", "messages": [{"role": "user", "content": "rr"}]},
        )
        seen_keys.append(r.attempts[0].key_id)
    check("round-robin rotates across 3 keys", len(set(seen_keys)) == 3, f"seen={seen_keys}")

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        check("rr cursor advanced", provider.rr_cursor == 0, f"cursor={provider.rr_cursor}")

    print("\n=== 8. Cooldown release ===")
    async with session_scope() as session:
        repo = ApiKeyRepository(session)
        keys = await repo.list_for_provider(provider_id)
        keys[0].status = KeyStatus.RATE_LIMITED
        from datetime import timedelta
        from app.database.models import utcnow

        keys[0].cooldown_until = utcnow() - timedelta(seconds=5)
        await session.flush()
    released = await engine.release_expired_cooldowns()
    check("expired cooldown released", released >= 1, f"released={released}")
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        check("released key is ACTIVE", keys[0].status == KeyStatus.ACTIVE)

    print("\n=== 9. Model tester ===")
    async with session_scope() as session:
        models = await ModelRepository(session).list_for_provider(provider_id)
        model_pk = models[0].id
    test_result = await test_model(model_pk)
    check("tester succeeded", test_result.ok, test_result.error or "")
    check("tester response is OK", test_result.response_text.strip() == "OK", test_result.response_text)
    check("tester reports latency", test_result.latency_ms >= 0)
    check("tester masks the key", "****" in test_result.key_used, test_result.key_used)
    check("tester reports HTTP status", test_result.status_code == 200)

    print("\n=== 10. Gateway HTTP API ===")
    async with session_scope() as session:
        gw_key = await GatewayKeyRepository(session).create(label="smoke")
        gw_value = gw_key.key_value
    check("gateway key has sk-gw prefix", gw_value.startswith("sk-gw-"))

    async with httpx.AsyncClient(
        transport=gateway_transport, base_url="http://gateway"
    ) as client:
        r = await client.get("/health")
        check("GET /health", r.status_code == 200 and r.json()["status"] == "ok")

        r = await client.get("/v1/models")
        check("GET /v1/models requires auth", r.status_code == 401, r.text[:120])
        check("401 has OpenAI error envelope", "error" in r.json())

        r = await client.get("/v1/models", headers={"Authorization": "Bearer wrong"})
        check("invalid key rejected", r.status_code == 401)

        r = await client.get(
            "/v1/models", headers={"Authorization": f"Bearer {gw_value}"}
        )
        check("GET /v1/models returns models", r.status_code == 200, r.text[:200])
        ids = [m["id"] for m in r.json()["data"]]
        check("models listed dynamically", "gpt-4o" in ids and "test-model" in ids, str(ids))

        r = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {gw_value}"},
            json={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
        )
        check("POST /v1/chat/completions", r.status_code == 200, r.text[:200])
        check("completion content", r.json()["choices"][0]["message"]["content"] == "OK")
        check("provider header present", r.headers.get("X-Gateway-Provider") == "FakeUpstream")
        check("masked key header present", "****" in r.headers.get("X-Gateway-Key-Used", ""))

        r = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {gw_value}"},
            json={"model": "does-not-exist", "messages": [{"role": "user", "content": "hi"}]},
        )
        check("unknown model returns 404", r.status_code == 404, r.text[:200])

        r = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {gw_value}"},
            json={"model": "gpt-4o"},
        )
        check("validation error returns 422", r.status_code == 422, r.text[:200])

        print("\n=== 11. SSE streaming ===")
        chunks = []
        async with client.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {gw_value}"},
            json={
                "model": "gpt-4o",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": True,
            },
        ) as response:
            check("stream status 200", response.status_code == 200)
            check(
                "stream content-type is SSE",
                "text/event-stream" in response.headers.get("content-type", ""),
            )
            async for line in response.aiter_lines():
                if line.strip():
                    chunks.append(line)
        check("stream emitted data frames", len(chunks) >= 3, f"chunks={len(chunks)}")
        check("stream contains [DONE]", any("[DONE]" in c for c in chunks), str(chunks[:2]))
        check("stream contains content", any('"content": "O"' in c or '"content":"O"' in c for c in chunks), str(chunks[:3]))

        print("\n=== 12. Streaming failover before first byte ===")
        async with session_scope() as session:
            repo = ApiKeyRepository(session)
            keys = await repo.list_for_provider(provider_id)
            keys[0].key_value = BAD_KEY
            keys[0].status = KeyStatus.ACTIVE
            keys[0].consecutive_failures = 0
            keys[0].id  # noqa
            await ProviderRepository(session).set_strategy(
                provider_id, RoutingStrategy.SEQUENTIAL
            )
            await session.flush()

        # Force sequential ordering to start from the bad key.
        async with session_scope() as session:
            repo = ApiKeyRepository(session)
            keys = await repo.list_for_provider(provider_id)
            for k in keys:
                k.consecutive_failures = 0
            keys[0].consecutive_failures = 0
            await session.flush()

        stream_chunks = []
        async with client.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {gw_value}"},
            json={
                "model": "gpt-4o",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": True,
            },
        ) as response:
            check("stream failover still returns 200", response.status_code == 200, response.status_code)
            async for line in response.aiter_lines():
                if line.strip():
                    stream_chunks.append(line)
        check("stream failover produced data", any("[DONE]" in c for c in stream_chunks), str(stream_chunks[:3]))

    print("\n=== 13. Usage counters ===")
    async with session_scope() as session:
        gw = await GatewayKeyRepository(session).get_by_value(gw_value)
        check("gateway key request counter incremented", gw.request_count >= 3, gw.request_count)
    async with session_scope() as session:
        from app.database.repository import RequestLogRepository

        stats = await RequestLogRepository(session).stats()
        check("request logs recorded", stats["total"] >= 3, str(stats))

    print("\n=== 14. Bot wiring ===")
    from app.bot.bootstrap import create_dispatcher

    dispatcher = create_dispatcher()
    check("dispatcher has routers", len(dispatcher.sub_routers) >= 1)
    check("whitelist middleware attached", len(dispatcher.message.middleware) >= 1)
    from app.bot import keyboards, texts
    from app.database.repository import ProviderRepository as PR

    async with session_scope() as session:
        provider = await PR(session).get(provider_id)
        models = await ModelRepository(session).list_for_provider(provider_id)
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        kb = keyboards.provider_detail_keyboard(provider)
        check("provider keyboard builds", kb.inline_keyboard is not None)
        kb2 = keyboards.models_keyboard(provider, models)
        check("models keyboard builds", len(kb2.inline_keyboard) >= 2)
        kb3 = keyboards.keys_keyboard(provider, keys)
        check("keys keyboard builds", len(kb3.inline_keyboard) >= 3)
        kb4 = keyboards.model_detail_keyboard(models[0], provider.id)
        flat = [b.text for row in kb4.inline_keyboard for b in row]
        check("🧪 Test Model button exists", any("Test Model" in t for t in flat), str(flat))
        txt = texts.provider_detail_text(provider)
        check("provider text renders", "FakeUpstream" in txt)
        txt2 = texts.test_result_text(test_result)
        check("test result text renders", "ms" in txt2 and "OK" in txt2)
        check("masked keys in UI", "****" in texts.keys_list_text(provider, keys))

    print("\n=== 15. Global proxy pool: bulk parsing ===")
    from app.core.utils import ProxyParseError, parse_proxy_line, parse_proxy_lines
    from app.database.models import ProxyStatus
    from app.database.repository import ProxyRepository

    entry = parse_proxy_line("45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9")
    check(
        "IP:PORT:USER:PASS parsed to http URL",
        entry["url"] == "http://tlvkfzgu:ku94pujyyfe9@45.38.107.97:6014",
        entry["url"],
    )
    check("host/port extracted", entry["host"] == "45.38.107.97" and entry["port"] == 6014)
    check("credentials extracted", entry["username"] == "tlvkfzgu" and entry["password"] == "ku94pujyyfe9")

    url_entry = parse_proxy_line("http://user:pass@1.2.3.4:8080")
    check("http URL form parsed", url_entry["url"] == "http://user:pass@1.2.3.4:8080")
    socks_entry = parse_proxy_line("socks5://user:pass@5.6.7.8:1080")
    check("socks5 URL form keeps protocol", socks_entry["protocol"] == "socks5")
    check("socks5 URL round-trips", socks_entry["url"] == "socks5://user:pass@5.6.7.8:1080")
    check("IP:PORT without auth parses", parse_proxy_line("9.9.9.9:3128")["url"] == "http://9.9.9.9:3128")
    check(
        "default protocol applied to bare lines",
        parse_proxy_line("1.2.3.4:8080", default_protocol="socks5")["protocol"] == "socks5",
    )

    for bad in ("not a proxy", "1.2.3.4", "1.2.3.4:99999", "1.2.3.4:abc", "ftp://1.2.3.4:21"):
        try:
            parse_proxy_line(bad)
            check(f"rejects {bad!r}", False, "unexpectedly parsed")
        except ProxyParseError:
            check(f"rejects {bad!r}", True)

    block = (
        "45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9\n"
        "45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9\n"
        "http://user:pass@1.2.3.4:8080\n"
        "garbage line\n"
        "socks5://user:pass@5.6.7.8:1080\n"
    )
    parsed, invalid = parse_proxy_lines(block)
    check("bulk parse dedupes within the block", len(parsed) == 3, str(len(parsed)))
    check("bulk parse reports invalid lines", invalid == ["garbage line"], str(invalid))

    print("\n=== 16. Proxy pool storage + inventory ===")
    async with session_scope() as session:
        added, duplicates = await ProxyRepository(session).add_proxies(parsed)
        check("proxies stored", len(added) == 3, str(len(added)))
        check("no duplicates on first import", not duplicates)
    async with session_scope() as session:
        added2, duplicates2 = await ProxyRepository(session).add_proxies(parsed)
        check("re-import skips duplicates", len(added2) == 0 and len(duplicates2) == 3)
    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()
        check("all proxies start AVAILABLE", counts == {"total": 3, "available": 3, "assigned": 0}, str(counts))

    print("\n=== 17. Sticky 1:1 auto-assign ===")
    async with session_scope() as session:
        # Provider has 3 keys from the earlier sections; give it a fresh set.
        fresh = await ProviderRepository(session).create(
            name="ProxyProvider", base_url="https://api.proxy-test.example"
        )
        proxy_provider_id = fresh.id
    async with session_scope() as session:
        await ApiKeyRepository(session).add_keys(
            proxy_provider_id, ["sk-pk-1", "sk-pk-2", "sk-pk-3", "sk-pk-4", "sk-pk-5"]
        )

    async with session_scope() as session:
        result = await ProxyRepository(session).auto_assign(proxy_provider_id)
        check("bound as many as proxies available", result["bound"] == 3, str(result))
        check("reports remaining keys without proxy", result["keys_without_proxy"] == 2, str(result))
        check("reports pool exhausted", result["available_left"] == 0, str(result))

    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(proxy_provider_id)
        bound_keys = [k for k in keys if k.proxy_id is not None]
        check("exactly 3 keys got a proxy", len(bound_keys) == 3, str(len(bound_keys)))
        check("each bound key has a distinct proxy", len({k.proxy_id for k in bound_keys}) == 3)
        proxies = await ProxyRepository(session).list_assigned()
        check("each assigned proxy points at a distinct key", len({p.assigned_key_id for p in proxies}) == 3)
        check("assigned proxies are ASSIGNED status", all(p.status == ProxyStatus.ASSIGNED for p in proxies))

    print("\n=== 18. Never overwrites an existing binding ===")
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(proxy_provider_id)
        bound_before = {k.id: k.proxy_id for k in keys if k.proxy_id is not None}
    async with session_scope() as session:
        # Add more proxies, then re-run auto-assign: existing pairs must be intact.
        more, _ = await ProxyRepository(session).add_proxies(
            [parse_proxy_line(f"10.0.0.{i}:8888:u:p") for i in range(1, 4)]
        )
        check("3 more proxies available", len(more) == 3)
    async with session_scope() as session:
        result2 = await ProxyRepository(session).auto_assign(proxy_provider_id)
        check("only the 2 unassigned keys got proxies", result2["bound"] == 2, str(result2))
        check("no keys left without proxy", result2["keys_without_proxy"] == 0, str(result2))
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(proxy_provider_id)
        bound_after = {k.id: k.proxy_id for k in keys if k.proxy_id is not None}
        check(
            "original bindings untouched",
            all(bound_after.get(kid) == pid_ for kid, pid_ in bound_before.items()),
            f"{bound_before} vs {bound_after}",
        )
        check("all 5 keys now bound", len(bound_after) == 5, str(len(bound_after)))

    print("\n=== 19. Lifecycle: key deletion releases the proxy ===")
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(proxy_provider_id)
        victim = next(k for k in keys if k.proxy_id is not None)
        victim_proxy_id = victim.proxy_id
        await ApiKeyRepository(session).delete(victim.id)
    async with session_scope() as session:
        proxy = await ProxyRepository(session).get(victim_proxy_id)
        check("proxy back to AVAILABLE after key delete", proxy.status == ProxyStatus.AVAILABLE, str(proxy.status))
        check("proxy detached from the deleted key", proxy.assigned_key_id is None)
        counts = await ProxyRepository(session).counts()
        check(
            "pool counts reflect the release",
            counts["available"] == 2 and counts["assigned"] == 4 and counts["total"] == 6,
            str(counts),
        )

    print("\n=== 20. Lifecycle: provider deletion releases all its proxies ===")
    async with session_scope() as session:
        await ProviderRepository(session).delete(proxy_provider_id)
    async with session_scope() as session:
        counts = await ProxyRepository(session).counts()
        check("all proxies released after provider delete", counts["assigned"] == 0, str(counts))
        check("every proxy is AVAILABLE again", counts["available"] == counts["total"], str(counts))

    print("\n=== 21. Unbind + clear unassigned ===")
    async with session_scope() as session:
        repo = ProxyRepository(session)
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        available = await repo.list_available()
        ok, _ = await repo.assign_to_key(available[0].id, keys[0].id)
        check("manual assign works", ok)
        check("second assign to same key refused", not (await repo.assign_to_key(available[1].id, keys[0].id))[0])
        check("assign of an already-assigned proxy refused", not (await repo.assign_to_key(available[0].id, keys[1].id))[0])
        check("unbind returns True", await repo.unbind_key(keys[0].id))
        check("unbind again returns False", not await repo.unbind_key(keys[0].id))
    async with session_scope() as session:
        removed = await ProxyRepository(session).clear_available()
        check("clear_available removed the free proxies", removed >= 1, str(removed))
        counts = await ProxyRepository(session).counts()
        check("nothing assigned remains", counts["assigned"] == 0, str(counts))

    print("\n=== 22. Admin whitelist management ===")
    async with session_scope() as session:
        repo = AdminRepository(session)
        await repo.add(123456789)
        check("admin added", await repo.is_allowed(123456789))
    async with session_scope() as session:
        repo = AdminRepository(session)
        removed = await repo.remove(123456789)
        check("admin removed", removed and not await repo.is_allowed(123456789))
    async with session_scope() as session:
        from app.database.repository import RepositoryError

        try:
            await AdminRepository(session).remove(6508129575)
            check("super-admin protected", False)
        except RepositoryError:
            check("super-admin protected", True)

    print("\n=== 23. WAL-safe database backup ===")
    from app.core import backup as backup_service

    snapshot = await backup_service.create_snapshot()
    check("snapshot file created", snapshot.path.exists(), str(snapshot.path))
    check(
        "snapshot named gateway_backup_*.db",
        snapshot.filename.startswith("gateway_backup_") and snapshot.filename.endswith(".db"),
        snapshot.filename,
    )
    check("snapshot is not empty", snapshot.size_bytes > 0, str(snapshot.size_bytes))

    ok, detail = backup_service.verify_snapshot(snapshot.path)
    check("snapshot passes PRAGMA integrity_check", ok, detail)

    import sqlite3 as _sqlite3

    conn = _sqlite3.connect(str(snapshot.path))
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        provider_rows = conn.execute("SELECT count(*) FROM providers").fetchone()[0]
        model_rows = conn.execute("SELECT count(*) FROM models").fetchone()[0]
        key_rows = conn.execute("SELECT count(*) FROM api_keys").fetchone()[0]
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()

    check(
        "snapshot has all 7 tables",
        {"providers", "api_keys", "models", "proxies", "gateway_keys", "admin_users", "request_logs"}
        <= tables,
        str(sorted(tables)),
    )
    check("snapshot contains the provider rows", provider_rows >= 1, str(provider_rows))
    check("snapshot contains the model rows", model_rows >= 1, str(model_rows))
    check("snapshot contains the api key rows", key_rows >= 1, str(key_rows))
    check("snapshot is a standalone file (rollback journal)", journal == "delete", journal)
    check(
        "no WAL sidecar next to the snapshot",
        not Path(f"{snapshot.path}-wal").exists(),
        str(snapshot.path),
    )

    check(
        "stats match the live database",
        snapshot.stats.providers >= 1
        and snapshot.stats.models >= 1
        and snapshot.stats.active_keys >= 1
        and snapshot.stats.admins >= 1,
        str(snapshot.stats.as_dict()),
    )
    check(
        "size is rendered as KB/MB",
        snapshot.size_text.endswith(("KB", "MB")),
        snapshot.size_text,
    )

    removed = backup_service.cleanup_snapshot(snapshot.path)
    check("temporary snapshot deleted after delivery", removed and not snapshot.path.exists())
    check(
        "cleanup is idempotent",
        backup_service.cleanup_snapshot(snapshot.path) is True,
    )

    # The live database must still be usable after a snapshot.
    async with session_scope() as session:
        providers_after = await ProviderRepository(session).list_all()
    check("live database still readable after backup", len(providers_after) >= 1)

    # ── teardown ──────────────────────────────────────────────
    upstream_server.should_exit = True
    await upstream_task

    print("\n" + "=" * 60)
    print(f"PASSED: {len(PASS)}   FAILED: {len(FAIL)}")
    if FAIL:
        print("Failures:")
        for f in FAIL:
            print("  -", f)
    print("=" * 60)
    return 1 if FAIL else 0


async def _key_success(provider_id: int, key_value: str) -> int:
    async with session_scope() as session:
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        for key in keys:
            if key.key_value == key_value:
                return key.success_count
    return -1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
