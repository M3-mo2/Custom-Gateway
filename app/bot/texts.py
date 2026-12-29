"""Message renderers for every bot screen (HTML parse mode, bilingual).

Every renderer takes ``lang`` and builds its output from the i18n catalog.
Dynamic Latin values (URLs, masked keys, ``IP:PORT``, model IDs, numbers with
units) are wrapped with :func:`app.bot.i18n.bidi.ltr` so Arabic messages keep a
correct right-to-left layout.
"""

from __future__ import annotations

from datetime import datetime

from app.bot.i18n import (
    bold,
    code,
    endpoint,
    escape as _esc,
    ltr,
    t,
    unit,
)
from app.config import settings
from app.core.tester import TestResult
from app.core.utils import humanize_seconds, mask_key
from app.database.models import (
    AdminUser,
    ApiKey,
    GatewayKey,
    KeyStatus,
    Model,
    Provider,
    Proxy,
    RequestLog,
    RoutingStrategy,
    utcnow,
)

#: Kept for backwards compatibility with callers that concatenate it.
SEPARATOR = "━━━━━━━━━━━━━━━━━━━━"


def _sep(lang: str) -> str:
    return t("common.separator", lang)


def _fmt_dt(value: datetime | None, lang: str = "en") -> str:
    """Render a timestamp as an isolated LTR value."""
    if value is None:
        return t("common.none", lang)
    return ltr(value.strftime("%Y-%m-%d %H:%M UTC"))


def status_badge(status: KeyStatus | str, lang: str = "en") -> str:
    """Localized key-health badge."""
    value = status.value if isinstance(status, KeyStatus) else str(status)
    key = {
        KeyStatus.ACTIVE.value: "status.active",
        KeyStatus.RATE_LIMITED.value: "status.rate_limited",
        KeyStatus.FAILED.value: "status.failed",
    }.get(value, "status.active")
    return t(key, lang)


def strategy_label(strategy, lang: str = "en") -> str:
    """Localized routing-strategy name."""
    value = getattr(strategy, "value", str(strategy))
    key = {
        RoutingStrategy.SEQUENTIAL.value: "strategy.sequential",
        RoutingStrategy.ROUND_ROBIN.value: "strategy.round_robin",
    }.get(value, "strategy.sequential")
    return t(key, lang)


# ── home ──────────────────────────────────────────────────────
def welcome_text(telegram_id: int, lang: str = "en") -> str:
    return "\n".join(
        [
            t("menu.welcome_title", lang),
            _sep(lang),
            t("menu.welcome_body", lang),
            "",
            t("menu.gateway_url", lang, url=code(settings.gateway_public_url)),
            t("menu.your_id", lang, id=code(telegram_id)),
            "",
            t("menu.pick_option", lang),
        ]
    )


def help_text(lang: str = "en") -> str:
    example_url = code("https://api.openai.com")
    curl_block = (
        f"curl {settings.gateway_public_url}/v1/chat/completions \\\n"
        "  -H 'Authorization: Bearer sk-gw-…' \\\n"
        "  -H 'Content-Type: application/json' \\\n"
        '  -d \'{"model":"gpt-4o","messages":[{"role":"user","content":"hi"}]}\''
    )
    # The whole block is one <code> element; wrapping it in a single LTR
    # isolate keeps every continuation line left-aligned inside an RTL message.
    return "\n".join(
        [
            t("help.title", lang),
            _sep(lang),
            t("help.step1", lang, example=example_url),
            t("help.step2", lang),
            t("help.step3", lang),
            t("help.step4", lang, m1=code("gpt-4o"), m2=code("deepseek-chat")),
            t("help.step5", lang),
            t("help.step6", lang, auth=code("Authorization: Bearer …")),
            "",
            _sep(lang),
            t("help.client_example", lang),
            code(curl_block),
        ]
    )


def cancelled_text(lang: str = "en") -> str:
    return t("common.cancelled", lang)


def language_menu_text(current: str, lang: str = "en") -> str:
    """Language selection screen body."""
    return "\n".join(
        [
            t("menu.language_title", lang),
            _sep(lang),
            t("menu.language_body", lang),
            "",
            t("field.current_language", lang, value=t(f"misc.language_{current}", lang)),
        ]
    )


def denied_text(telegram_id: int, lang: str = "en") -> str:
    """Reply sent to a Telegram user who is not on the whitelist."""
    return t("text.admin_denied", lang, id=code(telegram_id))


