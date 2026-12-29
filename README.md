# 🤖 AI Gateway & Provider Management System

A production-grade, **single-process** AI gateway: a unified OpenAI-compatible
proxy API plus a Telegram control panel for managing providers, API keys,
models and routing — all in one Python process, backed by SQLite.

- **One process.** FastAPI (`uvicorn`) and the Telegram bot (aiogram) share one
  asyncio event loop, started by FastAPI's lifespan events.
- **No infrastructure.** No Docker, no Redis, no Postgres. Just `gateway.db`.
- **Unified API.** Clients point at `http://host:8080/v1` with a gateway key.
- **Automatic failover.** A failing key is marked unhealthy and the request is
  transparently retried on the next healthy key — including mid-stream retries
  before the first byte is sent.

---

## 1. Architecture Overview

```
                        ┌─────────────────────────────────────────┐
   Telegram user ──────▶│  aiogram bot (long polling)             │
                        │  handlers · keyboards · FSM · middleware│
                        └───────────────┬─────────────────────────┘
                                        │ reads/writes
   OpenAI client ──────▶┌───────────────▼─────────────────────────┐
   POST /v1/chat/...    │  FastAPI gateway                        │
   GET  /v1/models      │  auth → schemas → routes → SSE streamer │
                        └───────────────┬─────────────────────────┘
                                        │ routing engine
                        ┌───────────────▼─────────────────────────┐
                        │  core/                                  │
                        │   RoutingEngine  (resolve → select →    │
                        │                   proxy → call → retry) │
                        │   KeySelectionStrategy (Sequential /    │
                        │                         Round-Robin)    │
                        │   ProviderAdapter (OpenAI-compatible)   │
                        │   ModelTester                           │
                        └───────────────┬─────────────────────────┘
                                        │ async SQLAlchemy
                        ┌───────────────▼─────────────────────────┐
                        │  database/  SQLite (WAL) · repositories │
                        │   providers · api_keys · models         │
                        │   proxies (global pool) · gateway_keys  │
                        └─────────────────────────────────────────┘
```

### Global proxy pool & sticky 1:1 binding

Proxies live in one shared pool, independent of providers. Each proxy is bound
**permanently 1:1** to a single API key:

```
   proxies (global pool)              api_keys
   ┌──────────────────────┐          ┌──────────────────────┐
   │ id                   │◀─────────│ proxy_id  (UNIQUE)   │
   │ url / host / port    │          │ key_value            │
   │ username / password  │─────────▶│ provider_id          │
   │ status  available|   │  mirror  │ status (health)      │
   │         assigned     │          └──────────────────────┘
   │ assigned_key_id      │  UNIQUE
   └──────────────────────┘
```

* **One key → one proxy, one proxy → one key.** Enforced by `UNIQUE` on both
  `api_keys.proxy_id` and `proxies.assigned_key_id`.
* **Sticky.** A binding never rotates between requests — every request from a
  key goes through the same proxy until the user unbinds it.
* **Never overwritten.** `⚡ Auto-Assign Proxies` only pairs keys that have no
  proxy with proxies that are free; existing bindings are left untouched.
* **Lifecycle cleanup.** Deleting a key, deleting a provider, or clearing a
  provider's proxies returns them to the pool as `available` for reuse.

Proxy resolution order for one request (`RoutingEngine._resolve_proxy`):

1. the sticky global-pool proxy bound to the key (`api_keys.proxy_id`),
2. a per-key inline override (`api_keys.proxy_url`),
3. the provider-level proxy (`providers.proxy_url`),
4. direct connection.

### Request lifecycle

1. **Auth** — the gateway key is validated against `gateway_keys`.
2. **Resolve** — the requested `model` is matched to an active model row; its
   provider must be active.
3. **Select** — the provider's strategy picks the first candidate key
   (Sequential: lowest-failure primary; Round-Robin: cursor rotation).
4. **Call** — the adapter builds the upstream request (`base_url` + `api_path`
   + `/chat/completions`), optionally through a per-key or per-provider proxy.
