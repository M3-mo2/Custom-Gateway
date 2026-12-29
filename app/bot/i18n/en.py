"""English (en) localization catalog.

Every user-visible string in the bot lives here. Keys are dotted namespaces:

* ``common.*``   — shared words (cancel, back, yes/no, not found…)
* ``menu.*``     — main menu buttons and the welcome screen
* ``btn.*``      — inline keyboard button labels
* ``title.*``    — screen headers
* ``field.*``    — field labels used inside detail cards
* ``prompt.*``   — FSM step prompts
* ``alert.*``    — callback toasts / short confirmations
* ``text.*``     — longer prose blocks

Placeholders use ``{name}`` and are substituted by :func:`app.bot.i18n.t`.
"""

from __future__ import annotations

EN: dict[str, str] = {
    # ── common ────────────────────────────────────────────────
    "common.cancel": "❌ Cancel",
    "common.back": "⬅️ Back",
    "common.yes": "Yes",
    "common.no": "No",
    "common.none": "—",
    "common.direct": "— direct —",
    "common.not_found": "Not found.",
    "common.not_found_key": "Key not found.",
    "common.not_found_provider": "Provider not found.",
    "common.not_found_model": "Model not found.",
    "common.not_found_proxy": "Proxy not found.",
    "common.deleted": "Deleted",
    "common.removed": "Removed",
    "common.already_gone": "⚠️ Already gone.",
    "common.cancelled": "❌ <b>Cancelled.</b> Nothing was changed.",
    "common.provider_gone": "❌ Provider no longer exists.",
    "common.unknown_error": "unknown error",
    "common.separator": "━━━━━━━━━━━━━━━━━━━━",

    # ── statuses ──────────────────────────────────────────────
    "status.active": "🟢 Active",
    "status.inactive": "🔴 Inactive",
    "status.disabled": "🔴 Disabled",
    "status.rate_limited": "🟡 Rate-Limited",
    "status.failed": "🔴 Failed",
    "status.available": "🟢 Available",
    "status.assigned": "🔗 Assigned",
    "status.enabled": "🟢 Enabled",

    # ── strategies ────────────────────────────────────────────
    "strategy.sequential": "Sequential (Failover)",
    "strategy.round_robin": "Round-Robin (Load Balance)",
    "strategy.sequential.btn": "1️⃣ Sequential (Failover)",
    "strategy.round_robin.btn": "2️⃣ Round-Robin (Load Balance)",

    # ── menu ──────────────────────────────────────────────────
    "menu.providers": "🔌 Providers",
    "menu.gateway_keys": "🔑 Gateway Keys",
    "menu.proxies": "🌐 Proxies",
    "menu.dashboard": "📊 Dashboard",
    "menu.admins": "👮 Admins",
    "menu.gateway_info": "🌐 Gateway Info",
    "menu.backup": "📦 Backup",
    "menu.language": "🌐 Language / اللغة",
    "menu.welcome_title": "🤖 <b>AI Gateway Control Panel</b>",
    "menu.welcome_body": (
        "Manage providers, API keys, models and gateway access — all from here."
    ),
    "menu.gateway_url": "🌐 Gateway URL: {url}",
    "menu.your_id": "👤 Your ID: {id}",
    "menu.pick_option": "Pick an option below to get started.",
    "menu.language_title": "🌐 <b>Language / اللغة</b>",
    "menu.language_body": "Choose the interface language for your account.",
    "menu.language_current": "Current language: <b>{lang}</b>",
    "menu.lang_en": "🇬🇧 English",
    "menu.lang_ar": "🇸🇦 العربية",
    "menu.lang_switched_en": "✅ Language switched to English",
    "menu.lang_switched_ar": "✅ Language switched to Arabic",

    # ── help ──────────────────────────────────────────────────
    "help.title": "📖 <b>How this bot works</b>",
    "help.step1": "<b>1. Add a provider</b> — name + base URL (e.g. {example}).",
    "help.step2": "<b>2. Add API keys</b> — one per line, bulk paste supported.",
    "help.step3": (
        "<b>3. Pick a routing mode</b> — Sequential (failover) or "
        "Round-Robin (load balance)."
    ),
    "help.step4": "<b>4. Add models</b> — e.g. {m1}, {m2}.",
    "help.step5": (
        "<b>5. Test a model</b> — the 🧪 button sends a real request and "
        "shows latency."
    ),
    "help.step6": (
        "<b>6. Generate a gateway key</b> — clients use it as {auth}."
    ),
    "help.client_example": "<b>Client example</b>",
    "help.fallback": (
        "🤔 I don't understand that message.\n"
        "Use the menu below, or /help for guidance."
    ),

    # ── buttons: providers ────────────────────────────────────
    "btn.add_provider": "➕ Add Provider",
    "btn.api_keys": "🔑 API Keys",
    "btn.models": "🧠 Models",
    "btn.routing_mode": "🔀 Routing Mode",
    "btn.deactivate": "⏸ Deactivate",
    "btn.activate": "▶️ Activate",
    "btn.proxies": "🌐 Proxies",
    "btn.edit_base_url": "✏️ Edit Base URL",
    "btn.proxy": "🌐 Proxy",
    "btn.delete_provider": "🗑 Delete Provider",
    "btn.delete_yes": "🗑 Yes, delete",
    "btn.provider_activated": "Provider activated ✅",
    "btn.provider_deactivated": "Provider deactivated ⏸",
    "btn.provider_deleted": "🗑 Provider deleted.",
    "btn.provider_already_gone": "⚠️ Provider was already gone.",
    "btn.base_url_updated": "✅ <b>Base URL updated.</b>",
    "btn.proxy_updated": "✅ <b>Proxy updated.</b>",
    "btn.routing_updated": "✅ <b>Routing mode updated.</b>",
    "btn.mode_set": "Mode: {mode}",

    # ── buttons: keys ─────────────────────────────────────────
    "btn.add_keys": "➕ Add Keys",
    "btn.reset_failed": "♻️ Reset Failed Statuses",
    "btn.reset_status": "♻️ Reset Status",
    "btn.delete_key": "🗑 Delete Key",
    "btn.unbind_proxy": "🔓 Unbind Proxy",
    "btn.assign_proxy": "🔄 Assign Available Proxy",
    "btn.key_deleted": "Key deleted",
    "btn.key_reset": "Key reset",
    "btn.keys_reset": "{count} key(s) reset",

    # ── buttons: models ───────────────────────────────────────
    "btn.add_models": "➕ Add Models",
    "btn.test_model": "🧪 Test Model",
    "btn.test_again": "🧪 Test Again",
    "btn.choose_another_proxy": "🔄 Choose Another Proxy",
    "btn.model_disable": "⏸ Disable",
    "btn.model_enable": "▶️ Enable",
    "btn.delete": "🗑 Delete",
    "btn.model_enabled": "Model enabled ✅",
    "btn.model_disabled": "Model disabled ⏸",
    "btn.model_deleted": "Model deleted",

    # ── buttons: gateway keys ─────────────────────────────────
    "btn.generate_key": "➕ Generate New Key",
    "btn.regenerate": "🔄 Regenerate",
    "btn.gateway_key_generated": "Gateway key generated ✅",
    "btn.gateway_key_regenerated": "Key regenerated 🔄",
    "btn.enabled": "Enabled ✅",
    "btn.disabled": "Disabled ⏸",
    "btn.gateway_key_deleted": "🗑 Gateway key deleted.",
    "btn.gateway_key_already_gone": "⚠️ Key was already gone.",

    # ── buttons: admins ───────────────────────────────────────
    "btn.add_admin": "➕ Add Admin ID",
    "btn.remove": "🗑 Remove",
    "btn.refresh": "🔄 Refresh",
    "btn.refreshed": "Refreshed",

    # ── buttons: proxies ──────────────────────────────────────
    "btn.add_proxies": "➕ Add Proxies (Bulk)",
    "btn.view_proxies": "📋 View Proxies",
    "btn.clear_unassigned": "🗑️ Clear Unassigned",
    "btn.yes_clear": "🗑️ Yes, clear unassigned",
    "btn.test_proxy": "🔌 Test Proxy",
    "btn.unbind_from_key": "🔓 Unbind from Key",
    "btn.delete_proxy": "🗑️ Delete Proxy",
    "btn.proto_http": "🌐 http (default)",
    "btn.proto_socks5": "🧦 socks5",
    "btn.auto_assign": "⚡ Auto-Assign Proxies",
    "btn.unbind_all_provider": "🔓 Unbind All Provider Proxies",
    "btn.yes_unbind_all": "🔓 Yes, unbind all",
    "btn.prev": "◀️ Prev",
    "btn.next": "Next ▶️",

    # ── titles ────────────────────────────────────────────────
    "title.providers": "🔌 <b>Providers</b>",
    "title.providers_empty": (
        "🔌 <b>Providers</b>\n{sep}\n"
        "No providers configured yet.\n\n"
        "Tap <b>➕ Add Provider</b> to connect your first upstream API."
    ),
    "title.providers_hint": "Tap a provider to manage it.",
    "title.provider_created": "✅ <b>Provider created</b>",
    "title.provider_created_next": "Next: add API keys and models.",
    "title.keys": "🔑 <b>API Keys — {provider}</b>",
    "title.keys_empty": (
        "🔑 <b>API Keys — {provider}</b>\n{sep}\n"
        "No keys yet. Tap <b>➕ Add Keys</b> and paste one key per line."
    ),
    "title.keys_hint": "Tap a key to inspect or delete it.",
    "title.keys_processed": "✅ <b>Keys processed</b>",
    "title.key_detail": "🔑 <b>Key {key}</b>",
    "title.models": "🧠 <b>Models — {provider}</b>",
    "title.models_empty": (
        "🧠 <b>Models — {provider}</b>\n{sep}\n"
        "No models yet. Tap <b>➕ Add Models</b> and paste one model ID per line."
    ),
    "title.models_hint": "Tap a model to test or manage it.",
    "title.models_processed": "✅ <b>Models processed</b>",
    "title.test_ok": "🧪 <b>Model Test — Success</b>",
    "title.test_failed": "🧪 <b>Model Test — Failed</b>",
    "title.gateway_keys": "🔑 <b>Unified Gateway Keys</b>",
    "title.gateway_keys_empty": (
        "🔑 <b>Unified Gateway Keys</b>\n{sep}\n"
        "No gateway keys yet.\n\n"
        "Tap <b>➕ Generate New Key</b> to create one for your clients."
    ),
    "title.gateway_keys_hint": "Tap a key to view, regenerate or delete it.",
    "title.gateway_key_detail": "🔑 <b>Gateway Key #{id}</b>",
    "title.gateway_key_created": "✅ <b>Gateway key generated</b>",
    "title.gateway_key_copy_now": (
        "⚠️ <b>Copy it now</b> — this is the only screen showing the full key."
    ),
    "title.admins": "👮 <b>Admin Whitelist</b>",
    "title.admins_hint": "Only these Telegram IDs can operate this bot.",
    "title.dashboard": "📊 <b>Dashboard</b>",
    "title.dashboard_recent": "<b>Recent requests</b>",
    "title.gateway_info": "🌐 <b>Gateway Info</b>",
    "title.proxies_menu": "🌐 <b>Global Proxy Pool</b>",
    "title.proxies_list": "📋 <b>Proxy Inventory</b>",
    "title.proxies_list_empty": (
        "📋 <b>Proxy Inventory</b>\n{sep}\n"
        "No proxies in the pool yet.\n\n"
        "Tap <b>➕ Add Proxies (Bulk)</b> and paste lines in {fmt} format."
    ),
    "title.proxies_list_hint": "Tap a proxy to test, unbind or delete it.",
    "title.proxy_detail": "🌐 <b>Proxy {endpoint}</b>",
    "title.proxy_add": "➕ <b>Add Proxies (Bulk)</b>",
    "title.proxy_import_done": "✅ <b>Proxy import complete</b>",
    "title.proxy_clear_confirm": "🗑️ <b>Clear unassigned proxies?</b>",
    "title.proxy_test_ok": "🔌 <b>Proxy Test — Reachable</b>",
    "title.proxy_test_failed": "🔌 <b>Proxy Test — Failed</b>",
    "title.provider_proxies": "🌐 <b>Proxies — {provider}</b>",
    "title.auto_assign_done": "⚡ <b>Auto-Assign complete</b>",
    "title.unbind_confirm": "🔓 <b>Unbind all provider proxies?</b>",
    "title.unbind_done": "🔓 <b>Proxies released</b>",
    "title.routing_mode": "🔀 <b>Routing Mode</b>",
    "title.edit_base_url": "✏️ <b>Edit Base URL</b>",
    "title.provider_proxy": "🌐 <b>Provider Proxy</b>",
    "title.add_provider_1": "➕ <b>Add Provider — Step 1/2</b>",
    "title.add_provider_2": "➕ <b>Add Provider — Step 2/2</b>",
    "title.add_keys": "🔑 <b>Add API Keys</b>",
    "title.add_models": "🧠 <b>Add Models</b>",
    "title.add_admin": "👮 <b>Add Admin</b>",
    "title.delete_provider_confirm": "🗑 <b>Delete provider?</b>",
    "title.backup": "📦 <b>Database Backup</b>",
    "title.backup_ready": "📦 <b>Database Backup</b> — {filename}",
    "title.backup_scheduled": "⏰ <b>Automatic Backup</b>",

    # ── field labels ──────────────────────────────────────────
    "field.status": "Status: {value}",
    "field.base_url": "Base URL: {value}",
    "field.api_path": "API path: {value}",
    "field.proxy": "Proxy: {value}",
    "field.routing": "Routing: {value}",
    "field.keys": "🔑 Keys: {total} total (🟢 {active} · 🟡 {limited} · 🔴 {failed})",
    "field.proxies_coverage": "🌐 Proxies: {bound}/{total} keys assigned",
    "field.models": "🧠 Models: {active}/{total} active",
    "field.created": "🕒 Created: {value}",
    "field.rr_cursor": "🔄 RR cursor: {value}",
    "field.backup_time": "🕒 Taken at: {value}",
    "field.backup_size": "📦 Size: {value}",
    "field.backup_stats": (
        "📊 Database: {providers} providers · {keys} active keys · "
        "{models} models · {proxies} proxies · {gateway_keys} gateway keys"
    ),
    "field.backup_interval": "⏰ Schedule: every {hours} h",
    "field.backup_status": "⚙️ Automatic backup: {value}",
    "field.backup_last": "🕒 Last backup: {value}",
    "field.name": "Name: {value}",
    "field.provider": "Provider: {value}",
    "field.label": "Label: {value}",
    "field.successes": "✅ Successes: {value}",
    "field.errors": "⚠️ Errors: {value}",
    "field.consecutive_failures": "🔁 Consecutive failures: {value}",
    "field.last_used": "🕒 Last used: {value}",
    "field.cooldown": "⏳ Cooldown: {value} remaining",
    "field.last_error": "❗ Last error: {value}",
    "field.added": "🕒 Added: {value}",
    "field.added_count": "Added: {value}",
    "field.duplicates_skipped": "Duplicates skipped: {value}",
    "field.upstream_model": "Upstream model ID: {value}",
    "field.requests": "📈 Requests: {value}",
    "field.last_test": "🧪 Last test: {value}",
    "field.last_test_never": "🧪 Last test: never",
    "field.model": "Model: {value}",
    "field.http_status": "HTTP status: {value}",
    "field.key_used": "Key used: {value}",
    "field.latency": "Latency: {value}",
    "field.response": "Response: {value}",
    "field.error": "Error: {value}",
    "field.cause": "Cause: {value}",
    "field.failure_detail": "• {value}",
    "cause.api_key": "🔑 API Key",
    "cause.proxy": "🌐 Proxy (not API Key)",
    "cause.missing_keys": "🔑 Missing Keys",
    "field.key": "Key: {value}",
    "field.use_as": "Use it as: {value}",
    "field.authorized_users": "Authorized users: {value}",
    "field.total_proxies": "Total proxies: {value}",
    "field.available_proxies": "🟢 Available: {value}",
    "field.assigned_proxies": "🔗 Assigned: {value}",
    "field.protocol": "Protocol: {value}",
    "field.endpoint": "Endpoint: {value}",
    "field.auth": "Auth: {value}",
    "field.username": "Username: {value}",
    "field.bound_key": "Bound key: {value}",
    "field.bound_at": "Bound at: {value}",
    "field.successful_requests": "✅ Successful requests: {value}",
    "field.failed_requests": "⚠️ Failed requests: {value}",
    "field.last_check": "🔌 Last check: {value}",
    "field.detail": "Detail: {value}",
    "field.keys_in_provider": "Keys in provider: {value}",
    "field.keys_with_proxy": "Keys with a proxy: {value}",
    "field.keys_without_proxy": "Keys without a proxy: {value}",
    "field.global_pool": "<b>Global pool</b>",
    "field.proxies_to_release": "Proxies to release: {value}",
    "field.released_to_pool": "Released back to pool: {value}",
    "field.available_to_delete": "Available proxies to delete: {value}",
    "field.assigned_kept": "Assigned proxies kept: {value}",
    "field.page_info": "Showing page {page}/{pages} · {total} total",
    "field.providers_active": "🔌 Providers: {active}/{total} active",
    "field.keys_healthy": "🔑 Upstream keys: {healthy}/{total} healthy",
    "field.proxies_summary": "🌐 Proxies: {available} available · {assigned} assigned",
    "field.models_active": "🧠 Models: {value} active",
    "field.gateway_keys_count": "🗝 Gateway keys: {value}",
    "field.requests_served": "📈 Requests served: {value}",
    "field.failed_requests_total": "⚠️ Failed requests: {value}",
    "field.current": "Current: {value}",
    "field.current_language": "Current language: <b>{value}</b>",

    # ── prompts ───────────────────────────────────────────────
    "prompt.provider_name": (
        "Send the <b>provider name</b> (a short label, e.g. {example})."
    ),
    "prompt.provider_base_url": (
        "Now send the <b>Base URL</b>\ne.g. {ex1} or {ex2}"
    ),
    "prompt.new_base_url": "Send the new Base URL:",
    "prompt.provider_proxy": (
        "Send a proxy URL ({http}, {https} or {socks}),\n"
        "or send {none} to disable the proxy."
    ),
    "prompt.add_keys": (
        "Paste one key per line (bulk paste supported):\n{example}\n\n"
        "Duplicates are skipped automatically."
    ),
    "prompt.add_models": (
        "Paste one model ID per line (bulk paste supported):\n{example}\n\n"
        "These IDs become the {model} values your gateway clients send."
    ),
    "prompt.add_admin": (
        "Send the <b>Telegram user ID</b> to authorize (digits only).\n\n"
        "Tip: the user can find their ID by messaging the bot — it is shown "
        "in the access-denied reply."
    ),
    "prompt.proxy_add": (
        "Paste one proxy per line. Accepted formats:\n\n{examples}\n\n"
        "Lines without a protocol use <b>{protocol}</b>.\n"
        "Duplicates and invalid lines are skipped automatically."
    ),
    "prompt.proxy_test_running": "🔌 Testing proxy…",

    # ── validations ───────────────────────────────────────────
    "valid.name_empty": "⚠️ Name cannot be empty. Try again:",
    "valid.name_too_long": "⚠️ Name is too long (max 120 characters). Try again:",
    "valid.name_exists": "⚠️ A provider named {name} already exists.\nSend a different name:",
    "valid.url_invalid": "⚠️ {error}\nSend a valid URL, e.g. {example}",
    "valid.url_invalid_short": "⚠️ {error}\nSend a valid URL:",
    "valid.no_keys": "⚠️ No keys detected. Paste at least one key:",
    "valid.no_models": "⚠️ No model IDs detected. Paste at least one:",
    "valid.no_proxies": "⚠️ No proxy lines detected. Paste at least one proxy:",
    "valid.admin_not_numeric": "⚠️ That is not a numeric Telegram ID. Send digits only:",

    # ── alerts ────────────────────────────────────────────────
    "alert.no_proxies_bound": "No proxies are bound to this provider.",
    "alert.no_available_proxies": "No available proxies in the pool. Add some via 🌐 Proxies.",
    "alert.no_unassigned_proxies": "No unassigned proxies to clear.",
    "alert.bound_count": "Bound {count}",
    "alert.released_count": "Released {count}",
    "alert.assigned_ok": "Assigned ✅",
    "alert.not_assigned": "Not assigned",
    "alert.unbound": "Unbound",
    "alert.already_free": "Already free",
    "alert.no_proxy_bound": "No proxy bound",
    "alert.proto_http": "Default protocol: http",
    "alert.proto_socks5": "Default protocol: socks5",
    "alert.cancelled": "Cancelled",
    "alert.removed_count": "{count} removed",

    # ── prose blocks ──────────────────────────────────────────
    "text.delete_provider_confirm": (
        "This permanently removes {keys} key(s) and {models} model(s)."
    ),
    "text.strategy_help": (
        "<b>1️⃣ Sequential (Failover)</b>\n"
        "Pins all traffic to one primary key; on failure (401/403/429/5xx/timeout) "
        "it is marked unhealthy and the next healthy key takes over.\n\n"
        "<b>2️⃣ Round-Robin (Load Balance)</b>\n"
        "Distributes requests evenly across every healthy key in rotation."
    ),
    "text.proxies_menu_body": (
        "Proxies live in a shared pool, independent of providers. "
        "Each proxy is bound <b>permanently 1:1</b> to a single API key — "
        "it never rotates between requests."
    ),
    "text.proxies_menu_hint": (
        "Use <b>⚡ Auto-Assign Proxies</b> inside a provider to pair its keys."
    ),
    "text.provider_proxies_help": (
        "<b>⚡ Auto-Assign Proxies</b> pairs each key that has no proxy "
        "with one available proxy (1:1, permanent). Existing bindings are "
        "never overwritten."
    ),
    "text.provider_unbind_help": (
        "<b>🔓 Unbind All</b> releases every proxy bound to this provider's "
        "keys back to the global pool."
    ),
    "text.proxy_clear_warning": (
        "This cannot be undone. Assigned proxies are never touched."
    ),
    "text.proxy_unbind_warning": (
        "Released proxies return to the global pool as 🟢 Available "
        "and can be reassigned later."
    ),
    "text.proxy_bound_to_key": "Bound to key {key}",
    "text.proxy_available_line": "Available · {protocol}",
    "text.proxy_auth_user_pass": "🔐 user + pass",
    "text.proxy_auth_none": "— none —",
    "text.proxy_sticky": "<b>sticky 1:1</b>",
    "text.proxy_inline_override": "(inline override)",
    "text.proxy_none_direct": "— none (direct) —",
    "text.proxy_reachable": "✅ reachable",
    "text.proxy_unreachable": "❌ unreachable",
    "text.proxy_rejected_lines": "<b>Rejected lines</b>",
    "text.proxy_more_invalid": "… and {count} more",
    "text.proxy_import_summary": (
        "Added: <b>{added}</b> | Duplicates skipped: <b>{duplicates}</b> "
        "| Invalid: <b>{invalid}</b>"
    ),
    "text.auto_assign_bound": "✅ Bound <b>{bound}</b> proxies to <b>{bound}</b> keys.",
    "text.auto_assign_missing": "⚠️ <b>{missing}</b> keys still need proxies.",
    "text.auto_assign_pool_empty": (
        "The global pool has no available proxies left — "
        "add more via <b>🌐 Proxies → ➕ Add Proxies</b>."
    ),
    "text.proxy_unbound_msg": "🔓 Proxy unbound and returned to the pool.",
    "text.proxy_no_proxy_msg": "⚠️ This key had no proxy.",
    "text.proxy_released_msg": "🔓 Proxy released back to the pool.",
    "text.proxy_already_free_msg": "⚠️ Proxy was already free.",
    "text.proxy_deleted_msg": "🗑 Proxy deleted.",
    "text.proxy_cleared_msg": "🗑 Cleared <b>{count}</b> unassigned proxies.",
    "text.key_reset_msg": "♻️ <b>Key reset to 🟢 Active.</b>",
    "text.keys_reset_msg": "♻️ <b>{count} key(s) reset to 🟢 Active.</b>",
    "text.testing_model": "🧪 <b>Testing {model}…</b>",
    "text.testing_prompt": "Sending: {prompt}",
    "text.key_deleted_msg": "🗑 Key deleted.",
    "text.model_deleted_msg": "🗑 Model deleted.",
    "text.admin_removed_msg": "🗑 <b>{id}</b> removed from the whitelist.",
    "text.admin_added_msg": "✅ <b>{id}</b> added to the whitelist.",
    "text.admin_already_gone": "⚠️ Admin was already gone.",
    "text.gateway_endpoints": "<b>Endpoints</b>",
    "text.gateway_endpoint_chat": "• {ep} — JSON or SSE stream",
    "text.gateway_endpoint_models": "• {ep} — active models",
    "text.gateway_endpoint_health": "• {ep} — liveness",
    "text.gateway_auth": "<b>Auth</b>",
    "text.gateway_streaming": "<b>Streaming</b>",
    "text.gateway_streaming_body": 'Add {code} to the request body.',
    "text.gateway_failover": "<b>Failover</b>",
    "text.gateway_failover_body": (
        "Up to {attempts} key attempts per request; "
        "failed keys enter cooldown automatically."
    ),
    "text.role_super_admin": "👑 Super-admin",
    "text.role_admin": "👤 Admin",
    "text.test_verdict_ok": "✅ OK",
    "text.test_verdict_failed": "❌ Failed",
    "text.test_failed_mark": " · 🧪 failed",
    "title.proxy_picker": "🌐 <b>Choose a Replacement Proxy</b>",
    "title.proxy_verifying": "⏳ <b>Verifying a Proxy Before Binding</b>",
    "title.proxy_verify_failed": "❌ <b>Proxy Verification — Failed</b>",
    "text.key_recovery_hint": (
        "🤖 Background monitor: this key is rechecked automatically when the "
        "cooldown ends and reactivated as soon as it works."
    ),
    "text.proxy_failure_hint": (
        "🌐 The bound proxy is the problem — not the API key. "
        "Choose another proxy below; it will be verified before binding."
    ),
    "text.proxy_picker_hint": (
        "Tap a proxy below. It is verified with a real model request before "
        "it is bound to the key, then the model is retested automatically."
    ),
    "text.proxy_picker_empty": (
        "No healthy available proxies to try. Add working proxies to the "
        "pool (or test/reset failing ones) first."
    ),
    "text.proxy_verify_running": (
        "1) proxy tunnel check  2) real provider request through it  "
        "3) bind + retest model. Please wait…"
    ),
    "text.proxy_verify_stage_tunnel": "Proxy tunnel check",
    "text.proxy_verify_stage_provider": "Provider request through proxy",
    "text.proxy_rebound_msg": "✅ Verified proxy {proxy} was bound to key {key}.",
    "field.current_proxy": "Current failing proxy: {value}",
    "field.healthy_candidates": "✅ Healthy available proxies: {value}",
    "field.skipped_proxies": "⚠️ Skipped failing proxies: {value}",
    "field.stage": "Stage: {value}",
    "prompt.proxy_verify_running": "⏳ Verifying proxy…",
    "text.key_success_errors": "   ✅ {ok} · ⚠️ {err}",
    "text.key_cooldown_suffix": " · ⏳ cooldown {value}",
    "text.model_counters": "   📈 {req} req · ⚠️ {err}{extra}",
    "text.gateway_key_counters": "   📈 {req} req · ⚠️ {err} · 🕒 {used}",
    "text.recent_request_line": "{mark} {stream} {model} · {status} · {latency}",
    "text.provider_line": "   🔗 {url}",
    "text.provider_line2": (
        "   🔑 {healthy}/{total} healthy keys · 🧠 {models} models · 🔀 {strategy}"
    ),
    "text.admin_denied": (
        "🚫 <b>Access denied.</b>\n\n"
        "You are not authorized to use this bot.\n"
        "Your Telegram ID: {id}"
    ),
    "text.admin_denied_alert": "🚫 Access denied.",

    # ── backup ────────────────────────────────────────────────
    "text.backup_intro": (
        "A consistent snapshot of the SQLite database, taken with the "
        "online backup API while the gateway is running."
    ),
    "text.backup_delivered": (
        "The database snapshot was sent to you as a file. "
        "The temporary copy on the server was deleted."
    ),
    "text.backup_scheduled": (
        "An automatic backup is sent to the super-admin every {hours} hours."
    ),
    "text.backup_disabled": "Automatic backups are disabled (BACKUP_ENABLED=false).",
    "text.backup_manual_hint": "Tap 📦 Backup at any time for a fresh snapshot.",
    "text.backup_failed": (
        "❌ <b>Backup failed.</b>\n{error}\n\nThe database was not touched."
    ),
    "text.backup_caption": (
        "📦 <b>Database backup</b>\n"
        "🕒 Taken at: {time}\n"
        "📦 Size: {size}\n"
        "📊 Database: {providers} providers · {keys} active keys · "
        "{models} models · {proxies} proxies · {gateway_keys} gateway keys"
    ),
    "text.backup_caption_scheduled": "⏰ <b>Automatic backup</b>",
    "text.backup_caption_manual": "👤 <b>Manual backup</b>",
    "alert.backup_sent": "📦 Backup sent",
    "alert.backup_failed": "❌ Backup failed",
    "alert.backup_working": "⏳ Creating snapshot…",

    # ── units / misc ──────────────────────────────────────────
    "unit.ms": "{value} ms",
    "unit.req": "{value} req",
    "misc.unknown": "—",
    "misc.unknown_error": "unknown error",
    "misc.http": "HTTP {code}",
    "misc.protocol_none": "— none —",
    "misc.language_en": "English",
    "misc.language_ar": "Arabic",
}
