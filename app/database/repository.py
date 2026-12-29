"""Async repository / CRUD operations over the SQLite models."""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import (
    AdminUser,
    ApiKey,
    GatewayKey,
    KeyStatus,
    Model,
    Provider,
    Proxy,
    ProxyStatus,
    RequestLog,
    RoutingStrategy,
    utcnow,
)

logger = logging.getLogger(__name__)


class RepositoryError(Exception):
    """Raised when a repository invariant is violated (e.g. duplicate name)."""


# ──────────────────────────────────────────────────────────────
#  Admin whitelist
# ──────────────────────────────────────────────────────────────
class AdminRepository:
    """Whitelist of Telegram user IDs allowed to use the bot."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def ensure_super_admin(self, telegram_id: int) -> AdminUser:
        """Make sure the bootstrap super-admin exists."""
        existing = await self.get(telegram_id)
        if existing is not None:
            if not existing.is_super:
                existing.is_super = True
                await self.session.flush()
            return existing
        admin = AdminUser(telegram_id=telegram_id, is_super=True, note="bootstrap")
        self.session.add(admin)
        await self.session.flush()
        return admin

    async def get(self, telegram_id: int) -> AdminUser | None:
        result = await self.session.execute(
            select(AdminUser).where(AdminUser.telegram_id == telegram_id)
        )
        return result.scalar_one_or_none()

    async def is_allowed(self, telegram_id: int) -> bool:
        admin = await self.get(telegram_id)
        return admin is not None

    async def get_language(self, telegram_id: int) -> str:
        """Return the saved interface language for an admin (default 'en')."""
        admin = await self.get(telegram_id)
        if admin is None or not admin.language:
            return "en"
        return admin.language

    async def set_language(self, telegram_id: int, language: str) -> bool:
        """Persist an admin's interface language. Returns False if unknown user."""
        admin = await self.get(telegram_id)
        if admin is None:
            return False
        admin.language = language
        await self.session.flush()
        return True

    async def list_all(self) -> list[AdminUser]:
        result = await self.session.execute(
            select(AdminUser).order_by(AdminUser.is_super.desc(), AdminUser.id)
        )
        return list(result.scalars().all())

    async def add(self, telegram_id: int, note: str | None = None) -> AdminUser:
        if await self.get(telegram_id) is not None:
            raise RepositoryError(f"Admin {telegram_id} already exists.")
        admin = AdminUser(telegram_id=telegram_id, is_super=False, note=note)
        self.session.add(admin)
        await self.session.flush()
        return admin

    async def remove(self, telegram_id: int) -> bool:
        admin = await self.get(telegram_id)
        if admin is None:
            return False
        if admin.is_super:
            raise RepositoryError("The bootstrap super-admin cannot be removed.")
        await self.session.delete(admin)
        await self.session.flush()
        return True

    async def count(self) -> int:
        result = await self.session.execute(select(func.count(AdminUser.id)))
        return int(result.scalar_one())