5. **Failover** — on 401/403/408/429/5xx, timeout or connection error the key is
   marked `failed` / `rate_limited` with a cooldown, and the next healthy key is
   tried (up to `MAX_RETRY_ATTEMPTS`).
6. **Respond** — JSON, or an SSE stream that is only opened once a key has
   successfully accepted the request.

### Directory tree

```
.
├── main.py                     # single-process entry point (gateway + bot)
├── requirements.txt
├── .env.example
├── README.md
├── scripts/                    # verification harnesses (not needed at runtime)
│   ├── smoke_test.py           # 68 checks: utils, DB, routing, HTTP, SSE
│   ├── bot_test.py             # 35 checks: handler + FSM flows
│   └── concurrency_test.py     # 12 checks: 60 parallel requests under WAL
└── app/
    ├── __init__.py
    ├── config.py               # pydantic-settings, .env driven
    ├── core/                   # ── business logic, no HTTP/Telegram awareness
    │   ├── adapters/
    │   │   ├── base.py         # ProviderAdapter ABC + UpstreamError
    │   │   ├── openai_compat.py# default OpenAI wire format
    │   │   └── registry.py     # adapter lookup / registration
    │   ├── strategies.py       # Sequential + Round-Robin key selection
    │   ├── routing.py          # RoutingEngine: resolve, proxy, failover, streaming
    │   ├── tester.py           # live "🧪 Test Model" implementation
    │   └── utils.py            # masking, URL/proxy parsing, badges
    ├── database/               # ── persistence
    │   ├── models.py           # SQLAlchemy ORM models (incl. Proxy)
    │   ├── session.py          # async engine, WAL, write lock, auto-migration
    │   └── repository.py       # CRUD repositories (incl. ProxyRepository)
    ├── gateway/                # ── OpenAI-compatible HTTP surface
    │   ├── app.py              # FastAPI factory, error handlers, CORS
    │   ├── auth.py             # gateway key dependency
    │   ├── errors.py           # OpenAI-shaped error envelopes
    │   ├── routes.py           # /v1/chat/completions, /v1/models, /health
    │   └── schemas.py          # request/response models
    └── bot/                    # ── Telegram surface
        ├── bootstrap.py        # Bot + Dispatcher construction, polling loop
        ├── middlewares.py      # whitelist access control + lang injection
        ├── states.py           # FSM state groups
        ├── callbacks.py        # typed callback-data factories
        ├── keyboards.py        # every inline keyboard (bilingual, RTL-aware)
        ├── texts.py            # every rendered message (bilingual)
        ├── i18n/               # ── localization layer
        │   ├── en.py           # English catalog
        │   ├── ar.py           # Arabic catalog (RTL copy)
        │   ├── translator.py   # t(key, lang, **kwargs) + fallback
        │   └── bidi.py         # LTR isolate helpers for mixed-direction text
        └── handlers/
            ├── navigation.py   # menu, language switcher, dashboard, /commands
            ├── providers.py    # add / edit / toggle / delete / strategy
            ├── keys.py         # bulk add, inspect, delete, reset health
            ├── models.py       # add, toggle, delete, 🧪 live test
            ├── proxies.py      # 🌐 global proxy pool (bulk import, inventory)
            ├── provider_proxies.py # ⚡ auto-assign, 🔓 unbind, per-key bind
            ├── gateway_keys.py # generate / regenerate / disable
            └── admins.py       # whitelist management
```

### Bilingual UI (English / Arabic)

Every screen, button, FSM prompt, validation error and callback toast is
localized. Business logic (`core/`, `gateway/`, `database/`) never imports the
i18n layer — translation is a pure presentation concern.

```
admin_users.language ──▶ WhitelistMiddleware ──▶ data["lang"] ──▶ handler
                                                                    │
                                              t("key", lang, **kw) ─┴─▶ rendered text
                                              keyboards.*(lang)   ───▶ localized buttons
```