# ── providers ─────────────────────────────────────────────────
def providers_list_text(providers: list[Provider], lang: str = "en") -> str:
    if not providers:
        return t("title.providers_empty", lang, sep=_sep(lang))
    lines = [t("title.providers", lang), _sep(lang)]
    for provider in providers:
        dot = "🟢" if provider.is_active else "🔴"
        healthy = sum(1 for k in provider.keys if k.status == KeyStatus.ACTIVE)
        lines.append(
            f"{dot} {bold(provider.name)}\n"
            + t("text.provider_line", lang, url=code(provider.base_url))
            + "\n"
            + t(
                "text.provider_line2",
                lang,
                healthy=healthy,
                total=len(provider.keys),
                models=len(provider.models),
                strategy=strategy_label(provider.strategy, lang),
            )
        )
    lines.append(_sep(lang))
    lines.append(t("title.providers_hint", lang))
    return "\n".join(lines)


def provider_detail_text(provider: Provider, lang: str = "en") -> str:
    active_keys = [k for k in provider.keys if k.status == KeyStatus.ACTIVE]
    rate_limited = [k for k in provider.keys if k.status == KeyStatus.RATE_LIMITED]
    failed = [k for k in provider.keys if k.status == KeyStatus.FAILED]
    active_models = [m for m in provider.models if m.is_active]
    keys_with_proxy = sum(1 for k in provider.keys if k.proxy_id is not None)

    status_key = "status.active" if provider.is_active else "status.inactive"
    proxy_value = (
        code(provider.proxy_url) if provider.proxy_url else t("common.direct", lang)
    )

    lines = [
        f"🔌 {bold(provider.name)}",
        _sep(lang),
        t("field.status", lang, value=t(status_key, lang)),
        t("field.base_url", lang, value=code(provider.base_url)),
        t("field.api_path", lang, value=code(provider.api_path)),
        t("field.proxy", lang, value=proxy_value),
        t("field.routing", lang, value=bold(strategy_label(provider.strategy, lang))),
        _sep(lang),
        t(
            "field.keys",
            lang,
            total=len(provider.keys),
            active=len(active_keys),
            limited=len(rate_limited),
            failed=len(failed),
        ),
        t(
            "field.proxies_coverage",
            lang,
            bound=keys_with_proxy,
            total=len(provider.keys),
        ),
        t(
            "field.models",
            lang,
            active=len(active_models),
            total=len(provider.models),
        ),
        t("field.created", lang, value=_fmt_dt(provider.created_at, lang)),
    ]
    if provider.strategy.value == RoutingStrategy.ROUND_ROBIN.value:
        lines.append(t("field.rr_cursor", lang, value=ltr(provider.rr_cursor)))
    return "\n".join(lines)


def provider_created_text(provider: Provider, lang: str = "en") -> str:
    return "\n".join(
        [
            t("title.provider_created", lang),
            _sep(lang),
            t("field.name", lang, value=bold(provider.name)),
            t("field.base_url", lang, value=code(provider.base_url)),
            "",
            t("title.provider_created_next", lang),
        ]
    )


# ── keys ──────────────────────────────────────────────────────
def keys_list_text(provider: Provider, keys: list[ApiKey], lang: str = "en") -> str:
    if not keys:
        return t(
            "title.keys_empty", lang, provider=_esc(provider.name), sep=_sep(lang)
        )
    lines = [
        t("title.keys", lang, provider=_esc(provider.name)),
        _sep(lang),
        t("field.routing", lang, value=bold(strategy_label(provider.strategy, lang))),
        "",
    ]
    for index, key in enumerate(keys, start=1):
        entry = (
            f"{ltr(index)}. {status_badge(key.status, lang)} · "
            f"{code(mask_key(key.key_value))}\n"
            + t("text.key_success_errors", lang, ok=key.success_count, err=key.error_count)
        )
        if key.cooldown_until and key.cooldown_until > utcnow():
            remaining = humanize_seconds((key.cooldown_until - utcnow()).total_seconds())
            entry += t("text.key_cooldown_suffix", lang, value=ltr(remaining))
        lines.append(entry)
    lines.append("")
    lines.append(t("title.keys_hint", lang))
    return "\n".join(lines)


