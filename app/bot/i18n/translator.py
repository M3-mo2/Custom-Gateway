"""Translation lookup with English fallback and placeholder substitution."""

from __future__ import annotations

import logging
from typing import Any

from app.bot.i18n.ar import AR
from app.bot.i18n.en import EN

logger = logging.getLogger(__name__)

#: Supported language codes, in display order.
SUPPORTED_LANGUAGES: tuple[str, ...] = ("en", "ar")
#: Language used when a key is missing or the requested language is unknown.
DEFAULT_LANGUAGE = "en"

#: Human-readable names of each language, in each language.
LANGUAGE_NAMES: dict[str, dict[str, str]] = {
    "en": {"en": "English", "ar": "Arabic"},
    "ar": {"en": "الإنجليزية", "ar": "العربية"},
}

#: Flag emoji per language.
LANGUAGE_FLAGS: dict[str, str] = {"en": "🇬🇧", "ar": "🇸🇦"}

_CATALOGS: dict[str, dict[str, str]] = {"en": EN, "ar": AR}


def normalize_language(lang: str | None) -> str:
    """Coerce a language code to a supported one, defaulting to English."""
    if not lang:
        return DEFAULT_LANGUAGE
    code = str(lang).strip().lower()[:2]
    return code if code in _CATALOGS else DEFAULT_LANGUAGE


def t(key: str, lang: str | None = None, /, **kwargs: Any) -> str:
    """Translate ``key`` into ``lang``, substituting ``{placeholders}``.

    Falls back to English when the key is missing from the requested catalog,
    and to the key itself when it is missing everywhere (so a typo is visible
    rather than silently blank).

    ``key`` and ``lang`` are positional-only so a template placeholder may be
    named ``key`` or ``lang`` without colliding (e.g. ``t("field.key", lang,
    key=...)``).
    """
    code = normalize_language(lang)
    catalog = _CATALOGS.get(code) or EN

    template = catalog.get(key)
    if template is None:
        template = EN.get(key)
        if template is None:
            logger.warning("Missing translation key: %s", key)
            return key
        if code != DEFAULT_LANGUAGE:
            logger.debug("Key %r missing from %s catalog; used English.", key, code)

    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        # A malformed template must never crash a handler.
        logger.warning("Failed to format translation key %r with %r", key, kwargs)
        return template


def has_key(key: str, lang: str | None = None) -> bool:
    """Whether ``key`` exists in the catalog for ``lang``."""
    code = normalize_language(lang)
    return key in (_CATALOGS.get(code) or {})


def missing_keys(lang: str) -> list[str]:
    """Keys present in English but absent from ``lang`` (for parity tests)."""
    code = normalize_language(lang)
    catalog = _CATALOGS.get(code) or {}
    return sorted(set(EN) - set(catalog))


def extra_keys(lang: str) -> list[str]:
    """Keys present in ``lang`` but absent from English (for parity tests)."""
    code = normalize_language(lang)
    catalog = _CATALOGS.get(code) or {}
    return sorted(set(catalog) - set(EN))


def catalog(lang: str | None = None) -> dict[str, str]:
    """Return the raw catalog dict for a language (read-only use)."""
    return _CATALOGS.get(normalize_language(lang)) or EN


def language_name(lang: str | None, in_language: str | None = None) -> str:
    """Display name of ``lang`` written in ``in_language``."""
    code = normalize_language(lang)
    viewer = normalize_language(in_language or lang)
    return LANGUAGE_NAMES.get(viewer, {}).get(code, code)
