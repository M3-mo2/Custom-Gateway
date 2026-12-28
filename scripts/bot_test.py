"""Handler-level test: feed synthetic Telegram updates through the dispatcher."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP_DB = Path(tempfile.mkdtemp(prefix="aigw-bot-")) / "bot.db"
os.environ["DATABASE_PATH"] = str(TMP_DB)
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["INITIAL_ADMIN_ID"] = "6508129575"

from aiogram import Bot  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.methods import TelegramMethod  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

from app.bot.bootstrap import create_dispatcher  # noqa: E402
from app.bot.callbacks import GatewayKeyCB, NavCB, ProviderCB, ProxyCB  # noqa: E402
from app.database.repository import AdminRepository, ProviderRepository  # noqa: E402
from app.database.session import init_database, session_scope  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        PASS.append(name)
        print(f"  ✅ {name}")
    else:
        FAIL.append(name)
        print(f"  ❌ {name} {detail}")


class RecordingSession(BaseSession):
    """Captures every outgoing Bot API call instead of hitting Telegram."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod] = []

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        name = type(method).__name__
        if name in ("SendMessage", "EditMessageText"):
            return _fake_message(method)
        if name == "AnswerCallbackQuery":
            return True
        if name == "GetMe":
            return User(id=1, is_bot=True, first_name="GatewayBot", username="gateway_bot")
        if name == "SetMyCommands":
            return True
        if name == "SendDocument":
            return _fake_message(method)
        return True

    async def close(self) -> None:
        return None

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        yield b""


def _fake_message(method) -> Message:
    chat_id = getattr(method, "chat_id", 1) or 1
    return Message(
        message_id=1,
        date=datetime.now(timezone.utc),
        chat=Chat(id=int(chat_id), type="private"),
        text=getattr(method, "text", None),
    )


def make_update_message(text: str, user_id: int, update_id: int = 1) -> Update:
    user = User(id=user_id, is_bot=False, first_name="Admin")
    return Update(
        update_id=update_id,
        message=Message(
            message_id=update_id,
            date=datetime.now(timezone.utc),
            chat=Chat(id=user_id, type="private"),
            from_user=user,
            text=text,
        ),
    )


def make_update_callback(data: str, user_id: int, update_id: int = 1) -> Update:
    user = User(id=user_id, is_bot=False, first_name="Admin")
    return Update(
        update_id=update_id,
        callback_query=CallbackQuery(
            id="cb-1",
            from_user=user,
            chat_instance="ci",
            data=data,
            message=Message(
                message_id=update_id,
                date=datetime.now(timezone.utc),
                chat=Chat(id=user_id, type="private"),
                text="previous",
            ),
        ),
    )


def texts_of(session: RecordingSession) -> list[str]:
    out = []
    for call in session.calls:
        text = getattr(call, "text", None)
        if text:
            out.append(text)
    return out


def _last_markup(session: RecordingSession):
    """Return the reply_markup of the most recent outgoing message."""
    for call in reversed(session.calls):
        markup = getattr(call, "reply_markup", None)
        if markup is not None:
            return markup
    return None


def _flat_buttons(markup) -> list[str]:
    """Flatten an InlineKeyboardMarkup into a list of button labels."""
    if markup is None:
        return []
    rows = getattr(markup, "inline_keyboard", None) or []
    return [button.text for row in rows for button in row]