def key_detail_text(
    key: ApiKey, provider: Provider, proxy: Proxy | None = None, lang: str = "en"
) -> str:
    lines = [
        t("title.key_detail", lang, key=code(mask_key(key.key_value))),
        _sep(lang),
        t("field.provider", lang, value=bold(provider.name)),
        t("field.status", lang, value=status_badge(key.status, lang)),
        t("field.label", lang, value=_esc(key.label) if key.label else t("common.none", lang)),
    ]
    if proxy is not None:
        lines.append(
            t(
                "field.proxy",
                lang,
                value=(
                    f"{code(endpoint(proxy.host, proxy.port))} "
                    f"({_esc(proxy.protocol)}) — {t('text.proxy_sticky', lang)}"
                ),
            )
        )
    elif key.proxy_url:
        lines.append(
            t(
                "field.proxy",
                lang,
                value=f"{code(key.proxy_url)} {t('text.proxy_inline_override', lang)}",
            )
        )
    else:
        lines.append(t("field.proxy", lang, value=t("text.proxy_none_direct", lang)))
    lines.extend(
        [
            _sep(lang),
            t("field.successes", lang, value=key.success_count),
            t("field.errors", lang, value=key.error_count),
            t("field.consecutive_failures", lang, value=key.consecutive_failures),
            t("field.last_used", lang, value=_fmt_dt(key.last_used_at, lang)),
        ]
    )
    if key.cooldown_until and key.cooldown_until > utcnow():
        remaining = humanize_seconds((key.cooldown_until - utcnow()).total_seconds())
        lines.append(t("field.cooldown", lang, value=ltr(remaining)))
    if key.last_error:
        lines.append(t("field.last_error", lang, value=code(key.last_error[:300])))
        if key.last_error_code:
            lines.append("   " + t("misc.http", lang, code=ltr(key.last_error_code)))
    lines.append(t("field.added", lang, value=_fmt_dt(key.created_at, lang)))
    return "\n".join(lines)


def keys_added_text(
    added: int, skipped: int, provider: Provider, lang: str = "en"
) -> str:
    lines = [
        t("title.keys_processed", lang),
        _sep(lang),
        t("field.provider", lang, value=bold(provider.name)),
        t("field.added_count", lang, value=bold(added)),
    ]
    if skipped:
        lines.append(t("field.duplicates_skipped", lang, value=bold(skipped)))
    return "\n".join(lines)


# ── models ────────────────────────────────────────────────────
def models_list_text(provider: Provider, models: list[Model], lang: str = "en") -> str:
    if not models:
        return t(
            "title.models_empty", lang, provider=_esc(provider.name), sep=_sep(lang)
        )
    lines = [t("title.models", lang, provider=_esc(provider.name)), _sep(lang)]
    for model in models:
        dot = "🟢" if model.is_active else "🔴"
        extra = ""
        if model.last_test_ok is True:
            extra = f" · 🧪 {unit(model.last_test_latency_ms, 'ms' if lang == 'en' else 'مللي ثانية')}"
        elif model.last_test_ok is False:
            extra = t("text.test_failed_mark", lang)
        lines.append(
            f"{dot} {code(model.model_id)}\n"
            + t(
                "text.model_counters",
                lang,
                req=model.request_count,
                err=model.error_count,
                extra=extra,
            )
        )
    lines.append("")
    lines.append(t("title.models_hint", lang))
    return "\n".join(lines)


def model_detail_text(model: Model, provider: Provider, lang: str = "en") -> str:
    status_key = "status.active" if model.is_active else "status.disabled"
    lines = [
        f"🧠 {bold(ltr(model.model_id))}",
        _sep(lang),
        t("field.provider", lang, value=bold(provider.name)),
        t("field.status", lang, value=t(status_key, lang)),
        t(
            "field.upstream_model",
            lang,
            value=code(model.upstream_model_id or model.model_id),
        ),
        _sep(lang),
        t("field.requests", lang, value=model.request_count),
        t("field.errors", lang, value=model.error_count),
    ]
    if model.last_tested_at:
        verdict = t(
            "text.test_verdict_ok" if model.last_test_ok else "text.test_verdict_failed",
            lang,
        )
        lines.append(
            t(
                "field.last_test",
                lang,
                value=(
                    f"{verdict} · "
                    f"{unit(model.last_test_latency_ms, 'ms' if lang == 'en' else 'مللي ثانية')} · "
                    f"{_fmt_dt(model.last_tested_at, lang)}"
                ),
            )
        )
    else:
        lines.append(t("field.last_test_never", lang))
    lines.append(t("field.created", lang, value=_fmt_dt(model.created_at, lang)))
    return "\n".join(lines)