# ──────────────────────────────────────────────────────────────
#  Providers
# ──────────────────────────────────────────────────────────────
class ProviderRepository:
    """CRUD for upstream providers."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _base_query(self):
        return select(Provider).options(
            selectinload(Provider.keys), selectinload(Provider.models)
        )

    async def create(
        self,
        name: str,
        base_url: str,
        strategy: RoutingStrategy = RoutingStrategy.SEQUENTIAL,
        proxy_url: str | None = None,
    ) -> Provider:
        provider = Provider(
            name=name.strip(),
            base_url=base_url.rstrip("/"),
            strategy=strategy,
            proxy_url=proxy_url or None,
        )
        self.session.add(provider)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            await self.session.rollback()
            raise RepositoryError(f"Provider name '{name}' already exists.") from exc
        return provider

    async def get(self, provider_id: int) -> Provider | None:
        result = await self.session.execute(
            self._base_query().where(Provider.id == provider_id)
        )
        return result.unique().scalar_one_or_none()

    async def get_by_name(self, name: str) -> Provider | None:
        result = await self.session.execute(
            self._base_query().where(func.lower(Provider.name) == name.strip().lower())
        )
        return result.unique().scalar_one_or_none()

    async def list_all(self, active_only: bool = False) -> list[Provider]:
        query = self._base_query().order_by(Provider.id)
        if active_only:
            query = query.where(Provider.is_active.is_(True))
        result = await self.session.execute(query)
        return list(result.unique().scalars().all())

    async def update(self, provider_id: int, **fields) -> Provider | None:
        """Update provider columns; ``None`` values are ignored except for
        explicitly clearable columns (``proxy_url``)."""
        provider = await self.get(provider_id)
        if provider is None:
            return None
        clearable = {"proxy_url"}
        for key, value in fields.items():
            if not hasattr(provider, key):
                continue
            if value is None and key not in clearable:
                continue
            setattr(provider, key, value)
        provider.updated_at = utcnow()
        await self.session.flush()
        return provider

    async def set_active(self, provider_id: int, active: bool) -> Provider | None:
        return await self.update(provider_id, is_active=active)

    async def set_strategy(
        self, provider_id: int, strategy: RoutingStrategy
    ) -> Provider | None:
        return await self.update(provider_id, strategy=strategy, rr_cursor=0)

    async def delete(self, provider_id: int) -> bool:
        """Delete a provider, releasing every proxy bound to its keys."""
        provider = await self.get(provider_id)
        if provider is None:
            return False
        # Release proxies first: the FK cascade would otherwise drop the keys
        # while leaving the proxies stuck in ASSIGNED state.
        await ProxyRepository(self.session).unbind_all_for_provider(provider_id)
        await self.session.delete(provider)
        await self.session.flush()
        return True

    async def count(self) -> int:
        result = await self.session.execute(select(func.count(Provider.id)))
        return int(result.scalar_one())


# ──────────────────────────────────────────────────────────────
#  API keys
# ──────────────────────────────────────────────────────────────
class ApiKeyRepository:
    """CRUD + health bookkeeping for provider API keys."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_keys(
        self,
        provider_id: int,
        key_values: list[str],
        label: str | None = None,
        proxy_url: str | None = None,
    ) -> tuple[list[ApiKey], list[str]]:
        """Bulk-add keys. Returns (added, skipped_duplicates)."""
        added: list[ApiKey] = []
        skipped: list[str] = []

        existing_result = await self.session.execute(
            select(ApiKey.key_value).where(ApiKey.provider_id == provider_id)
        )
        existing = set(existing_result.scalars().all())

        seen: set[str] = set()
        for raw in key_values:
            key_value = raw.strip()
            if not key_value:
                continue
            if key_value in existing or key_value in seen:
                skipped.append(key_value)
                continue
            seen.add(key_value)
            key = ApiKey(
                provider_id=provider_id,
                key_value=key_value,
                label=label,
                proxy_url=proxy_url or None,
            )
            self.session.add(key)
            added.append(key)

        if added:
            await self.session.flush()
        return added, skipped

    async def get(self, key_id: int) -> ApiKey | None:
        result = await self.session.execute(select(ApiKey).where(ApiKey.id == key_id))
        return result.scalar_one_or_none()

    async def list_for_provider(self, provider_id: int) -> list[ApiKey]:
        result = await self.session.execute(
            select(ApiKey).where(ApiKey.provider_id == provider_id).order_by(ApiKey.id)
        )
        return list(result.scalars().all())

    async def delete(self, key_id: int) -> bool:
        """Delete a key and release its bound proxy back to the global pool."""
        key = await self.get(key_id)
        if key is None:
            return False
        if key.proxy_id is not None:
            # Release the proxy so it becomes reusable.
            await ProxyRepository(self.session).unbind_key(key_id)
        await self.session.delete(key)
        await self.session.flush()
        return True

    async def delete_all_for_provider(self, provider_id: int) -> int:
        """Delete every key of a provider, releasing their proxies first."""
        await ProxyRepository(self.session).unbind_all_for_provider(provider_id)
        result = await self.session.execute(
            delete(ApiKey).where(ApiKey.provider_id == provider_id)
        )
        await self.session.flush()
        return int(result.rowcount or 0)

    async def mark_success(self, key_id: int) -> None:
        await self.session.execute(
            update(ApiKey)
            .where(ApiKey.id == key_id)
            .values(
                status=KeyStatus.ACTIVE,
                cooldown_until=None,
                consecutive_failures=0,
                last_error=None,
                last_error_code=None,
                success_count=ApiKey.success_count + 1,
                last_used_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await self.session.flush()

    async def mark_failure(
        self,
        key_id: int,
        status: KeyStatus,
        error: str,
        error_code: int | None,
        cooldown_seconds: int,
    ) -> None:
        cooldown_until = (
            utcnow() + timedelta(seconds=cooldown_seconds)
            if cooldown_seconds > 0
            else None
        )
        await self.session.execute(
            update(ApiKey)
            .where(ApiKey.id == key_id)
            .values(
                status=status,
                cooldown_until=cooldown_until,
                last_error=error[:1000],
                last_error_code=error_code,
                consecutive_failures=ApiKey.consecutive_failures + 1,
                error_count=ApiKey.error_count + 1,
                last_used_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await self.session.flush()

    async def mark_probe_failure(
        self,
        key_id: int,
        status: KeyStatus,
        error: str,
        error_code: int | None,
        cooldown_seconds: int,
    ) -> None:
        """Record a background probe failure without inflating user-facing counts."""
        cooldown_until = (
            utcnow() + timedelta(seconds=cooldown_seconds)
            if cooldown_seconds > 0
            else None
        )
        await self.session.execute(
            update(ApiKey)
            .where(ApiKey.id == key_id)
            .values(
                status=status,
                cooldown_until=cooldown_until,
                last_error=error[:1000],
                last_error_code=error_code,
                updated_at=utcnow(),
            )
        )
        await self.session.flush()

    async def reset_statuses(self, provider_id: int) -> int:
        """Bring every key of a provider back to ACTIVE and clear cooldowns."""
        result = await self.session.execute(
            update(ApiKey)
            .where(ApiKey.provider_id == provider_id)
            .values(
                status=KeyStatus.ACTIVE,
                cooldown_until=None,
                consecutive_failures=0,
                last_error=None,
                last_error_code=None,
                updated_at=utcnow(),
            )
        )
        await self.session.flush()
        return int(result.rowcount or 0)

    async def release_expired_cooldowns(self) -> int:
        """Return keys whose cooldown elapsed back to ACTIVE."""
        now = utcnow()
        result = await self.session.execute(
            update(ApiKey)
            .where(
                ApiKey.cooldown_until.is_not(None),
                ApiKey.cooldown_until <= now,
                ApiKey.status != KeyStatus.ACTIVE,
            )
            .values(
                status=KeyStatus.ACTIVE,
                cooldown_until=None,
                consecutive_failures=0,
                updated_at=now,
            )
        )
        await self.session.flush()
        return int(result.rowcount or 0)


# ──────────────────────────────────────────────────────────────
#  Global proxy pool
# ──────────────────────────────────────────────────────────────
class ProxyRepository:
    """Global proxy pool with strict 1:1 sticky binding to API keys.

    Invariants maintained here:

    * A proxy is bound to at most one key, and a key to at most one proxy
      (``proxies.assigned_key_id`` and ``api_keys.proxy_id`` mirror each other).
    * A binding is *permanent* — it is never rotated or overwritten by
      auto-assignment. Only an explicit unbind, key deletion or provider
      deletion releases it.
    * Releasing a proxy returns it to ``AVAILABLE`` so it can be reused.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ── inventory ─────────────────────────────────────────────
    async def add_proxies(
        self, entries: list[dict]
    ) -> tuple[list[Proxy], list[str]]:
        """Bulk-insert parsed proxies. Returns (added, duplicate_urls)."""
        added: list[Proxy] = []
        duplicates: list[str] = []

        existing_result = await self.session.execute(select(Proxy.url))
        existing = set(existing_result.scalars().all())

        seen: set[str] = set()
        for entry in entries:
            url = entry["url"]
            if url in existing or url in seen:
                duplicates.append(url)
                continue
            seen.add(url)
            proxy = Proxy(
                url=url,
                protocol=entry["protocol"],
                host=entry["host"],
                port=entry["port"],
                username=entry.get("username"),
                password=entry.get("password"),
                status=ProxyStatus.AVAILABLE,
            )
            self.session.add(proxy)
            added.append(proxy)

        if added:
            await self.session.flush()
        return added, duplicates

    async def get(self, proxy_id: int) -> Proxy | None:
        result = await self.session.execute(select(Proxy).where(Proxy.id == proxy_id))
        return result.scalar_one_or_none()

    async def get_by_url(self, url: str) -> Proxy | None:
        result = await self.session.execute(select(Proxy).where(Proxy.url == url))
        return result.scalar_one_or_none()

    async def list_all(self) -> list[Proxy]:
        result = await self.session.execute(select(Proxy).order_by(Proxy.id))
        return list(result.scalars().all())

    async def list_available(self) -> list[Proxy]:
        result = await self.session.execute(
            select(Proxy)
            .where(Proxy.status == ProxyStatus.AVAILABLE, Proxy.assigned_key_id.is_(None))
            .order_by(Proxy.id)
        )
        return list(result.scalars().all())

    async def list_assigned(self) -> list[Proxy]:
        result = await self.session.execute(
            select(Proxy)
            .where(Proxy.assigned_key_id.is_not(None))
            .order_by(Proxy.id)
        )
        return list(result.scalars().all())

    async def counts(self) -> dict[str, int]:
        """Inventory summary: total / available / assigned."""
        total = await self.session.execute(select(func.count(Proxy.id)))
        available = await self.session.execute(
            select(func.count(Proxy.id)).where(Proxy.assigned_key_id.is_(None))
        )
        assigned = await self.session.execute(
            select(func.count(Proxy.id)).where(Proxy.assigned_key_id.is_not(None))
        )
        return {
            "total": int(total.scalar_one()),
            "available": int(available.scalar_one()),
            "assigned": int(assigned.scalar_one()),
        }

    async def delete(self, proxy_id: int) -> bool:
        """Delete a proxy, releasing the key that held it."""
        proxy = await self.get(proxy_id)
        if proxy is None:
            return False
        if proxy.assigned_key_id is not None:
            await self._detach_key(proxy.assigned_key_id)
        await self.session.delete(proxy)
        await self.session.flush()
        return True

    async def clear_available(self) -> int:
        """Delete every unassigned proxy. Returns the number removed."""
        result = await self.session.execute(
            delete(Proxy).where(Proxy.assigned_key_id.is_(None))
        )
        await self.session.flush()
        return int(result.rowcount or 0)

    # ── binding ───────────────────────────────────────────────
    async def assign_to_key(self, proxy_id: int, key_id: int) -> tuple[bool, str]:
        """Bind one available proxy to one key (strict 1:1, permanent).

        Returns ``(ok, message)``. Refuses to overwrite an existing binding.
        """
        proxy = await self.get(proxy_id)
        if proxy is None:
            return False, "Proxy not found."
        if proxy.assigned_key_id is not None:
            return False, "Proxy is already assigned to another key."

        key = await self.session.execute(select(ApiKey).where(ApiKey.id == key_id))
        key_row = key.scalar_one_or_none()
        if key_row is None:
            return False, "API key not found."
        if key_row.proxy_id is not None:
            return False, "This key already has a proxy bound."

        proxy.assigned_key_id = key_id
        proxy.assigned_at = utcnow()
        proxy.status = ProxyStatus.ASSIGNED
        proxy.updated_at = utcnow()
        key_row.proxy_id = proxy_id
        key_row.updated_at = utcnow()
        await self.session.flush()
        return True, "Assigned."

    async def rebind_key_proxy(self, key_id: int, proxy_id: int) -> tuple[bool, str]:
        """Move a key from its current (failing) proxy to another available one.

        The old binding is released back to the pool and the key's health is
        reset so the freshly verified proxy can be used immediately.
        """
        key_result = await self.session.execute(select(ApiKey).where(ApiKey.id == key_id))
        key_row = key_result.scalar_one_or_none()
        if key_row is None:
            return False, "API key not found."
        proxy = await self.get(proxy_id)
        if proxy is None:
            return False, "Proxy not found."
        if proxy.assigned_key_id not in (None, key_id):
            return False, "Proxy is already assigned to another key."
        if key_row.proxy_id == proxy_id:
            return False, "This key already uses this proxy."

        if key_row.proxy_id is not None:
            old = await self.get(key_row.proxy_id)
            if old is not None:
                old.assigned_key_id = None
                old.assigned_at = None
                old.status = ProxyStatus.AVAILABLE
                old.updated_at = utcnow()

        proxy.assigned_key_id = key_id
        proxy.assigned_at = utcnow()
        proxy.status = ProxyStatus.ASSIGNED
        proxy.updated_at = utcnow()
        key_row.proxy_id = proxy_id
        key_row.status = KeyStatus.ACTIVE
        key_row.cooldown_until = None
        key_row.consecutive_failures = 0
        key_row.last_error = None
        key_row.last_error_code = None
        key_row.updated_at = utcnow()
        await self.session.flush()
        return True, "Rebound to the new proxy."

    async def unbind_key(self, key_id: int) -> bool:
        """Release the proxy bound to one key back to the pool."""
        key_result = await self.session.execute(select(ApiKey).where(ApiKey.id == key_id))
        key_row = key_result.scalar_one_or_none()
        if key_row is None or key_row.proxy_id is None:
            return False

        proxy = await self.get(key_row.proxy_id)
        if proxy is not None:
            proxy.assigned_key_id = None
            proxy.assigned_at = None
            proxy.status = ProxyStatus.AVAILABLE
            proxy.updated_at = utcnow()
        key_row.proxy_id = None
        key_row.updated_at = utcnow()
        await self.session.flush()
        return True

    async def unbind_proxy(self, proxy_id: int) -> bool:
        """Release whichever key holds this proxy."""
        proxy = await self.get(proxy_id)
        if proxy is None or proxy.assigned_key_id is None:
            return False
        return await self.unbind_key(proxy.assigned_key_id)

    async def unbind_all_for_provider(self, provider_id: int) -> int:
        """Release every proxy bound to any key of a provider."""
        keys_result = await self.session.execute(
            select(ApiKey).where(
                ApiKey.provider_id == provider_id, ApiKey.proxy_id.is_not(None)
            )
        )
        keys = list(keys_result.scalars().all())
        released = 0
        for key_row in keys:
            if await self.unbind_key(key_row.id):
                released += 1
        return released

    async def auto_assign(self, provider_id: int) -> dict[str, int]:
        """Pair unassigned keys of a provider with available proxies, 1:1.

        Only keys with no proxy are considered, and only proxies that are
        unassigned are used — existing bindings are never touched.

        Returns counters: ``bound``, ``keys_without_proxy``, ``available_left``,
        ``keys_total``.
        """
        keys_result = await self.session.execute(
            select(ApiKey)
            .where(ApiKey.provider_id == provider_id)
            .order_by(ApiKey.id)
        )
        keys = list(keys_result.scalars().all())
        unassigned_keys = [k for k in keys if k.proxy_id is None]

        available = await self.list_available()
        bound = 0
        for key_row, proxy in zip(unassigned_keys, available):
            proxy.assigned_key_id = key_row.id
            proxy.assigned_at = utcnow()
            proxy.status = ProxyStatus.ASSIGNED
            proxy.updated_at = utcnow()
            key_row.proxy_id = proxy.id
            key_row.updated_at = utcnow()
            bound += 1

        await self.session.flush()
        return {
            "bound": bound,
            "keys_total": len(keys),
            "keys_without_proxy": len(unassigned_keys) - bound,
            "available_left": len(available) - bound,
        }

    async def _detach_key(self, key_id: int) -> None:
        """Internal: clear the key-side of a binding during proxy deletion."""
        result = await self.session.execute(select(ApiKey).where(ApiKey.id == key_id))
        key_row = result.scalar_one_or_none()
        if key_row is not None and key_row.proxy_id is not None:
            key_row.proxy_id = None
            key_row.updated_at = utcnow()

    # ── health stats ──────────────────────────────────────────
    async def record_success(self, proxy_id: int) -> None:
        await self.session.execute(
            update(Proxy)
            .where(Proxy.id == proxy_id)
            .values(
                success_count=Proxy.success_count + 1,
                last_used_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await self.session.flush()

    async def record_failure(self, proxy_id: int, error: str) -> None:
        await self.session.execute(
            update(Proxy)
            .where(Proxy.id == proxy_id)
            .values(
                error_count=Proxy.error_count + 1,
                last_error=error[:500],
                last_used_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await self.session.flush()

    async def record_check(self, proxy_id: int, ok: bool, error: str | None = None) -> None:
        values = {
            "last_checked_at": utcnow(),
            "last_check_ok": ok,
            "updated_at": utcnow(),
        }
        if error:
            values["last_error"] = error[:500]
        elif ok:
            values["last_error"] = None
        await self.session.execute(
            update(Proxy).where(Proxy.id == proxy_id).values(**values)
        )
        await self.session.flush()

    async def stats_for_provider(self, provider_id: int) -> dict[str, int]:
        """Proxy coverage for one provider: total keys / bound keys."""
        total = await self.session.execute(
            select(func.count(ApiKey.id)).where(ApiKey.provider_id == provider_id)
        )
        bound = await self.session.execute(
            select(func.count(ApiKey.id)).where(
                ApiKey.provider_id == provider_id, ApiKey.proxy_id.is_not(None)
            )
        )
        return {
            "keys_total": int(total.scalar_one()),
            "keys_bound": int(bound.scalar_one()),
        }


# ──────────────────────────────────────────────────────────────
#  Models
# ──────────────────────────────────────────────────────────────
class ModelRepository:
    """CRUD for provider model IDs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_models(
        self, provider_id: int, model_ids: list[str]
    ) -> tuple[list[Model], list[str]]:
        added: list[Model] = []
        skipped: list[str] = []

        existing_result = await self.session.execute(
            select(Model.model_id).where(Model.provider_id == provider_id)
        )
        existing = {m.lower() for m in existing_result.scalars().all()}

        seen: set[str] = set()
        for raw in model_ids:
            model_id = raw.strip()
            if not model_id:
                continue
            lowered = model_id.lower()
            if lowered in existing or lowered in seen:
                skipped.append(model_id)
                continue
            seen.add(lowered)
            model = Model(provider_id=provider_id, model_id=model_id)
            self.session.add(model)
            added.append(model)

        if added:
            await self.session.flush()
        return added, skipped

    async def get(self, model_pk: int) -> Model | None:
        result = await self.session.execute(select(Model).where(Model.id == model_pk))
        return result.scalar_one_or_none()

    async def list_for_provider(self, provider_id: int) -> list[Model]:
        result = await self.session.execute(
            select(Model).where(Model.provider_id == provider_id).order_by(Model.id)
        )
        return list(result.scalars().all())

    async def list_active(self) -> list[Model]:
        """All active models belonging to active providers."""
        result = await self.session.execute(
            select(Model)
            .join(Provider, Model.provider_id == Provider.id)
            .where(Model.is_active.is_(True), Provider.is_active.is_(True))
            .order_by(Model.model_id)
        )
        return list(result.scalars().all())

    @staticmethod
    def _model_name_variants(model_id: str) -> list[str]:
        """Progressive fallback spellings for a client-supplied model id.

        Clients often prefix the id with their own provider label
        (``cm/deepseek-v4.1-flash:free``) or a ``models/`` namespace.  The
        gateway should still find the configured bare model row instead of
        failing the request.
        """
        raw = (model_id or "").strip().lower()
        variants: list[str] = []

        def add(value: str) -> None:
            value = value.strip().strip("/")
            if value and value not in variants:
                variants.append(value)

        add(raw)
        current = raw
        while "/" in current:
            current = current.split("/", 1)[1]
            add(current)
        if raw.startswith("models/"):
            add(raw[len("models/") :])
        return variants

    async def resolve(self, model_id: str) -> Model | None:
        """Find the active model row matching a requested model ID."""
        requested = (model_id or "").strip()
        if not requested:
            return None
        result = await self.session.execute(
            select(Model)
            .join(Provider, Model.provider_id == Provider.id)
            .where(
                func.lower(Model.model_id) == requested.lower(),
                Model.is_active.is_(True),
                Provider.is_active.is_(True),
            )
            .order_by(Model.id)
        )
        exact = result.scalars().first()
        if exact is not None:
            return exact

        variants = self._model_name_variants(requested)
        fallback_result = await self.session.execute(
            select(Model)
            .join(Provider, Model.provider_id == Provider.id)
            .where(
                Model.is_active.is_(True),
                Provider.is_active.is_(True),
            )
            .order_by(Model.id)
        )
        rows = list(fallback_result.scalars().all())
        for variant in variants:
            for row in rows:
                if row.model_id.strip().lower() == variant:
                    return row
        for variant in variants:
            for row in rows:
                upstream = (row.upstream_model_id or "").strip().lower()
                if upstream and upstream == variant:
                    return row
        return None

    async def set_active(self, model_pk: int, active: bool) -> Model | None:
        model = await self.get(model_pk)
        if model is None:
            return None
        model.is_active = active
        model.updated_at = utcnow()
        await self.session.flush()
        return model

    async def delete(self, model_pk: int) -> bool:
        model = await self.get(model_pk)
        if model is None:
            return False
        await self.session.delete(model)
        await self.session.flush()
        return True

    async def record_request(self, model_pk: int, ok: bool) -> None:
        values = {
            "request_count": Model.request_count + 1,
            "updated_at": utcnow(),
        }
        if not ok:
            values["error_count"] = Model.error_count + 1
        await self.session.execute(
            update(Model).where(Model.id == model_pk).values(**values)
        )
        await self.session.flush()

    async def record_test(
        self, model_pk: int, ok: bool, latency_ms: int
    ) -> None:
        await self.session.execute(
            update(Model)
            .where(Model.id == model_pk)
            .values(
                last_tested_at=utcnow(),
                last_test_ok=ok,
                last_test_latency_ms=latency_ms,
                updated_at=utcnow(),
            )
        )
        await self.session.flush()


# ──────────────────────────────────────────────────────────────
#  Gateway keys
# ──────────────────────────────────────────────────────────────
class GatewayKeyRepository:
    """CRUD for unified gateway API keys."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def generate_value() -> str:
        return "sk-gw-" + secrets.token_urlsafe(32)

    async def create(self, label: str | None = None) -> GatewayKey:
        key = GatewayKey(key_value=self.generate_value(), label=label)
        self.session.add(key)
        await self.session.flush()
        return key

    async def get(self, key_pk: int) -> GatewayKey | None:
        result = await self.session.execute(
            select(GatewayKey).where(GatewayKey.id == key_pk)
        )
        return result.scalar_one_or_none()

    async def get_by_value(self, value: str) -> GatewayKey | None:
        result = await self.session.execute(
            select(GatewayKey).where(GatewayKey.key_value == value)
        )
        return result.scalar_one_or_none()

    async def list_all(self) -> list[GatewayKey]:
        result = await self.session.execute(
            select(GatewayKey).order_by(GatewayKey.id.desc())
        )
        return list(result.scalars().all())

    async def set_active(self, key_pk: int, active: bool) -> GatewayKey | None:
        key = await self.get(key_pk)
        if key is None:
            return None
        key.is_active = active
        key.updated_at = utcnow()
        await self.session.flush()
        return key

    async def regenerate(self, key_pk: int) -> GatewayKey | None:
        key = await self.get(key_pk)
        if key is None:
            return None
        key.key_value = self.generate_value()
        key.updated_at = utcnow()
        await self.session.flush()
        return key

    async def delete(self, key_pk: int) -> bool:
        key = await self.get(key_pk)
        if key is None:
            return False
        await self.session.delete(key)
        await self.session.flush()
        return True

    async def record_usage(self, key_pk: int, ok: bool) -> None:
        values = {
            "request_count": GatewayKey.request_count + 1,
            "last_used_at": utcnow(),
            "updated_at": utcnow(),
        }
        if not ok:
            values["error_count"] = GatewayKey.error_count + 1
        await self.session.execute(
            update(GatewayKey).where(GatewayKey.id == key_pk).values(**values)
        )
        await self.session.flush()


# ──────────────────────────────────────────────────────────────
#  Request logs
# ──────────────────────────────────────────────────────────────
class RequestLogRepository:
    """Append-only usage log."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(
        self,
        *,
        gateway_key_id: int | None,
        provider_id: int | None,
        model_id: str | None,
        status_code: int | None,
        latency_ms: int | None,
        stream: bool,
        attempts: int,
        error: str | None = None,
    ) -> RequestLog:
        log = RequestLog(
            gateway_key_id=gateway_key_id,
            provider_id=provider_id,
            model_id=model_id,
            status_code=status_code,
            latency_ms=latency_ms,
            stream=stream,
            attempts=attempts,
            error=error[:1000] if error else None,
        )
        self.session.add(log)
        await self.session.flush()
        return log

    async def recent(self, limit: int = 10) -> list[RequestLog]:
        result = await self.session.execute(
            select(RequestLog).order_by(RequestLog.id.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def stats(self) -> dict[str, int]:
        total = await self.session.execute(select(func.count(RequestLog.id)))
        errors = await self.session.execute(
            select(func.count(RequestLog.id)).where(RequestLog.error.is_not(None))
        )
        return {
            "total": int(total.scalar_one()),
            "errors": int(errors.scalar_one()),
        }