* **Per-user preference** — `admin_users.language` (`'en'` | `'ar'`, default
  `'en'`). The middleware reads it on every update and injects `data["lang"]`,
  so handlers never touch the database for language.
* **Switcher** — `🌐 Language / اللغة` on the main menu, or the `/lang`
  command. Tapping a language writes SQLite and re-renders the menu instantly
  with a confirmation alert.
* **Fallback** — a key missing from `ar.py` falls back to English, then to the
  key name itself, so a typo is visible instead of blank.
* **Parity** — `en.py` and `ar.py` are asserted to have identical key sets by
  the test suite.

#### Arabic RTL rules enforced in `ar.py`

1. **Line-start anchoring** — every line begins with an Arabic word, or an
   emoji immediately followed by one, so Telegram sets the paragraph direction
   to RTL.
2. **LTR isolation** — every dynamic Latin value (URL, masked key,
   `IP:PORT`, model ID, `120 ms`, code block) is wrapped in
   `\u2066 … \u2069` (Left-to-Right Isolate) by `app/bot/i18n/bidi.py`, so
   colons, slashes and parentheses never reorder inside Arabic text.
3. **RTL-friendly keyboards** — two-column rows put the primary/confirm action
   first, so it renders on the right for Arabic readers and on the left for
   English ones.

`scripts/rtl_audit.py` renders all 38 Arabic screens and fails the build if any
line violates either rule.

### Extending it later

| Need | Where to plug in |
| --- | --- |
| New wire format (Anthropic, Gemini) | subclass `ProviderAdapter`, call `register_adapter()` |
| New routing algorithm (weighted, least-latency) | subclass `KeySelectionStrategy`, call `register_strategy()` |
| Per-key / per-provider proxy | already stored: `api_keys.proxy_url`, `providers.proxy_url` |
| Global proxy pool | `proxies` table + `ProxyRepository` (sticky 1:1 to `api_keys.proxy_id`) |
| New UI language | add `app/bot/i18n/<code>.py` + register it in `translator.py` |
| Response caching | wrap `RoutingEngine.route_chat_completion` |
| Rate-limit cooldowns | `KeyStatus.RATE_LIMITED` + `cooldown_until`, swept every 15 s |

---

## 2. Database Schema (`gateway.db`, SQLite + WAL)

### `providers`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER PK | autoincrement |
| `name` | VARCHAR(120) | **unique** |
| `base_url` | VARCHAR(512) | normalized, no trailing slash |
| `is_active` | BOOLEAN | inactive providers are skipped |
| `strategy` | VARCHAR(32) | `sequential` \| `round_robin` |
| `rr_cursor` | INTEGER | round-robin rotation cursor |
| `proxy_url` | VARCHAR(512) NULL | optional provider-level proxy |
| `api_path` | VARCHAR(64) | default `/v1` |
| `created_at` / `updated_at` | DATETIME | UTC |

### `api_keys`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER PK | autoincrement |
| `provider_id` | FK → `providers.id` | `ON DELETE CASCADE` |
| `key_value` | TEXT | raw key (masked in the UI) |
| `label` | VARCHAR(120) NULL | optional note |
| `status` | VARCHAR(32) | `active` \| `rate_limited` \| `failed` |
| `cooldown_until` | DATETIME NULL | key ineligible until this time |
| `last_error` / `last_error_code` | TEXT / INTEGER NULL | last failure detail |
| `last_used_at` | DATETIME NULL | |
| `success_count` / `error_count` | INTEGER | usage counters |
| `consecutive_failures` | INTEGER | drives sequential ordering |
| `proxy_url` | VARCHAR(512) NULL | per-key proxy override |
| `proxy_id` | FK → `proxies.id` NULL | **sticky 1:1 binding**, `UNIQUE`, `ON DELETE SET NULL` |
| `created_at` / `updated_at` | DATETIME | |

Constraints: `UNIQUE(provider_id, key_value)`, `UNIQUE(proxy_id)`, index on `(provider_id, status)`.