def models_added_text(
    added: int, skipped: int, provider: Provider, lang: str = "en"
) -> str:
    lines = [
        t("title.models_processed", lang),
        _sep(lang),
        t("field.provider", lang, value=bold(provider.name)),
        t("field.added_count", lang, value=bold(added)),
    ]
    if skipped:
        lines.append(t("field.duplicates_skipped", lang, value=bold(skipped)))
    return "\n".join(lines)


_FAILURE_CAUSE_I18N = {
    "api_key": "cause.api_key",
    "proxy": "cause.proxy",
    "missing_keys": "cause.missing_keys",
}


def test_result_text(result: TestResult, lang: str = "en") -> str:
    """Render the output of the live model tester."""
    header = t("title.test_ok" if result.ok else "title.test_failed", lang)
    lines = [
        header,
        _sep(lang),
        t("field.model", lang, value=code(result.model_id)),
        t("field.provider", lang, value=bold(result.provider_name)),
        t(
            "field.http_status",
            lang,
            value=bold(ltr(result.status_code) if result.status_code else t("common.none", lang)),
        ),
        t("field.key_used", lang, value=code(result.key_used)),
        t(
            "field.latency",
            lang,
            value=bold(unit(result.latency_ms, "ms" if lang == "en" else "مللي ثانية")),
        ),
        _sep(lang),
    ]
    if result.ok:
        lines.append(t("field.response", lang, value=code(result.response_text)))
    else:
        if result.failure_cause:
            cause_key = _FAILURE_CAUSE_I18N.get(result.failure_cause)
            cause_label = (
                t(cause_key, lang) if cause_key else code(result.failure_cause)
            )
            lines.append(t("field.cause", lang, value=bold(cause_label)))
            if result.failure_cause == "proxy":
                lines.append(t("text.proxy_failure_hint", lang))
            details = result.failure_details or (
                [result.error] if result.error else []
            )
            for detail in details:
                lines.append(
                    t("field.failure_detail", lang, value=code(detail))
                )
            if result.cooldown_seconds is not None:
                lines.append(
                    t(
                        "field.cooldown",
                        lang,
                        value=bold(ltr(humanize_seconds(result.cooldown_seconds))),
                    )
                )
                lines.append(t("text.key_recovery_hint", lang))
        lines.append(
            t(
                "field.error",
                lang,
                value=code(result.error or t("common.unknown_error", lang)),
            )
        )
    return "\n".join(lines)


def proxy_picker_text(
    provider: Provider,
    key: ApiKey,
    current_proxy: Proxy | None,
    *,
    healthy_total: int,
    skipped: int,
    page: int,
    total_pages: int,
    lang: str = "en",
) -> str:
    """Candidate proxy picker shown after a proxy-caused model failure."""
    lines = [
        t("title.proxy_picker", lang),
        _sep(lang),
        t("field.provider", lang, value=bold(provider.name)),
        t("field.key", lang, value=code(mask_key(key.key_value))),
    ]
    if current_proxy is not None:
        lines.append(
            t(
                "field.current_proxy",
                lang,
                value=code(f"#{current_proxy.id} {current_proxy.host}:{current_proxy.port}"),
            )
        )
    lines.extend(
        [
            t("field.healthy_candidates", lang, value=bold(healthy_total)),
        ]
    )
    if skipped:
        lines.append(t("field.skipped_proxies", lang, value=bold(skipped)))
    if total_pages > 1:
        lines.append(
            t(
                "field.page_info",
                lang,
                page=ltr(page + 1),
                pages=ltr(total_pages),
                total=ltr(healthy_total),
            )
        )
    lines.extend([_sep(lang)])
    if healthy_total == 0:
        lines.append(t("text.proxy_picker_empty", lang))
    else:
        lines.append(t("text.proxy_picker_hint", lang))
    return "\n".join(lines)


def proxy_verify_running_text(
    proxy: Proxy, key: ApiKey, provider: Provider, lang: str = "en"
) -> str:
    """Progress card while a candidate proxy is verified before binding."""
    return "\n".join(
        [
            t("title.proxy_verifying", lang),
            _sep(lang),
            t(
                "field.proxy",
                lang,
                value=code(f"#{proxy.id} {proxy.host}:{proxy.port}"),
            ),
            t("field.provider", lang, value=bold(provider.name)),
            t("field.key", lang, value=code(mask_key(key.key_value))),
            _sep(lang),
            t("text.proxy_verify_running", lang),
        ]
    )


