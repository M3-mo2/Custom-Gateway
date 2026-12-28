"""RTL/BiDi audit: every Arabic screen must satisfy the two formatting rules.

Rule 1 — Line-start anchoring: a line must begin with an Arabic word, or with
an emoji/bullet immediately followed by one, so Telegram sets the paragraph
base direction to RTL.

Rule 2 — Isolation: any line whose first strong character is Latin (a URL, a
model ID, a code block) must have its LTR value wrapped in ``\\u2066 … \\u2069``
isolates, so colons, slashes and parentheses never reorder.

Run:  python scripts/rtl_audit.py
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["DATABASE_PATH"] = str(Path(tempfile.mkdtemp(prefix="aigw-rtl-")) / "rtl.db")
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["INITIAL_ADMIN_ID"] = "6508129575"

from app.bot import texts  # noqa: E402
from app.core.backup import DatabaseStats  # noqa: E402
from app.core.tester import TestResult  # noqa: E402
from app.core.utils import parse_proxy_line  # noqa: E402
from app.database.repository import (  # noqa: E402
    AdminRepository,
    ApiKeyRepository,
    GatewayKeyRepository,
    ModelRepository,
    ProviderRepository,
    ProxyRepository,
)
from app.database.session import init_database, session_scope  # noqa: E402

LRI, PDI = "\u2066", "\u2069"
TAG = re.compile(r"<[^>]+>")
ARABIC = lambda ch: "\u0600" <= ch <= "\u06FF"  # noqa: E731


def first_strong(line: str) -> str | None:
    """First strong-directional character after stripping markup and isolates."""
    visible = TAG.sub("", line).replace(LRI, "").replace(PDI, "")
    for char in visible:
        if ARABIC(char):
            return char
        if char.isalpha():
            return char
    return None


def audit(body: str) -> list[str]:
    """Return the lines that violate the RTL rules."""
    bad: list[str] = []
    depth = 0  # how many isolates are currently open
    for line in body.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        ch = first_strong(stripped)
        ltr_lead = ch is not None and not ARABIC(ch)
        # A line is acceptable when it is inside an open isolate, opens one,
        # or carries a complete isolate on the same line.
        isolated = depth > 0 or stripped.startswith(LRI) or (LRI in stripped and PDI in stripped)
        if ltr_lead and not isolated:
            bad.append(stripped[:70])
        depth += stripped.count(LRI) - stripped.count(PDI)
        depth = max(depth, 0)
    return bad


async def main() -> int:
    await init_database()

    async with session_scope() as session:
        provider = await ProviderRepository(session).create(
            name="مزود تجريبي", base_url="https://api.openai.com"
        )
        provider_id = provider.id
    async with session_scope() as session:
        await ApiKeyRepository(session).add_keys(
            provider_id, ["sk-aaaaaaaaaaaaaaaa1111", "sk-bbbbbbbbbbbbbbbb2222"]
        )
        await ModelRepository(session).add_models(provider_id, ["gpt-4o", "deepseek-chat"])
        await ProxyRepository(session).add_proxies(
            [parse_proxy_line("45.38.107.97:6014:u:p")]
        )
        await GatewayKeyRepository(session).create()
        await AdminRepository(session).ensure_super_admin(6508129575)

    async with session_scope() as session:
        provider = await ProviderRepository(session).get(provider_id)
        keys = await ApiKeyRepository(session).list_for_provider(provider_id)
        models = await ModelRepository(session).list_for_provider(provider_id)
        gateway_keys = await GatewayKeyRepository(session).list_all()
        proxies = await ProxyRepository(session).list_all()
        admins = await AdminRepository(session).list_all()
        counts = await ProxyRepository(session).counts()

    screens = {
        "welcome": texts.welcome_text(6508129575, "ar"),
        "help": texts.help_text("ar"),
        "cancelled": texts.cancelled_text("ar"),
        "language_menu": texts.language_menu_text("ar", "ar"),
        "denied": texts.denied_text(999, "ar"),
        "providers_list": texts.providers_list_text([provider], "ar"),
        "providers_empty": texts.providers_list_text([], "ar"),
        "provider_detail": texts.provider_detail_text(provider, "ar"),
        "provider_created": texts.provider_created_text(provider, "ar"),
        "keys_list": texts.keys_list_text(provider, keys, "ar"),
        "keys_empty": texts.keys_list_text(provider, [], "ar"),
        "key_detail": texts.key_detail_text(keys[0], provider, None, "ar"),
        "keys_added": texts.keys_added_text(2, 1, provider, "ar"),
        "models_list": texts.models_list_text(provider, models, "ar"),
        "models_empty": texts.models_list_text(provider, [], "ar"),
        "model_detail": texts.model_detail_text(models[0], provider, "ar"),
        "models_added": texts.models_added_text(2, 0, provider, "ar"),
        "test_result_ok": texts.test_result_text(
            TestResult(
                ok=True,
                model_id="gpt-4o",
                provider_name="مزود",
                status_code=200,
                latency_ms=120,
                key_used="sk-****1111",
                response_text="OK",
            ),
            "ar",
        ),
        "test_result_fail": texts.test_result_text(
            TestResult(
                ok=False,
                model_id="gpt-4o",
                provider_name="مزود",
                status_code=401,
                latency_ms=12,
                key_used="—",
                response_text="",
                error="bad key",
            ),
            "ar",
        ),
        "gateway_keys": texts.gateway_keys_text(gateway_keys, "ar"),
        "gateway_keys_empty": texts.gateway_keys_text([], "ar"),
        "gateway_key_detail": texts.gateway_key_detail_text(gateway_keys[0], "ar"),
        "gateway_key_created": texts.gateway_key_created_text(gateway_keys[0], "ar"),
        "admins": texts.admins_text(admins, "ar"),
        "dashboard": texts.dashboard_text(
            provider_count=1,
            active_providers=1,
            key_count=2,
            healthy_keys=2,
            model_count=2,
            gateway_key_count=1,
            stats={"total": 5, "errors": 0},
            recent=[],
            proxy_counts=counts,
            lang="ar",
        ),
        "gateway_info": texts.gateway_info_text("ar"),
        "proxies_menu": texts.proxies_menu_text(counts, "ar"),
        "proxies_list": texts.proxies_list_text(proxies, 0, 1, 1, {}, "ar"),
        "proxies_list_empty": texts.proxies_list_text([], 0, 1, 0, {}, "ar"),
        "proxy_detail": texts.proxy_detail_text(proxies[0], None, None, "ar"),
        "proxy_add_prompt": texts.proxy_add_prompt("http", "ar"),
        "proxy_import": texts.proxy_import_result_text(2, 1, 1, ["bad line"], "ar"),
        "proxy_clear_confirm": texts.proxy_clear_confirm_text(counts, "ar"),
        "proxy_test_result": texts.proxy_test_result_text(
            proxies[0], True, 88, "HTTP 200", "ar"
        ),
        "provider_proxy_menu": texts.provider_proxy_menu_text(
            provider, {"keys_total": 2, "keys_bound": 1}, counts, "ar"
        ),
        "auto_assign": texts.auto_assign_result_text(
            provider,
            {"bound": 1, "keys_without_proxy": 1, "available_left": 0},
            "ar",
        ),
        "unbind_confirm": texts.provider_unbind_confirm_text(provider, 2, "ar"),
        "unbind_result": texts.provider_unbind_result_text(provider, 2, "ar"),
        "backup_menu": texts.backup_menu_text("ar"),
        "backup_caption": texts.backup_caption_text(
            created_at=datetime.now(timezone.utc),
            size_text="112.0 KB",
            stats=DatabaseStats(
                providers=1,
                active_keys=2,
                models=2,
                proxies=1,
                gateway_keys=1,
                admins=1,
            ),
            manual=True,
            lang="ar",
        ),
        "backup_caption_scheduled": texts.backup_caption_text(
            created_at=datetime.now(timezone.utc),
            size_text="1.24 MB",
            stats=DatabaseStats(),
            manual=False,
            lang="ar",
        ),
        "backup_failed": texts.backup_failed_text("disk full", "ar"),
    }

    failures = {name: audit(body) for name, body in screens.items() if audit(body)}

    print(f"Arabic screens audited: {len(screens)}")
    if failures:
        print(f"\n❌ {len(failures)} screen(s) violate the RTL rules:")
        for name, lines in failures.items():
            for line in lines:
                print(f"  [{name}] {line}")
        return 1

    print("✅ every Arabic screen starts RTL and isolates its LTR values")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