### `proxies` (global pool)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER PK | autoincrement |
| `url` | VARCHAR(512) | **unique**, normalized (`http://user:pass@host:port`) |
| `protocol` | VARCHAR(16) | `http` \| `https` \| `socks5` \| `socks5h` \| `socks4` |
| `host` / `port` | VARCHAR(255) / INTEGER | endpoint, shown in the UI |
| `username` / `password` | VARCHAR(255) NULL | proxy auth credentials |
| `status` | VARCHAR(32) | `available` \| `assigned` |
| `assigned_key_id` | INTEGER NULL | **unique** — the key this proxy serves |
| `assigned_at` | DATETIME NULL | when the binding was made |
| `success_count` / `error_count` | INTEGER | usage counters |
| `last_error` | TEXT NULL | last proxy failure detail |
| `last_used_at` / `last_checked_at` | DATETIME NULL | |
| `last_check_ok` | BOOLEAN NULL | result of the last 🔌 Test Proxy |
| `created_at` / `updated_at` | DATETIME | |

Constraints: `UNIQUE(url)`, `UNIQUE(assigned_key_id)`, index on `status`.

### `models`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER PK | autoincrement |
| `provider_id` | FK → `providers.id` | `ON DELETE CASCADE` |
| `model_id` | VARCHAR(200) | the ID clients request |
| `is_active` | BOOLEAN | disabled models are hidden |
| `upstream_model_id` | VARCHAR(200) NULL | optional upstream remap |
| `request_count` / `error_count` | INTEGER | usage counters |
| `last_tested_at` | DATETIME NULL | |
| `last_test_ok` | BOOLEAN NULL | |
| `last_test_latency_ms` | INTEGER NULL | |
| `created_at` / `updated_at` | DATETIME | |

Constraints: `UNIQUE(provider_id, model_id)`, index on `model_id`.

### `gateway_keys`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER PK | autoincrement |
| `key_value` | VARCHAR(128) | **unique**, `sk-gw-…` |
| `label` | VARCHAR(120) NULL | |
| `is_active` | BOOLEAN | disabled keys get HTTP 403 |
| `request_count` / `error_count` | INTEGER | usage counters |
| `last_used_at` | DATETIME NULL | |
| `created_at` / `updated_at` | DATETIME | |

### `admin_users`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER PK | autoincrement |
| `telegram_id` | BIGINT | **unique** whitelist entry |
| `is_super` | BOOLEAN | bootstrap admin, cannot be removed |
| `note` | VARCHAR(120) NULL | |
| `language` | VARCHAR(8) | `'en'` \| `'ar'`, default `'en'` — per-user UI language |
| `created_at` | DATETIME | |

### `request_logs`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER PK | autoincrement |
| `gateway_key_id` | FK → `gateway_keys.id` | `ON DELETE SET NULL` |
| `provider_id` | FK → `providers.id` | `ON DELETE SET NULL` |
| `model_id` | VARCHAR(200) NULL | |
| `status_code` | INTEGER NULL | |
| `latency_ms` | INTEGER NULL | |
| `stream` | BOOLEAN | |
| `attempts` | INTEGER | keys tried |
| `error` | TEXT NULL | |
| `created_at` | DATETIME | indexed |

---

## 3. Quick Start — 3 commands

```bash
# 1. Install dependencies
python -m pip install -r requirements.txt

# 2. Configure (set TELEGRAM_BOT_TOKEN; INITIAL_ADMIN_ID defaults to 6508129575)
cp .env.example .env && nano .env

# 3. Run everything — gateway + bot in one process
python main.py
```

That's it. The gateway listens on `GATEWAY_HOST:GATEWAY_PORT` (default
`0.0.0.0:8080`) and the bot starts long-polling in the same process.

> On a VPS, run it under `systemd`, `tmux`, or `nohup python main.py &`.
> Only port `GATEWAY_PORT` needs to be reachable from your clients.