def proxy_verify_failed_text(
    proxy: Proxy,
    key: ApiKey,
    provider: Provider,
    *,
    stage: str,
    detail: str,
    lang: str = "en",
) -> str:
    """A candidate proxy failed verification and was not bound."""
    stage_key = (
        "text.proxy_verify_stage_tunnel"
        if stage == "tunnel"
        else "text.proxy_verify_stage_provider"
    )
    return "\n".join(
        [
            t("title.proxy_verify_failed", lang),
            _sep(lang),
            t(
                "field.proxy",
                lang,
                value=code(f"#{proxy.id} {proxy.host}:{proxy.port}"),
            ),
            t("field.provider", lang, value=bold(provider.name)),
            t("field.key", lang, value=code(mask_key(key.key_value))),
            t("field.stage", lang, value=bold(t(stage_key, lang))),
            _sep(lang),
            t("field.detail", lang, value=code(detail)),
        ]
    )


# ── gateway keys ──────────────────────────────────────────────
def gateway_keys_text(keys: list[GatewayKey], lang: str = "en") -> str:
    if not keys:
        return t("title.gateway_keys_empty", lang, sep=_sep(lang))
    lines = [
        t("title.gateway_keys", lang),
        _sep(lang),
        t("field.base_url", lang, value=code(settings.gateway_public_url)),
        "",
    ]
    for key in keys:
        dot = "🟢" if key.is_active else "🔴"
        lines.append(
            f"{dot} {code(mask_key(key.key_value))}\n"
            + t(
                "text.gateway_key_counters",
                lang,
                req=key.request_count,
                err=key.error_count,
                used=_fmt_dt(key.last_used_at, lang),
            )
        )
    lines.append("")
    lines.append(t("title.gateway_keys_hint", lang))
    return "\n".join(lines)


def gateway_key_detail_text(key: GatewayKey, lang: str = "en") -> str:
    status_key = "status.active" if key.is_active else "status.disabled"
    return "\n".join(
        [
            t("title.gateway_key_detail", lang, id=ltr(key.id)),
            _sep(lang),
            t("field.status", lang, value=t(status_key, lang)),
            t("field.key", lang, value=code(key.key_value)),
            t("field.label", lang, value=_esc(key.label) if key.label else t("common.none", lang)),
            _sep(lang),
            t("field.requests", lang, value=key.request_count),
            t("field.errors", lang, value=key.error_count),
            t("field.last_used", lang, value=_fmt_dt(key.last_used_at, lang)),
            t("field.created", lang, value=_fmt_dt(key.created_at, lang)),
            "",
            t("field.use_as", lang, value=code(f"Authorization: Bearer {key.key_value}")),
        ]
    )


def gateway_key_created_text(key: GatewayKey, lang: str = "en") -> str:
    return "\n".join(
        [
            t("title.gateway_key_created", lang),
            _sep(lang),
            code(key.key_value),
            "",
            t("field.base_url", lang, value=code(settings.gateway_public_url)),
            "",
            t("title.gateway_key_copy_now", lang),
        ]
    )


# ── admins ────────────────────────────────────────────────────
def admins_text(admins: list[AdminUser], lang: str = "en") -> str:
    lines = [
        t("title.admins", lang),
        _sep(lang),
        t("field.authorized_users", lang, value=bold(len(admins))),
        "",
    ]
    for admin in admins:
        role = t(
            "text.role_super_admin" if admin.is_super else "text.role_admin", lang
        )
        lines.append(
            f"{role} · {code(admin.telegram_id)}"
            + (f" · {_esc(admin.note)}" if admin.note else "")
        )
    lines.append("")
    lines.append(t("title.admins_hint", lang))
    return "\n".join(lines)