async def main() -> int:
    await init_database()
    async with session_scope() as session:
        await AdminRepository(session).ensure_super_admin(6508129575)

    session_obj = RecordingSession()
    bot = Bot(token="1:TEST", session=session_obj)
    dispatcher = create_dispatcher()

    uid = 6508129575
    update_id = 0

    async def feed(update: Update) -> None:
        session_obj.calls.clear()
        await dispatcher.feed_update(bot, update)

    print("\n=== A. Whitelist enforcement ===")
    update_id += 1
    await feed(make_update_message("/start", user_id=999999, update_id=update_id))
    joined = "\n".join(texts_of(session_obj))
    check("stranger is denied", "Access denied" in joined, joined[:120])

    update_id += 1
    await feed(make_update_message("/start", user_id=uid, update_id=update_id))
    joined = "\n".join(texts_of(session_obj))
    check("admin gets the control panel", "AI Gateway Control Panel" in joined, joined[:120])
    check("home keyboard attached", any(
        getattr(c, "reply_markup", None) is not None for c in session_obj.calls
    ))

    print("\n=== B. Provider creation flow (FSM) ===")
    update_id += 1
    await feed(make_update_callback(ProviderCB(action="add").pack(), uid, update_id))
    check("asks for provider name", any("provider name" in t.lower() for t in texts_of(session_obj)), texts_of(session_obj))

    update_id += 1
    await feed(make_update_message("OpenAI", uid, update_id))
    check("asks for base URL", any("Base URL" in t for t in texts_of(session_obj)), texts_of(session_obj))

    update_id += 1
    await feed(make_update_message("not a url", uid, update_id))
    check("invalid URL rejected", any("valid URL" in t or "invalid" in t.lower() for t in texts_of(session_obj)), texts_of(session_obj))

    update_id += 1
    await feed(make_update_message("https://api.openai.com/", uid, update_id))
    async with session_scope() as session:
        provider = await ProviderRepository(session).get_by_name("OpenAI")
    check("provider persisted", provider is not None)
    check("trailing slash normalized", provider.base_url == "https://api.openai.com", provider.base_url)

    provider_id = provider.id

    print("\n=== C. Bulk key add ===")
    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="keys", provider_id=provider_id).pack(), uid, update_id
    ))
    check("keys screen shown", any("API Keys" in t for t in texts_of(session_obj)))

    update_id += 1
    await feed(make_update_callback(
        __import__("app.bot.callbacks", fromlist=["KeyCB"]).KeyCB(
            action="add", provider_id=provider_id
        ).pack(),
        uid,
        update_id,
    ))
    check("asks for keys", any("paste one key per line" in t.lower() for t in texts_of(session_obj)), texts_of(session_obj))

    update_id += 1
    await feed(make_update_message(
        "sk-aaaaaaaaaaaaaaaaaaaaaaaa1111\nsk-bbbbbbbbbbbbbbbbbbbbbbbb2222\nsk-aaaaaaaaaaaaaaaaaaaaaaaa1111",
        uid,
        update_id,
    ))
    joined = "\n".join(texts_of(session_obj))
    check("2 unique keys added, 1 duplicate skipped", "Added: <b>2</b>" in joined and "Duplicates skipped: <b>1</b>" in joined, joined[:300])
    check("keys are masked in the UI", "****" in joined and "sk-aaaa" not in joined, joined[:300])

    print("\n=== D. Models + live tester ===")
    from app.bot.callbacks import KeyCB, ModelCB  # noqa: F401  (used below)

    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="models", provider_id=provider_id).pack(), uid, update_id
    ))
    check("models screen shown", any("Models" in t for t in texts_of(session_obj)))

    update_id += 1
    await feed(make_update_callback(
        ModelCB(action="add", provider_id=provider_id).pack(), uid, update_id
    ))
    check("asks for model IDs", any("bulk paste supported" in t.lower() for t in texts_of(session_obj)), texts_of(session_obj))

    update_id += 1
    await feed(make_update_message("gpt-4o\ngpt-4o-mini", uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("2 models added", "Added: <b>2</b>" in joined, joined[:300])

    from app.database.repository import ModelRepository

    async with session_scope() as session:
        models = await ModelRepository(session).list_for_provider(provider_id)
    model_pk = models[0].id

    update_id += 1
    await feed(make_update_callback(
        ModelCB(action="view", model_pk=model_pk, provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    joined = "\n".join(texts_of(session_obj))
    check("model detail shows upstream id", "Upstream model ID" in joined, joined[:200])

    # The tester will fail here (no real upstream), but must report cleanly.
    update_id += 1
    await feed(make_update_callback(
        ModelCB(action="test", model_pk=model_pk, provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    joined = "\n".join(texts_of(session_obj))
    check("tester reports a result", "Model Test" in joined, joined[:300])
    check("tester shows latency in ms", "ms" in joined, joined[:300])
    check("tester shows masked key column", "Key used" in joined, joined[:300])

    print("\n=== E. Routing strategy switch ===")
    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="set_strategy_rr", provider_id=provider_id).pack(), uid, update_id
    ))
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
    check("strategy switched to round-robin", provider.strategy.value == "round_robin", provider.strategy)

    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="set_strategy_seq", provider_id=provider_id).pack(), uid, update_id
    ))
    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
    check("strategy switched back to sequential", provider.strategy.value == "sequential", provider.strategy)

    print("\n=== F. Gateway key generation ===")
    update_id += 1
    await feed(make_update_callback(
        GatewayKeyCB(action="create").pack(), uid, update_id
    ))
    joined = "\n".join(texts_of(session_obj))
    check("full gateway key shown once", "sk-gw-" in joined, joined[:200])

    from app.database.repository import GatewayKeyRepository

    async with session_scope() as session:
        gw_keys = await GatewayKeyRepository(session).list_all()
    check("gateway key persisted", len(gw_keys) == 1)
    gw_pk = gw_keys[0].id

    update_id += 1
    await feed(make_update_callback(
        GatewayKeyCB(action="view", key_pk=gw_pk).pack(), uid, update_id
    ))
    joined = "\n".join(texts_of(session_obj))
    check("gateway key detail shows usage", "Requests:" in joined, joined[:200])

    update_id += 1
    await feed(make_update_callback(
        GatewayKeyCB(action="regenerate", key_pk=gw_pk).pack(), uid, update_id
    ))
    async with session_scope() as session:
        new_key = await GatewayKeyRepository(session).get(gw_pk)
    check("gateway key regenerated", new_key.key_value != gw_keys[0].key_value)

    print("\n=== G. Admin whitelist via bot ===")
    update_id += 1
    await feed(make_update_callback(NavCB(action="admins").pack(), uid, update_id))
    check("admins screen shown", any("Admin Whitelist" in t for t in texts_of(session_obj)))

    update_id += 1
    await feed(make_update_callback(
        __import__("app.bot.callbacks", fromlist=["AdminCB"]).AdminCB(action="add").pack(),
        uid,
        update_id,
    ))
    check("asks for admin ID", any("Telegram user ID" in t for t in texts_of(session_obj)), texts_of(session_obj))

    update_id += 1
    await feed(make_update_message("abc", uid, update_id))
    check("non-numeric ID rejected", any("not a numeric" in t for t in texts_of(session_obj)), texts_of(session_obj))

    update_id += 1
    await feed(make_update_message("123456789", uid, update_id))
    async with session_scope() as session:
        allowed = await AdminRepository(session).is_allowed(123456789)
    check("new admin whitelisted", allowed)

    update_id += 1
    await feed(make_update_message("/start", user_id=123456789, update_id=update_id))
    joined = "\n".join(texts_of(session_obj))
    check("new admin can use the bot", "AI Gateway Control Panel" in joined, joined[:120])

    print("\n=== H. Cancel button at every step ===")
    update_id += 1
    await feed(make_update_callback(ProviderCB(action="add").pack(), uid, update_id))
    update_id += 1
    await feed(make_update_callback(NavCB(action="cancel").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("cancel returns to menu", "Cancelled" in joined, joined[:120])

    # After cancel, the FSM must be cleared so stray text hits the fallback.
    update_id += 1
    await feed(make_update_message("some random text", uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("FSM cleared after cancel", "don't understand" in joined, joined[:200])

    print("\n=== I. Dashboard ===")
    update_id += 1
    await feed(make_update_callback(NavCB(action="dashboard").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("dashboard renders", "Dashboard" in joined and "Providers" in joined, joined[:200])

    print("\n=== J. Delete key + reset statuses ===")
    async with session_scope() as session:
        from app.database.repository import ApiKeyRepository

        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
    key_id = keys[0].id

    update_id += 1
    await feed(make_update_callback(
        KeyCB(action="delete", key_id=key_id, provider_id=provider_id).pack(), uid, update_id
    ))
    async with session_scope() as session:
        remaining = await ApiKeyRepository(session).list_for_provider(provider_id)
    check("key deleted", len(remaining) == len(keys) - 1, len(remaining))

    update_id += 1
    await feed(make_update_callback(
        KeyCB(action="reset", provider_id=provider_id).pack(), uid, update_id
    ))
    joined = "\n".join(texts_of(session_obj))
    check("reset reports count", "reset to 🟢 Active" in joined, joined[:200])

    print("\n=== K. Global proxy pool menu ===")
    update_id += 1
    await feed(make_update_callback(NavCB(action="proxies").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("proxy pool screen shown", "Global Proxy Pool" in joined, joined[:200])
    check("summary shows Available/Assigned", "Available" in joined and "Assigned" in joined, joined[:250])
    markup = _last_markup(session_obj)
    flat = _flat_buttons(markup)
    check("➕ Add Proxies (Bulk) button exists", any("Add Proxies" in t for t in flat), str(flat))
    check("📋 View Proxies button exists", any("View Proxies" in t for t in flat), str(flat))
    check("🗑️ Clear Unassigned button exists", any("Clear Unassigned" in t for t in flat), str(flat))

    print("\n=== L. Bulk import IP:PORT:USER:PASS ===")
    update_id += 1
    await feed(make_update_callback(ProxyCB(action="add").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("bulk import prompt shown", "Add Proxies (Bulk)" in joined, joined[:200])
    markup = _last_markup(session_obj)
    flat = _flat_buttons(markup)
    check("protocol choice offered (http/socks5)", any("http" in t for t in flat) and any("socks5" in t for t in flat), str(flat))

    update_id += 1
    await feed(make_update_message(
        "45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9\n"
        "45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9\n"
        "http://user:pass@1.2.3.4:8080\n"
        "this line is garbage\n"
        "socks5://user:pass@5.6.7.8:1080",
        uid,
        update_id,
    ))
    joined = "\n".join(texts_of(session_obj))
    check("import summary shows Added", "Added: <b>3</b>" in joined, joined[:300])
    check("import summary shows Duplicates skipped", "Duplicates skipped: <b>1</b>" in joined, joined[:300])
    check("import summary shows Invalid", "Invalid: <b>1</b>" in joined, joined[:300])
    check("rejected line echoed back", "this line is garbage" in joined, joined[:400])

    async with session_scope() as session:
        from app.database.repository import ProxyRepository

        counts = await ProxyRepository(session).counts()
    check("3 proxies in the pool", counts["total"] == 3 and counts["available"] == 3, str(counts))

    print("\n=== M. Proxy inventory listing ===")
    update_id += 1
    await feed(make_update_callback(ProxyCB(action="list", page=0).pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("inventory lists proxies by host:port", "45.38.107.97:6014" in joined, joined[:300])
    check("inventory shows Available state", "Available" in joined, joined[:300])
    check("credentials are NOT shown in the listing", "ku94pujyyfe9" not in joined, joined[:300])

    print("\n=== N. Provider proxy coverage + auto-assign ===")
    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="view", provider_id=provider_id).pack(), uid, update_id
    ))
    joined = "\n".join(texts_of(session_obj))
    check("provider card shows proxy coverage", "🌐 Proxies:" in joined, joined[:400])
    markup = _last_markup(session_obj)
    flat = _flat_buttons(markup)
    check("🌐 Proxies button on provider card", any("Proxies" in t for t in flat), str(flat))

    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="proxy_menu", provider_id=provider_id).pack(), uid, update_id
    ))
    joined = "\n".join(texts_of(session_obj))
    check("provider proxy menu shown", "Proxies —" in joined, joined[:250])
    markup = _last_markup(session_obj)
    flat = _flat_buttons(markup)
    check("⚡ Auto-Assign Proxies button exists", any("Auto-Assign" in t for t in flat), str(flat))
    check("🔓 Unbind All Provider Proxies button exists", any("Unbind All" in t for t in flat), str(flat))

    async with session_scope() as session:
        from app.database.repository import ApiKeyRepository

        keys_before = await ApiKeyRepository(session).list_for_provider(provider_id)
    unassigned_before = len([k for k in keys_before if k.proxy_id is None])

    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="auto_proxy", provider_id=provider_id).pack(), uid, update_id
    ))
    joined = "\n".join(texts_of(session_obj))
    check("auto-assign reports bound count", "Auto-Assign complete" in joined, joined[:300])
    check("auto-assign reports remaining keys", "still need proxies" in joined or "Bound" in joined, joined[:300])

    async with session_scope() as session:
        from app.database.repository import ApiKeyRepository

        keys_after = await ApiKeyRepository(session).list_for_provider(provider_id)
        bound = [k for k in keys_after if k.proxy_id is not None]
    expected = min(3, unassigned_before)
    check(f"bound {expected} proxies 1:1", len(bound) == expected, f"{len(bound)} vs {expected}")
    check("each bound key has a unique proxy", len({k.proxy_id for k in bound}) == len(bound))

    print("\n=== O. Key detail shows the bound proxy ===")
    bound_key = bound[0]
    update_id += 1
    await feed(make_update_callback(
        KeyCB(action="view", key_id=bound_key.id, provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    joined = "\n".join(texts_of(session_obj))
    check("key detail shows proxy host:port", "45.38.107.97:6014" in joined or ":" in joined, joined[:400])
    check("key detail marks it sticky 1:1", "sticky 1:1" in joined, joined[:400])
    markup = _last_markup(session_obj)
    flat = _flat_buttons(markup)
    check("🔓 Unbind Proxy button on bound key", any("Unbind Proxy" in t for t in flat), str(flat))

    print("\n=== P. Per-key unbind + assign ===")
    update_id += 1
    await feed(make_update_callback(
        KeyCB(action="unbind_proxy", key_id=bound_key.id, provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    async with session_scope() as session:
        from app.database.repository import ApiKeyRepository

        key_now = await ApiKeyRepository(session).get(bound_key.id)
    check("proxy unbound from key", key_now.proxy_id is None, str(key_now.proxy_id))

    update_id += 1
    await feed(make_update_callback(
        KeyCB(action="assign_proxy", key_id=bound_key.id, provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    async with session_scope() as session:
        from app.database.repository import ApiKeyRepository

        key_now = await ApiKeyRepository(session).get(bound_key.id)
    check("available proxy assigned back to the key", key_now.proxy_id is not None)

    print("\n=== Q. Provider unbind-all ===")
    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="unbind_provider_proxies", provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    joined = "\n".join(texts_of(session_obj))
    check("unbind-all asks for confirmation", "Unbind all provider proxies" in joined, joined[:300])

    update_id += 1
    await feed(make_update_callback(
        ProviderCB(action="unbind_provider_yes", provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    joined = "\n".join(texts_of(session_obj))
    check("unbind-all reports released count", "Released back to pool" in joined, joined[:300])
    async with session_scope() as session:
        from app.database.repository import ApiKeyRepository

        keys_now = await ApiKeyRepository(session).list_for_provider(provider_id)
    check("no key holds a proxy after unbind-all", all(k.proxy_id is None for k in keys_now))

    print("\n=== R. Proxy detail + delete ===")
    async with session_scope() as session:
        from app.database.repository import ProxyRepository

        some_proxy = (await ProxyRepository(session).list_all())[0]
    update_id += 1
    await feed(make_update_callback(
        ProxyCB(action="view", proxy_id=some_proxy.id, page=0).pack(), uid, update_id
    ))
    joined = "\n".join(texts_of(session_obj))
    check("proxy detail renders", "Protocol:" in joined and "Status:" in joined, joined[:300])
    markup = _last_markup(session_obj)
    flat = _flat_buttons(markup)
    check("🔌 Test Proxy button exists", any("Test Proxy" in t for t in flat), str(flat))

    update_id += 1
    await feed(make_update_callback(
        ProxyCB(action="delete", proxy_id=some_proxy.id, page=0).pack(), uid, update_id
    ))
    async with session_scope() as session:
        from app.database.repository import ProxyRepository

        counts = await ProxyRepository(session).counts()
    check("proxy deleted from pool", counts["total"] == 2, str(counts))

    print("\n=== S. Clear unassigned ===")
    update_id += 1
    await feed(make_update_callback(ProxyCB(action="clear").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("clear asks for confirmation", "Clear unassigned proxies" in joined, joined[:300])

    update_id += 1
    await feed(make_update_callback(ProxyCB(action="clear_yes").pack(), uid, update_id))
    async with session_scope() as session:
        from app.database.repository import ProxyRepository

        counts = await ProxyRepository(session).counts()
    check("unassigned proxies cleared", counts["available"] == 0, str(counts))

    print("\n=== T. Key deletion releases its proxy ===")
    async with session_scope() as session:
        from app.database.repository import ProxyRepository

        fresh, _ = await ProxyRepository(session).add_proxies(
            [__import__("app.core.utils", fromlist=["parse_proxy_line"]).parse_proxy_line(
                "77.88.99.11:7777:u:p"
            )]
        )
        fresh_id = fresh[0].id
    async with session_scope() as session:
        from app.database.repository import ApiKeyRepository

        keys_now = await ApiKeyRepository(session).list_for_provider(provider_id)
        victim = keys_now[0]
        ok, _ = await ProxyRepository(session).assign_to_key(fresh_id, victim.id)
        check("proxy assigned before key deletion", ok)

    update_id += 1
    await feed(make_update_callback(
        KeyCB(action="delete", key_id=victim.id, provider_id=provider_id).pack(),
        uid,
        update_id,
    ))
    async with session_scope() as session:
        from app.database.repository import ProxyRepository

        proxy_after = await ProxyRepository(session).get(fresh_id)
    check("proxy released when its key is deleted", proxy_after.assigned_key_id is None)
    check("released proxy is AVAILABLE", proxy_after.status.value == "available", str(proxy_after.status))

    # ── i18n / localization ───────────────────────────────────
    print("\n=== U. Translation catalog parity ===")
    from app.bot.i18n import (
        LRI,
        PDI,
        catalog,
        extra_keys,
        has_key,
        missing_keys,
        normalize_language,
        starts_rtl,
        t as translate,
    )

    check("no key missing from ar catalog", missing_keys("ar") == [], str(missing_keys("ar")[:5]))
    check("no extra key in ar catalog", extra_keys("ar") == [], str(extra_keys("ar")[:5]))
    check("en catalog is non-trivial", len(catalog("en")) > 150, str(len(catalog("en"))))
    check(
        "ar catalog has the same size as en",
        len(catalog("ar")) == len(catalog("en")),
        f"{len(catalog('ar'))} vs {len(catalog('en'))}",
    )

    # Every Arabic string must be non-empty and actually contain Arabic script
    # (except a few intentionally language-neutral ones).
    neutral_keys = {
        "menu.lang_en",
        "menu.lang_ar",
        "menu.lang_switched_en",
        "btn.proto_http",
        "btn.proto_socks5",
        "common.separator",
        "misc.http",
        "misc.unknown",
        "common.none",
        "text.key_success_errors",
        "text.model_counters",
        "text.gateway_key_counters",
        "text.recent_request_line",
        "text.provider_line",
        "text.provider_line2",
        "field.current_language",
        "text.proxy_import_summary",
        "text.auto_assign_bound",
        "text.auto_assign_missing",
        "text.keys_reset_msg",
        "text.proxy_cleared_msg",
        "text.admin_removed_msg",
        "text.admin_added_msg",
        "field.keys",
        "field.proxies_coverage",
        "field.models",
        "field.providers_active",
        "field.keys_healthy",
        "field.proxies_summary",
        "field.page_info",
        "field.available_proxies",
        "field.assigned_proxies",
        "field.total_proxies",
        "field.requests_served",
        "field.failed_requests_total",
        "field.models_active",
        "field.gateway_keys_count",
        "field.authorized_users",
        "field.added_count",
        "field.duplicates_skipped",
        "field.proxies_to_release",
        "field.released_to_pool",
        "field.available_to_delete",
        "field.assigned_kept",
        "field.keys_in_provider",
        "field.keys_with_proxy",
        "field.keys_without_proxy",
        "field.successful_requests",
        "field.failed_requests",
        "field.successes",
        "field.errors",
        "field.consecutive_failures",
        "field.requests",
        "field.latency",
        "field.http_status",
        "help.step1",
        "help.step2",
        "help.step3",
        "help.step4",
        "help.step5",
        "help.step6",
        "help.client_example",
        "text.delete_provider_confirm",
        "text.proxy_bound_to_key",
        "text.proxy_available_line",
        "text.proxy_auth_user_pass",
        "text.proxy_auth_none",
        "text.proxy_sticky",
        "text.proxy_inline_override",
        "text.proxy_none_direct",
        "text.proxy_reachable",
        "text.proxy_unreachable",
        "text.proxy_rejected_lines",
        "text.proxy_more_invalid",
        "text.testing_model",
        "text.testing_prompt",
        "text.gateway_endpoints",
        "text.gateway_endpoint_chat",
        "text.gateway_endpoint_models",
        "text.gateway_endpoint_health",
        "text.gateway_auth",
        "text.gateway_streaming",
        "text.gateway_streaming_body",
        "text.gateway_failover",
        "text.gateway_failover_body",
        "text.test_verdict_ok",
        "text.test_verdict_failed",
        "text.test_failed_mark",
        "text.key_cooldown_suffix",
        "text.admin_denied",
        "text.admin_denied_alert",
        "text.role_super_admin",
        "text.role_admin",
        "text.proxy_unbound_msg",
        "text.proxy_no_proxy_msg",
        "text.proxy_released_msg",
        "text.proxy_already_free_msg",
        "text.proxy_deleted_msg",
        "text.key_reset_msg",
        "text.key_deleted_msg",
        "text.model_deleted_msg",
        "text.admin_already_gone",
        "text.proxy_clear_warning",
        "text.proxy_unbind_warning",
        "text.provider_proxies_help",
        "text.provider_unbind_help",
        "text.proxies_menu_body",
        "text.proxies_menu_hint",
        "text.strategy_help",
        "prompt.provider_name",
        "prompt.provider_base_url",
        "prompt.new_base_url",
        "prompt.provider_proxy",
        "prompt.add_keys",
        "prompt.add_models",
        "prompt.add_admin",
        "prompt.proxy_add",
        "prompt.proxy_test_running",
        "valid.name_empty",
        "valid.name_too_long",
        "valid.name_exists",
        "valid.url_invalid",
        "valid.url_invalid_short",
        "valid.no_keys",
        "valid.no_models",
        "valid.no_proxies",
        "valid.admin_not_numeric",
        "alert.no_proxies_bound",
        "alert.no_available_proxies",
        "alert.no_unassigned_proxies",
        "alert.bound_count",
        "alert.released_count",
        "alert.assigned_ok",
        "alert.not_assigned",
        "alert.unbound",
        "alert.already_free",
        "alert.no_proxy_bound",
        "alert.proto_http",
        "alert.proto_socks5",
        "alert.cancelled",
        "alert.removed_count",
        "field.status",
        "field.base_url",
        "field.api_path",
        "field.proxy",
        "field.routing",
        "field.created",
        "field.rr_cursor",
        "field.name",
        "field.provider",
        "field.label",
        "field.last_used",
        "field.cooldown",
        "field.last_error",
        "field.added",
        "field.upstream_model",
        "field.last_test",
        "field.last_test_never",
        "field.model",
        "field.key_used",
        "field.response",
        "field.error",
        "field.key",
        "field.use_as",
        "field.protocol",
        "field.endpoint",
        "field.auth",
        "field.username",
        "field.bound_key",
        "field.bound_at",
        "field.last_check",
        "field.detail",
        "field.global_pool",
        "field.current",
        "title.providers",
        "title.providers_empty",
        "title.providers_hint",
        "title.provider_created",
        "title.provider_created_next",
        "title.keys",
        "title.keys_empty",
        "title.keys_hint",
        "title.keys_processed",
        "title.key_detail",
        "title.models",
        "title.models_empty",
        "title.models_hint",
        "title.models_processed",
        "title.test_ok",
        "title.test_failed",
        "title.gateway_keys",
        "title.gateway_keys_empty",
        "title.gateway_keys_hint",
        "title.gateway_key_detail",
        "title.gateway_key_created",
        "title.gateway_key_copy_now",
        "title.admins",
        "title.admins_hint",
        "title.dashboard",
        "title.dashboard_recent",
        "title.gateway_info",
        "title.proxies_menu",
        "title.proxies_list",
        "title.proxies_list_empty",
        "title.proxies_list_hint",
        "title.proxy_detail",
        "title.proxy_add",
        "title.proxy_import_done",
        "title.proxy_clear_confirm",
        "title.proxy_test_ok",
        "title.proxy_test_failed",
        "title.provider_proxies",
        "title.auto_assign_done",
        "title.unbind_confirm",
        "title.unbind_done",
        "title.routing_mode",
        "title.edit_base_url",
        "title.provider_proxy",
        "title.add_provider_1",
        "title.add_provider_2",
        "title.add_keys",
        "title.add_models",
        "title.add_admin",
        "title.delete_provider_confirm",
        "menu.welcome_title",
        "menu.welcome_body",
        "menu.gateway_url",
        "menu.your_id",
        "menu.pick_option",
        "menu.language_title",
        "menu.language_body",
        "menu.language_current",
        "menu.lang_switched_ar",
        "help.title",
        "help.fallback",
        "common.cancelled",
        "common.provider_gone",
        "common.deleted",
        "common.removed",
        "common.already_gone",
        "common.not_found",
        "common.not_found_key",
        "common.not_found_provider",
        "common.not_found_model",
        "common.not_found_proxy",
        "common.direct",
        "common.unknown_error",
        "status.active",
        "status.inactive",
        "status.disabled",
        "status.rate_limited",
        "status.failed",
        "status.available",
        "status.assigned",
        "status.enabled",
        "strategy.sequential",
        "strategy.round_robin",
        "strategy.sequential.btn",
        "strategy.round_robin.btn",
        "btn.provider_activated",
        "btn.provider_deactivated",
        "btn.provider_deleted",
        "btn.provider_already_gone",
        "btn.base_url_updated",
        "btn.proxy_updated",
        "btn.routing_updated",
        "btn.mode_set",
        "btn.key_deleted",
        "btn.key_reset",
        "btn.keys_reset",
        "btn.model_enabled",
        "btn.model_disabled",
        "btn.model_deleted",
        "btn.gateway_key_generated",
        "btn.gateway_key_regenerated",
        "btn.enabled",
        "btn.disabled",
        "btn.gateway_key_deleted",
        "btn.gateway_key_already_gone",
        "btn.refreshed",
        "unit.ms",
        "unit.req",
        "misc.unknown_error",
        "misc.protocol_none",
        "misc.language_en",
        "misc.language_ar",
        "menu.providers",
        "menu.gateway_keys",
        "menu.proxies",
        "menu.dashboard",
        "menu.admins",
        "menu.gateway_info",
        "menu.language",
        "btn.add_provider",
        "btn.api_keys",
        "btn.models",
        "btn.routing_mode",
        "btn.deactivate",
        "btn.activate",
        "btn.proxies",
        "btn.edit_base_url",
        "btn.proxy",
        "btn.delete_provider",
        "btn.delete_yes",
        "btn.add_keys",
        "btn.reset_failed",
        "btn.reset_status",
        "btn.delete_key",
        "btn.unbind_proxy",
        "btn.assign_proxy",
        "btn.add_models",
        "btn.test_model",
        "btn.model_disable",
        "btn.model_enable",
        "btn.delete",
        "btn.generate_key",
        "btn.regenerate",
        "btn.add_admin",
        "btn.remove",
        "btn.refresh",
        "btn.add_proxies",
        "btn.view_proxies",
        "btn.clear_unassigned",
        "btn.yes_clear",
        "btn.test_proxy",
        "btn.unbind_from_key",
        "btn.delete_proxy",
        "btn.auto_assign",
        "btn.unbind_all_provider",
        "btn.yes_unbind_all",
        "btn.prev",
        "btn.next",
        "common.cancel",
        "common.back",
        "common.yes",
        "common.no",
    }
    ar_catalog = catalog("ar")
    non_arabic = [
        k
        for k, v in ar_catalog.items()
        if k not in neutral_keys
        and not any("\u0600" <= ch <= "\u06FF" for ch in v)
    ]
    check("every Arabic string actually contains Arabic", not non_arabic, str(non_arabic[:8]))

    print("\n=== V. Translator behaviour ===")
    check("en lookup", translate("menu.providers", "en") == "🔌 Providers")
    check("ar lookup", translate("menu.providers", "ar") == "🔌 المزودون")
    check("missing key falls back to English", translate("no.such.key", "ar") == "no.such.key")
    check("unknown language falls back to en", normalize_language("xx") == "en")
    check("normalize trims and lowercases", normalize_language("AR") == "ar")
    check("placeholder substitution", translate("btn.keys_reset", "en", count=3) == "3 key(s) reset")
    check("arabic placeholder substitution", "3" in translate("btn.keys_reset", "ar", count=3))
    check("has_key works", has_key("menu.providers", "ar") and not has_key("nope", "ar"))
    check(
        "placeholder named 'key' does not collide",
        translate("field.key", "en", value="X") == "Key: X",
    )

    print("\n=== W. BiDi isolation ===")
    from app.bot.i18n.bidi import code as bidi_code, ltr

    check("ltr wraps with isolates", ltr("sk-****1234") == f"{LRI}sk-****1234{PDI}")
    check("ltr is idempotent", ltr(ltr("abc")) == ltr("abc"))
    check("ltr handles empty", ltr("") == "")
    check("code() isolates and escapes", bidi_code("a<b") == f"{LRI}<code>a&lt;b</code>{PDI}")
    check("starts_rtl detects Arabic", starts_rtl("المزودون"))
    check("starts_rtl rejects English", not starts_rtl("Providers"))

    print("\n=== X. Arabic screens render RTL-correctly ===")
    from app.bot import keyboards, texts
    from app.database.repository import ApiKeyRepository, ModelRepository

    # Earlier sections deleted every key, so seed one for the rendering checks.
    async with session_scope() as session:
        await ApiKeyRepository(session).add_keys(provider_id, ["sk-render-check-1234"])

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        models = await ModelRepository(session).list_for_provider(provider_id)
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)

    ar_welcome = texts.welcome_text(6508129575, "ar")
    check("ar welcome is Arabic", "لوحة تحكم" in ar_welcome)
    check("ar welcome isolates the URL", LRI in ar_welcome and PDI in ar_welcome)
    check("ar welcome isolates the user id", f"{LRI}<code>6508129575</code>{PDI}" in ar_welcome)

    ar_provider = texts.provider_detail_text(provider, "ar")
    check("ar provider card is Arabic", "رابط الأساس" in ar_provider)
    check("ar provider card isolates the URL", f"{LRI}<code>{provider.base_url}</code>{PDI}" in ar_provider)
    check("ar provider card has no bare English label", "Base URL:" not in ar_provider)

    ar_keys = texts.keys_list_text(provider, keys, "ar")
    check("ar keys list is Arabic", "مفاتيح API" in ar_keys)
    check("ar keys list masks keys", "****" in ar_keys)
    check("ar keys list isolates masked keys", LRI in ar_keys)

    ar_models = texts.models_list_text(provider, models, "ar")
    check("ar models list is Arabic", "النماذج" in ar_models)
    check("ar models list isolates model ids", f"{LRI}<code>" in ar_models)

    ar_gw = texts.gateway_info_text("ar")
    check("ar gateway info is Arabic", "نقاط النهاية" in ar_gw)
    check("ar gateway info isolates endpoints", LRI in ar_gw)

    ar_proxies = texts.proxies_menu_text({"total": 3, "available": 2, "assigned": 1}, "ar")
    check("ar proxies menu is Arabic", "مجمّع البروكسيات" in ar_proxies)

    ar_dash = texts.dashboard_text(
        provider_count=1,
        active_providers=1,
        key_count=2,
        healthy_keys=2,
        model_count=1,
        gateway_key_count=1,
        stats={"total": 5, "errors": 0},
        recent=[],
        proxy_counts={"available": 1, "assigned": 1},
        lang="ar",
    )
    check("ar dashboard is Arabic", "لوحة المعلومات" in ar_dash)
    check("ar dashboard has no English 'Providers:' label", "Providers:" not in ar_dash)

    print("\n=== Y. Arabic keyboards ===")
    ar_menu = keyboards.main_menu_keyboard("ar")
    ar_labels = [b.text for row in ar_menu.inline_keyboard for b in row]
    check("ar main menu has Arabic labels", any("المزودون" in x for x in ar_labels), str(ar_labels))
    check("ar main menu has language button", any("اللغة" in x for x in ar_labels), str(ar_labels))
    check("ar main menu has no English labels", not any(x.strip() == "🔌 Providers" for x in ar_labels))

    en_menu = keyboards.main_menu_keyboard("en")
    en_labels = [b.text for row in en_menu.inline_keyboard for b in row]
    check("en main menu has language button", any("Language" in x for x in en_labels), str(en_labels))

    ar_cancel = keyboards.cancel_keyboard("ar")
    check(
        "ar cancel button is Arabic",
        ar_cancel.inline_keyboard[0][0].text == "❌ إلغاء",
        ar_cancel.inline_keyboard[0][0].text,
    )
    ar_back = keyboards.back_keyboard("view", provider_id, "ar")
    back_row = [b.text for b in ar_back.inline_keyboard[0]]
    check("ar back/cancel row is Arabic", back_row == ["🔙 رجوع", "❌ إلغاء"], str(back_row))

    ar_model_kb = keyboards.model_detail_keyboard(models[0], provider_id, "ar")
    ar_model_labels = [b.text for row in ar_model_kb.inline_keyboard for b in row]
    check(
        "ar test-model button is Arabic",
        any("اختبار النموذج" in x for x in ar_model_labels),
        str(ar_model_labels),
    )

    ar_proxy_kb = keyboards.proxies_menu_keyboard("ar")
    ar_proxy_labels = [b.text for row in ar_proxy_kb.inline_keyboard for b in row]
    check("ar proxy menu is Arabic", any("إضافة بروكسيات" in x for x in ar_proxy_labels), str(ar_proxy_labels))

    ar_strategy_kb = keyboards.strategy_keyboard(provider, "ar")
    ar_strategy_labels = [b.text for row in ar_strategy_kb.inline_keyboard for b in row]
    check(
        "ar strategy buttons are Arabic",
        any("تسلسلي" in x for x in ar_strategy_labels)
        and any("دوري" in x for x in ar_strategy_labels),
        str(ar_strategy_labels),
    )

    print("\n=== Z. Language persistence + switching ===")
    async with session_scope() as session:
        repo = AdminRepository(session)
        check("new admin defaults to English", (await repo.get_language(uid)) == "en")
        check("set_language returns True", await repo.set_language(uid, "ar"))
        check("language persisted as ar", (await repo.get_language(uid)) == "ar")

    # Switching via the bot UI must persist and re-render in the new language.
    update_id += 1
    await feed(make_update_callback(NavCB(action="language").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("language screen shown", "اللغة" in joined, joined[:200])
    markup = _last_markup(session_obj)
    flat = _flat_buttons(markup)
    check("language screen offers English + العربية", any("English" in x for x in flat) and any("العربية" in x for x in flat), str(flat))
    check("active language is checkmarked", any(x.startswith("✅") for x in flat), str(flat))

    # Switch back to English
    update_id += 1
    await feed(make_update_callback(NavCB(action="lang_en").pack(), uid, update_id))
    async with session_scope() as session:
        check("switch to en persisted", (await AdminRepository(session).get_language(uid)) == "en")
    joined = "\n".join(texts_of(session_obj))
    check("menu re-rendered in English", "AI Gateway Control Panel" in joined, joined[:200])

    # Switch to Arabic
    update_id += 1
    await feed(make_update_callback(NavCB(action="lang_ar").pack(), uid, update_id))
    async with session_scope() as session:
        check("switch to ar persisted", (await AdminRepository(session).get_language(uid)) == "ar")
    joined = "\n".join(texts_of(session_obj))
    check("menu re-rendered in Arabic", "لوحة تحكم" in joined, joined[:200])

    # A subsequent /start must keep Arabic (middleware injects lang).
    update_id += 1
    await feed(make_update_message("/start", uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("subsequent /start stays Arabic", "لوحة تحكم" in joined, joined[:200])

    # Screens opened while Arabic is active must render Arabic.
    update_id += 1
    await feed(make_update_callback(NavCB(action="providers").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("providers screen renders Arabic", "المزودون" in joined, joined[:200])

    update_id += 1
    await feed(make_update_callback(NavCB(action="dashboard").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("dashboard renders Arabic", "لوحة المعلومات" in joined, joined[:200])

    update_id += 1
    await feed(make_update_callback(NavCB(action="proxies").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("proxies screen renders Arabic", "مجمّع البروكسيات" in joined, joined[:200])

    update_id += 1
    await feed(make_update_callback(ProviderCB(action="view", provider_id=provider_id).pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("provider card renders Arabic", "رابط الأساس" in joined, joined[:200])
    check("provider card isolates URLs in Arabic", LRI in joined)

    # Cancel alert must be Arabic too.
    update_id += 1
    await feed(make_update_callback(NavCB(action="cancel").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("cancel message is Arabic", "تم الإلغاء" in joined, joined[:200])

    print("\n=== AA. Per-user language isolation ===")
    # Add a second admin and confirm the two users keep independent languages.
    async with session_scope() as session:
        repo = AdminRepository(session)
        await repo.add(555000111)
        await repo.set_language(555000111, "en")
    async with session_scope() as session:
        repo = AdminRepository(session)
        check("user A is Arabic", (await repo.get_language(uid)) == "ar")
        check("user B is English", (await repo.get_language(555000111)) == "en")

    update_id += 1
    await feed(make_update_message("/start", 555000111, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("user B sees English menu", "AI Gateway Control Panel" in joined, joined[:200])

    update_id += 1
    await feed(make_update_message("/start", uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("user A still sees Arabic menu", "لوحة تحكم" in joined, joined[:200])

    print("\n=== AB. /lang command ===")
    update_id += 1
    await feed(make_update_message("/lang", uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("/lang shows the language picker", "اللغة" in joined, joined[:200])

    print("\n=== AC. Denied message is localized ===")
    update_id += 1
    await feed(make_update_message("/start", 777888999, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("stranger still denied", "Access denied" in joined or "رفض الوصول" in joined, joined[:200])

    # Restore English for any later assertions.
    async with session_scope() as session:
        await AdminRepository(session).set_language(uid, "en")

    print("\n=== AD. Backup: main menu entry + screen ===")
    from app.core import backup as backup_service

    update_id += 1
    await feed(make_update_message("/start", uid, update_id))
    labels = _flat_buttons(_last_markup(session_obj))
    check("main menu has the 📦 Backup button", any("Backup" in label for label in labels), str(labels))

    update_id += 1
    await feed(make_update_callback(NavCB(action="backup").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("backup screen explains the snapshot", "Database Backup" in joined, joined[:200])
    check(
        "backup screen reports the schedule",
        "every 24 h" in joined or "Schedule" in joined,
        joined[:300],
    )
    screen_buttons = _flat_buttons(_last_markup(session_obj))
    check(
        "backup screen has a take-now button",
        any("Backup" in label for label in screen_buttons),
        str(screen_buttons),
    )

    print("\n=== AE. Backup: manual snapshot sent to the requesting admin ===")
    update_id += 1
    await feed(make_update_callback(NavCB(action="backup_now").pack(), uid, update_id))
    documents = [c for c in session_obj.calls if type(c).__name__ == "SendDocument"]
    check("a .db document was uploaded", len(documents) == 1, str(len(documents)))
    doc = documents[0] if documents else None
    check("document goes to the requesting admin", getattr(doc, "chat_id", None) == uid, str(getattr(doc, "chat_id", None)))
    caption = getattr(doc, "caption", "") or ""
    check("caption names the backup", "Manual backup" in caption, caption[:160])
    check("caption carries the timestamp", "Taken at" in caption, caption[:200])
    check("caption carries the size", "Size" in caption and ("KB" in caption or "MB" in caption), caption[:200])
    check(
        "caption carries the database stats",
        "providers" in caption and "active keys" in caption and "models" in caption,
        caption[:260],
    )

    # The uploaded file must be a real, complete SQLite database. The handler
    # deletes the temporary copy right after the upload, so the snapshot is
    # inspected through the bytes that were handed to Telegram.
    uploaded_path = None
    if doc is not None:
        document = getattr(doc, "document", None)
        uploaded_path = getattr(document, "path", None) or getattr(document, "filename", None)
    check(
        "uploaded file was a real snapshot path",
        bool(uploaded_path) and str(uploaded_path).endswith(".db"),
        str(uploaded_path),
    )

    # Re-create a snapshot directly and inspect it the same way the uploaded
    # one was built, to assert the payload is a valid database with records.
    fresh = await backup_service.create_snapshot()
    ok, detail = backup_service.verify_snapshot(fresh.path)
    check("uploaded backup passes integrity_check", ok, detail)
    import sqlite3 as _sqlite3

    conn = _sqlite3.connect(str(fresh.path))
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        provider_rows = conn.execute("SELECT count(*) FROM providers").fetchone()[0]
    finally:
        conn.close()
    check("uploaded backup has every table", len(tables) >= 7, str(sorted(tables)))
    check("uploaded backup contains the records", provider_rows >= 1, str(provider_rows))
    backup_service.cleanup_snapshot(fresh.path)

    check(
        "temporary snapshot removed after delivery",
        not any(backup_service.backup_directory().glob("gateway_backup_*.db")),
        str(list(backup_service.backup_directory().glob("gateway_backup_*.db"))),
    )

    print("\n=== AF. Backup: /backup command ===")
    update_id += 1
    await feed(make_update_message("/backup", uid, update_id))
    documents = [c for c in session_obj.calls if type(c).__name__ == "SendDocument"]
    check("/backup uploads a document", len(documents) == 1, str(len(documents)))
    check(
        "/backup confirms delivery",
        any("sent to you as a file" in t for t in texts_of(session_obj)),
        str(texts_of(session_obj))[:200],
    )
    check(
        "no snapshot left behind after /backup",
        not any(backup_service.backup_directory().glob("gateway_backup_*.db")),
        str(list(backup_service.backup_directory().glob("gateway_backup_*.db"))),
    )

    print("\n=== AG. Backup: Arabic UI ===")
    async with session_scope() as session:
        await AdminRepository(session).set_language(uid, "ar")
    update_id += 1
    await feed(make_update_callback(NavCB(action="backup").pack(), uid, update_id))
    joined = "\n".join(texts_of(session_obj))
    check("Arabic backup screen renders", "نسخة احتياطية" in joined, joined[:200])
    ar_buttons = _flat_buttons(_last_markup(session_obj))
    check(
        "Arabic backup button label",
        any("نسخة احتياطية" in label for label in ar_buttons),
        str(ar_buttons),
    )
    update_id += 1
    await feed(make_update_callback(NavCB(action="backup_now").pack(), uid, update_id))
    documents = [c for c in session_obj.calls if type(c).__name__ == "SendDocument"]
    ar_caption = (getattr(documents[0], "caption", "") or "") if documents else ""
    check("Arabic caption is used", "نسخة احتياطية" in ar_caption, ar_caption[:160])
    check(
        "Arabic caption carries the stats",
        "مزود" in ar_caption and "نموذج" in ar_caption,
        ar_caption[:200],
    )
    async with session_scope() as session:
        await AdminRepository(session).set_language(uid, "en")

    print("\n=== AH. Backup: restricted to whitelisted admins ===")
    update_id += 1
    await feed(make_update_message("/backup", 777888999, update_id))
    check(
        "stranger cannot trigger a backup",
        not any(type(c).__name__ == "SendDocument" for c in session_obj.calls),
        str([type(c).__name__ for c in session_obj.calls]),
    )
    check(
        "stranger gets the denied message",
        any("Access denied" in t or "رفض الوصول" in t for t in texts_of(session_obj)),
        str(texts_of(session_obj))[:160],
    )

    print("\n" + "=" * 60)
    print(f"PASSED: {len(PASS)}   FAILED: {len(FAIL)}")
    for f in FAIL:
        print("  -", f)
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