### First-run walkthrough in Telegram

1. Send `/start` to your bot (only whitelisted IDs get a reply).
2. **🔌 Providers → ➕ Add Provider** — name + base URL, e.g. `https://api.openai.com`.
3. **🔑 API Keys → ➕ Add Keys** — paste one key per line (bulk supported).
4. **🔀 Routing Mode** — Sequential (failover) or Round-Robin (load balance).
5. **🧠 Models → ➕ Add Models** — e.g. `gpt-4o`, `deepseek-chat`.
6. Tap a model → **🧪 Test Model** — sends `Reply with only the word: OK`
   through the routing engine and shows the response, HTTP status, masked key
   and latency in ms.
7. **🔑 Gateway Keys → ➕ Generate New Key** — copy the `sk-gw-…` value.
8. **👮 Admins** — add or remove additional Telegram IDs.
9. **🌐 Language / اللغة** (or `/lang`) — switch your interface to Arabic or
   English; the choice is saved per Telegram account.

### Using the global proxy pool

1. **🌐 Proxies → ➕ Add Proxies (Bulk)** — paste one proxy per line:
   ```
   45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9
   http://user:pass@1.2.3.4:8080
   socks5://user:pass@5.6.7.8:1080
   ```
   Bare lines default to `http`; pick `socks5` from the protocol buttons first
   if you want a different default. The reply reports
   `Added: X | Duplicates skipped: Y | Invalid: Z`.
2. Open a provider → **🌐 Proxies → ⚡ Auto-Assign Proxies**. Unassigned keys are
   paired 1:1 with available proxies; the reply says how many were bound and
   how many keys still need one.
3. The provider card shows coverage: `🌐 Proxies: 8/10 keys assigned`.
4. Inspect any key to see its bound proxy (`IP:PORT`, marked `sticky 1:1`), with
   **🔓 Unbind Proxy** / **🔄 Assign Available Proxy** buttons.
5. **📋 View Proxies** — paginated inventory with 🟢 Available / 🔗 Bound to key
   `sk-****1234` (Provider), plus 🔌 Test Proxy, unbind and delete per proxy.
6. **🔓 Unbind All Provider Proxies** releases a provider's whole set back to
   the pool (with confirmation). **🗑️ Clear Unassigned** deletes free proxies.

Proxy credentials are never shown in the Telegram UI — only `host:port`.

---

## 4. Using the Gateway

### List models

```bash
curl http://localhost:8080/v1/models \
  -H "Authorization: Bearer sk-gw-..."
```

```json
{
  "object": "list",
  "data": [
    { "id": "gpt-4o", "object": "model", "created": 1710000000, "owned_by": "OpenAI" }
  ]
}
```

### Chat completion (JSON)

```bash
curl http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer sk-gw-..." \
  -H "Content-Type: application/json" \
  -d '{
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": "Hello!"}]
      }'
```

### Chat completion (SSE stream)

```bash
curl -N http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer sk-gw-..." \
  -H "Content-Type: application/json" \
  -d '{
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": "Hello!"}],
        "stream": true
      }'
```