# ── dashboard ─────────────────────────────────────────────────
def dashboard_text(
    *,
    provider_count: int,
    active_providers: int,
    key_count: int,
    healthy_keys: int,
    model_count: int,
    gateway_key_count: int,
    stats: dict[str, int],
    recent: list[RequestLog],
    proxy_counts: dict[str, int] | None = None,
    lang: str = "en",
) -> str:
    proxy_counts = proxy_counts or {}
    lines = [
        t("title.dashboard", lang),
        _sep(lang),
        t(
            "field.providers_active",
            lang,
            active=active_providers,
            total=provider_count,
        ),
        t("field.keys_healthy", lang, healthy=healthy_keys, total=key_count),
        t(
            "field.proxies_summary",
            lang,
            available=proxy_counts.get("available", 0),
            assigned=proxy_counts.get("assigned", 0),
        ),
        t("field.models_active", lang, value=model_count),
        t("field.gateway_keys_count", lang, value=gateway_key_count),
        _sep(lang),
        t("field.requests_served", lang, value=stats.get("total", 0)),
        t("field.failed_requests_total", lang, value=stats.get("errors", 0)),
    ]
    if recent:
        lines.append(_sep(lang))
        lines.append(t("title.dashboard_recent", lang))
        for log in recent[:5]:
            mark = "✅" if not log.error else "❌"
            stream_mark = "⚡" if log.stream else "📝"
            lines.append(
                t(
                    "text.recent_request_line",
                    lang,
                    mark=mark,
                    stream=stream_mark,
                    model=code(log.model_id or "—"),
                    status=ltr(log.status_code if log.status_code else "—"),
                    latency=unit(log.latency_ms or 0, "ms" if lang == "en" else "مللي ثانية"),
                )
            )
    return "\n".join(lines)


def gateway_info_text(lang: str = "en") -> str:
    return "\n".join(
        [
            t("title.gateway_info", lang),
            _sep(lang),
            t("field.base_url", lang, value=code(settings.gateway_public_url)),
            "",
            t("text.gateway_endpoints", lang),
            t(
                "text.gateway_endpoint_chat",
                lang,
                ep=code("POST /v1/chat/completions"),
            ),
            t("text.gateway_endpoint_models", lang, ep=code("GET /v1/models")),
            t("text.gateway_endpoint_health", lang, ep=code("GET /health")),
            "",
            t("text.gateway_auth", lang),
            code("Authorization: Bearer <gateway-key>"),
            "",
            t("text.gateway_streaming", lang),
            t("text.gateway_streaming_body", lang, code=code('"stream": true')),
            "",
            t("text.gateway_failover", lang),
            t(
                "text.gateway_failover_body",
                lang,
                attempts=ltr(settings.max_retry_attempts),
            ),
        ]
    )


# ── global proxy pool ─────────────────────────────────────────
def proxies_menu_text(counts: dict[str, int], lang: str = "en") -> str:
    """Summary header of the global proxy manager."""
    return "\n".join(
        [
            t("title.proxies_menu", lang),
            _sep(lang),
            t("field.total_proxies", lang, value=bold(counts.get("total", 0))),
            t("field.available_proxies", lang, value=bold(counts.get("available", 0))),
            t("field.assigned_proxies", lang, value=bold(counts.get("assigned", 0))),
            "",
            t("text.proxies_menu_body", lang),
            "",
            t("text.proxies_menu_hint", lang),
        ]
    )


def proxies_list_text(
    proxies: list[Proxy],
    page: int,
    total_pages: int,
    total: int,
    key_labels: dict[int, str],
    lang: str = "en",
) -> str:
    """Paginated proxy inventory."""
    if not proxies:
        return t(
            "title.proxies_list_empty",
            lang,
            sep=_sep(lang),
            fmt=code("IP:PORT:USER:PASS"),
        )

    lines = [
        t("title.proxies_list", lang),
        _sep(lang),
        t(
            "field.page_info",
            lang,
            page=ltr(page + 1),
            pages=ltr(max(1, total_pages)),
            total=total,
        ),
        "",
    ]
    for proxy in proxies:
        if proxy.assigned_key_id is not None:
            label = key_labels.get(proxy.id, "—")
            lines.append(
                f"🔗 {code(endpoint(proxy.host, proxy.port))}\n"
                + t("text.proxy_bound_to_key", lang, key=code(label))
            )
        else:
            lines.append(
                f"🟢 {code(endpoint(proxy.host, proxy.port))}\n"
                + t("text.proxy_available_line", lang, protocol=_esc(proxy.protocol))
            )
    lines.append("")
    lines.append(t("title.proxies_list_hint", lang))
    return "\n".join(lines)


def proxy_detail_text(
    proxy: Proxy,
    key_label: str | None,
    provider_name: str | None,
    lang: str = "en",
) -> str:
    """Detail card for one proxy."""
    auth_value = (
        t("text.proxy_auth_user_pass", lang)
        if proxy.username
        else t("text.proxy_auth_none", lang)
    )
    lines = [
        t("title.proxy_detail", lang, endpoint=code(endpoint(proxy.host, proxy.port))),
        _sep(lang),
        t("field.protocol", lang, value=code(proxy.protocol)),
        t("field.endpoint", lang, value=code(endpoint(proxy.host, proxy.port))),
        t("field.auth", lang, value=auth_value),
    ]
    if proxy.username:
        lines.append(t("field.username", lang, value=code(proxy.username)))
    lines.append(_sep(lang))
    if proxy.assigned_key_id is not None:
        lines.append(
            t("field.status", lang, value=t("status.assigned", lang))
        )
        lines.append(t("field.bound_key", lang, value=code(key_label or "—")))
        if provider_name:
            lines.append(t("field.provider", lang, value=bold(provider_name)))
        lines.append(t("field.bound_at", lang, value=_fmt_dt(proxy.assigned_at, lang)))
    else:
        lines.append(t("field.status", lang, value=t("status.available", lang)))
    lines.append(_sep(lang))
    lines.append(t("field.successful_requests", lang, value=proxy.success_count))
    lines.append(t("field.failed_requests", lang, value=proxy.error_count))
    lines.append(t("field.last_used", lang, value=_fmt_dt(proxy.last_used_at, lang)))
    if proxy.last_checked_at:
        verdict = t(
            "text.proxy_reachable" if proxy.last_check_ok else "text.proxy_unreachable",
            lang,
        )
        lines.append(
            t(
                "field.last_check",
                lang,
                value=f"{verdict} · {_fmt_dt(proxy.last_checked_at, lang)}",
            )
        )
    if proxy.last_error:
        lines.append(t("field.last_error", lang, value=code(proxy.last_error[:200])))
    return "\n".join(lines)


def proxy_add_prompt(default_protocol: str = "http", lang: str = "en") -> str:
    """Prompt for the bulk import step."""
    examples = "\n".join(
        [
            code("45.38.107.97:6014:tlvkfzgu:ku94pujyyfe9"),
            code("45.38.107.97:6014"),
            code("http://user:pass@45.38.107.97:6014"),
            code("socks5://user:pass@45.38.107.97:6014"),
        ]
    )
    return "\n".join(
        [
            t("title.proxy_add", lang),
            _sep(lang),
            t(
                "prompt.proxy_add",
                lang,
                examples=examples,
                protocol=_esc(default_protocol),
            ),
        ]
    )


def proxy_import_result_text(
    added: int,
    duplicates: int,
    invalid: int,
    invalid_samples: list[str],
    lang: str = "en",
) -> str:
    """Import summary: Added | Duplicates skipped | Invalid."""
    lines = [
        t("title.proxy_import_done", lang),
        _sep(lang),
        t(
            "text.proxy_import_summary",
            lang,
            added=added,
            duplicates=duplicates,
            invalid=invalid,
        ),
    ]
    if invalid_samples:
        lines.append("")
        lines.append(t("text.proxy_rejected_lines", lang))
        for sample in invalid_samples[:5]:
            lines.append(f"• {code(sample[:60])}")
        if len(invalid_samples) > 5:
            lines.append(
                t("text.proxy_more_invalid", lang, count=len(invalid_samples) - 5)
            )
    return "\n".join(lines)


def proxy_clear_confirm_text(counts: dict[str, int], lang: str = "en") -> str:
    """Confirmation before clearing unassigned proxies."""
    return "\n".join(
        [
            t("title.proxy_clear_confirm", lang),
            _sep(lang),
            t(
                "field.available_to_delete",
                lang,
                value=bold(counts.get("available", 0)),
            ),
            t("field.assigned_kept", lang, value=bold(counts.get("assigned", 0))),
            "",
            t("text.proxy_clear_warning", lang),
        ]
    )


def proxy_test_result_text(
    proxy: Proxy, ok: bool, latency_ms: int, detail: str, lang: str = "en"
) -> str:
    """Result of a proxy connectivity check."""
    header = t("title.proxy_test_ok" if ok else "title.proxy_test_failed", lang)
    return "\n".join(
        [
            header,
            _sep(lang),
            t("field.proxy", lang, value=code(endpoint(proxy.host, proxy.port))),
            t("field.protocol", lang, value=code(proxy.protocol)),
            t(
                "field.latency",
                lang,
                value=bold(unit(latency_ms, "ms" if lang == "en" else "مللي ثانية")),
            ),
            _sep(lang),
            t("field.detail", lang, value=code(detail)),
        ]
    )