### OpenAI SDK

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8080/v1", api_key="sk-gw-...")
reply = client.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": "Hello!"}],
)
print(reply.choices[0].message.content)
```

### Thinking / reasoning controls

Clients can disable thinking with any common dialect (`reasoning_effort: "none"`,
`reasoning: {"effort": "none"}`, `thinking: {"type": "disabled"}`,
`enable_thinking: false`, or `chat_template_kwargs.enable_thinking: false`).
If an upstream rejects the client's dialect with a parameter error, the gateway
transparently retries with a normalized `reasoning_effort: "none"` payload and
then with the thinking fields stripped, without marking the API key unhealthy.

Client-side 4xx errors (for example an invalid upstream model id) are returned
with the upstream message and never trigger key cooldowns.  Invalid-model
errors are retried automatically against the provider's model list, and model
ids carrying a client-side provider prefix (for example
`cm/deepseek-v4.1-flash:free`) resolve to the configured bare model row.

### Response headers

| Header | Meaning |
| --- | --- |
| `X-Gateway-Provider` | provider that served the request |
| `X-Gateway-Key-Used` | masked upstream key |
| `X-Gateway-Latency-Ms` | total gateway latency |
| `X-Gateway-Attempts` | number of keys tried |

### Error format

```json
{ "error": { "message": "…", "type": "api_error", "code": "routing_failed", "param": null } }
```

| Status | When |
| --- | --- |
| 401 | missing / invalid gateway key |
| 403 | gateway key disabled |
| 404 | unknown model |
| 422 | malformed request body |
| 502 | every upstream key failed |
| 503 | provider inactive / no healthy key |

---

## 5. Configuration reference (`.env`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | — | BotFather token; bot is skipped if unset |
| `INITIAL_ADMIN_ID` | `6508129575` | bootstrap super-admin Telegram ID |
| `GATEWAY_HOST` | `0.0.0.0` | bind address |
| `GATEWAY_PORT` | `8080` | bind port (falls back to Railway's `PORT`) |
| `GATEWAY_PUBLIC_URL` | derived | URL shown to clients in the bot (derived from `RAILWAY_PUBLIC_DOMAIN` on Railway) |
| `DATABASE_PATH` | `gateway.db` | SQLite file (parent directory created on demand) |
| `COOLDOWN_RATE_LIMIT_SECONDS` | `60` | cooldown after HTTP 429 |
| `COOLDOWN_SERVER_ERROR_SECONDS` | `30` | cooldown after 5xx / timeout |
| `COOLDOWN_AUTH_ERROR_SECONDS` | `600` | cooldown after 401/403 |
| `UPSTREAM_TIMEOUT_SECONDS` | `120` | per-request upstream timeout |
| `MAX_RETRY_ATTEMPTS` | `5` | key attempts per gateway request |
| `BACKUP_ENABLED` | `true` | run the 24-hour automatic database backup |
| `BACKUP_INTERVAL_HOURS` | `24` | hours between automatic backups |
| `BACKUP_DIR` | system temp | directory for the temporary snapshot |
| `LOG_LEVEL` | `INFO` | logging verbosity |

---

## 5.1 Deploying on Railway

The repository ships a zero-config Railway setup. `railway.toml` pins the
build (`RAILPACK`), the start command (`python main.py`), the health check
(`/health`, 120 s timeout) and an `ON_FAILURE` restart policy. Railpack reads
the Python version from `runtime.txt` (`python-3.12`) and installs
`requirements.txt` automatically.

1. Create a Railway service from the repo (Railway reads `railway.toml`).
2. In **Variables**, set `TELEGRAM_BOT_TOKEN` (required for the bot). Optionally
   set `INITIAL_ADMIN_ID`.
3. Attach a **Volume** mounted at `/data` and set `DATABASE_PATH=/data/gateway.db`
   so the SQLite file survives redeploys. The parent directory is created on
   first boot, so no manual `mkdir` is needed.
4. Deploy. Railway injects `PORT` and `RAILWAY_PUBLIC_DOMAIN`; the app picks
   both up automatically:

   - `GATEWAY_PORT` (if set) beats `PORT`, which beats the `8080` default.
   - `GATEWAY_PUBLIC_URL` (if set) beats `https://$RAILWAY_PUBLIC_DOMAIN`,
     which beats the local `http://0.0.0.0:<port>` fallback.

   Do **not** copy `GATEWAY_PORT` / `GATEWAY_PUBLIC_URL` from a local `.env`
   into Railway — they would override the injected values.

On redeploy Railway sends `SIGTERM`. The lifespan shutdown stops the bot's
long-poll (releasing the update lock so the replacement container does not hit
`TelegramConflictError`), checkpoints the SQLite WAL and exits 0.

Verify the whole deployment contract locally with:

```bash
python scripts/deploy_test.py       # 49 checks — PORT/URL/DB-dir/config files + real SIGTERM boot
```