# ── provider / key proxy controls ─────────────────────────────
def provider_proxy_menu_text(
    provider: Provider,
    coverage: dict[str, int],
    counts: dict[str, int],
    lang: str = "en",
) -> str:
    """Provider proxy controls screen."""
    total = coverage.get("keys_total", 0)
    bound = coverage.get("keys_bound", 0)
    missing = total - bound
    return "\n".join(
        [
            t("title.provider_proxies", lang, provider=_esc(provider.name)),
            _sep(lang),
            t("field.keys_in_provider", lang, value=bold(total)),
            t("field.keys_with_proxy", lang, value=bold(bound)),
            t("field.keys_without_proxy", lang, value=bold(missing)),
            _sep(lang),
            t("field.global_pool", lang),
            t("field.available_proxies", lang, value=bold(counts.get("available", 0))),
            t("field.assigned_proxies", lang, value=bold(counts.get("assigned", 0))),
            "",
            t("text.provider_proxies_help", lang),
            "",
            t("text.provider_unbind_help", lang),
        ]
    )


def auto_assign_result_text(
    provider: Provider, result: dict[str, int], lang: str = "en"
) -> str:
    """Confirmation after auto-assigning proxies."""
    bound = result.get("bound", 0)
    missing = result.get("keys_without_proxy", 0)
    lines = [
        t("title.auto_assign_done", lang),
        _sep(lang),
        t("field.provider", lang, value=bold(provider.name)),
        t("text.auto_assign_bound", lang, bound=bound),
    ]
    if missing > 0:
        lines.append(t("text.auto_assign_missing", lang, missing=missing))
    if result.get("available_left", 0) == 0 and missing > 0:
        lines.append("")
        lines.append(t("text.auto_assign_pool_empty", lang))
    return "\n".join(lines)


def provider_unbind_confirm_text(provider: Provider, bound: int, lang: str = "en") -> str:
    """Confirmation before unbinding every proxy of a provider."""
    return "\n".join(
        [
            t("title.unbind_confirm", lang),
            _sep(lang),
            t("field.provider", lang, value=bold(provider.name)),
            t("field.proxies_to_release", lang, value=bold(bound)),
            "",
            t("text.proxy_unbind_warning", lang),
        ]
    )


def provider_unbind_result_text(
    provider: Provider, released: int, lang: str = "en"
) -> str:
    return "\n".join(
        [
            t("title.unbind_done", lang),
            _sep(lang),
            t("field.provider", lang, value=bold(provider.name)),
            t("field.released_to_pool", lang, value=bold(released)),
        ]
    )


def proxy_assign_result_text(ok: bool, message: str, lang: str = "en") -> str:
    return ("✅ " if ok else "⚠️ ") + _esc(message)


# ── database backup ───────────────────────────────────────────
def backup_menu_text(lang: str = "en") -> str:
    """Body of the 📦 Backup screen."""
    enabled = settings.backup_enabled
    hours = _format_hours(settings.backup_interval_hours)
    return "\n".join(
        [
            t("title.backup", lang),
            _sep(lang),
            t("text.backup_intro", lang),
            "",
            t(
                "field.backup_status",
                lang,
                value=t("status.enabled" if enabled else "status.disabled", lang),
            ),
            t("field.backup_interval", lang, hours=ltr(hours)),
            "",
            t("text.backup_manual_hint", lang),
        ]
    )


def backup_caption_text(
    *,
    created_at: datetime,
    size_text: str,
    stats,
    manual: bool = True,
    lang: str = "en",
) -> str:
    """Caption attached to the uploaded ``.db`` file.

    ``stats`` is a :class:`app.core.backup.DatabaseStats` (or any object with
    the same attributes). Every dynamic value is isolated so the caption keeps
    its layout in Arabic.
    """
    heading = t(
        "text.backup_caption_manual" if manual else "text.backup_caption_scheduled",
        lang,
    )
    return "\n".join(
        [
            heading,
            _sep(lang),
            t("field.backup_time", lang, value=_fmt_dt(created_at, lang)),
            t("field.backup_size", lang, value=ltr(size_text)),
            t(
                "field.backup_stats",
                lang,
                providers=ltr(stats.providers),
                keys=ltr(stats.active_keys),
                models=ltr(stats.models),
                proxies=ltr(stats.proxies),
                gateway_keys=ltr(stats.gateway_keys),
            ),
        ]
    )


def backup_failed_text(error: str, lang: str = "en") -> str:
    """Error reply when the snapshot could not be produced or delivered."""
    return t("text.backup_failed", lang, error=code(error))


def _format_hours(value: float) -> str:
    """Render an interval in hours without a trailing ``.0``."""
    number = float(value)
    return str(int(number)) if number.is_integer() else f"{number:g}"