---

## 5.2 Automatic database backups

Because the database runs in SQLite WAL mode under live traffic, the raw
`gateway.db` is never copied: `app/core/backup.py` takes the snapshot with
SQLite's native **Online Backup API** (`sqlite3.Connection.backup`) inside
`asyncio.to_thread()`, while holding the same in-process write lock the
gateway writers use. The result is a standalone `.db` file (rollback journal,
no `-wal`/`-shm` sidecars) written to `BACKUP_DIR` (default: the system temp
directory).

- **Scheduler.** A lightweight `asyncio` task in FastAPI's lifespan sends a
  snapshot to every `is_super=True` admin every `BACKUP_INTERVAL_HOURS`
  (default 24 h). Exceptions are logged and never propagate; the task stops
  cleanly on `SIGTERM`/`SIGINT`. Disable it with `BACKUP_ENABLED=false`.
- **Manual backup.** The 📦 Backup button on the main menu (and the `/backup`
  command) takes a fresh snapshot and uploads it to the requesting admin in
  private chat. Both are restricted to whitelisted admins by the middleware.
- **Caption.** Bilingual (EN/AR) with the UTC timestamp, the file size
  (KB/MB) and the row counts: providers, active keys, models, proxies and
  gateway keys.
- **Cleanup.** The temporary snapshot is deleted right after the upload —
  including when the upload fails — so no disk space is wasted.

---

## 6. Verification

Five self-contained harnesses exercise the real code paths (fake upstream,
real gateway, real dispatcher — no network or Telegram token needed):

```bash
python scripts/smoke_test.py        # 126 checks — utils, DB, routing, HTTP, SSE, proxy pool, backup
python scripts/bot_test.py          # 167 checks — handler + FSM flows, proxy UI, i18n, backup UI
python scripts/concurrency_test.py  #  12 checks — 60 parallel requests under WAL
python scripts/proxy_e2e_test.py    #  35 checks — real authenticated HTTP proxy, sticky routing
python scripts/rtl_audit.py         #  42 Arabic screens — RTL/BiDi formatting audit
python scripts/deploy_test.py       #  47 checks — Railway PORT/URL/volume + real SIGTERM shutdown
```

Latest run: **126/126**, **167/167**, **12/12**, **35/35**, **42/42**, **47/47**
passing.

The proxy suite starts a real forwarding proxy that requires Basic auth and
asserts that gateway traffic actually traverses it, that the same proxy is
reused on every request (sticky), that a dead proxy fails over with a clear
error, and that unbinding restores direct routing.

The i18n coverage in `bot_test.py` asserts catalog parity between `en.py` and
`ar.py`, translator fallback, BiDi isolation, per-user language persistence,
language switching through the UI, and that every screen renders in both
languages. `rtl_audit.py` enforces the two Arabic formatting rules line by
line.

---

## 7. Notes on reliability

- **SQLite concurrency.** WAL mode plus `busy_timeout=10000` and an in-process
  write lock with retry-on-lock in `session_scope()` — 60 parallel gateway
  requests complete with zero lock errors and perfectly even round-robin
  distribution.
- **Health model.** `active` keys are usable; `rate_limited` keys become usable
  again when `cooldown_until` passes (swept every 15 s); `failed` keys (401/403)
  stay out of rotation until reset from the bot.
- **Failover boundary.** Retries happen *before* the first streamed byte, so a
  client never sees a half-broken stream from a failed key.
- **Key hygiene.** Raw keys live only in SQLite; every Telegram screen shows
  `sk-****1234`. The full gateway key is displayed exactly once at creation.
  Proxy credentials are likewise never rendered — only `host:port`.
- **Schema migration.** `init_database()` runs `create_all` and then applies
  additive `ALTER TABLE` migrations for columns introduced later
  (`api_keys.proxy_id`, `proxies.assigned_key_id`) plus their unique indexes,
  so an existing `gateway.db` upgrades in place without data loss.
