"""BiDi-safe formatting helpers for mixed Arabic/Latin Telegram messages.

Telegram picks a paragraph's base direction from its first strong character.
Arabic paragraphs therefore render RTL, but embedded Latin values (URLs, masked
keys, ``IP:PORT``, model IDs, numbers with units) can visually reorder — colons
and slashes jump, parentheses flip, and ``120 ms`` can read as ``ms 120``.

These helpers wrap such values in Unicode *Left-to-Right Isolate* markers
(``U+2066`` … ``U+2069``) so the value is laid out left-to-right inside an RTL
paragraph without disturbing the surrounding Arabic text.
"""

from __future__ import annotations

#: Left-to-Right Isolate — opens an isolated LTR run.
LRI = "\u2066"
#: Pop Directional Isolate — closes the isolate opened by :data:`LRI`.
PDI = "\u2069"
#: Right-to-Left Isolate — opens an isolated RTL run (used for Arabic inside LTR).
RLI = "\u2067"
#: Left-to-Right Mark — a zero-width strong-LTR character.
LRM = "\u200e"
#: Right-to-Left Mark — a zero-width strong-RTL character.
RLM = "\u200f"


def ltr(value: object) -> str:
    """Wrap a value in LTR isolate markers.

    ``ltr("sk-****1234")`` -> ``"\\u2066sk-****1234\\u2069"``

    The markers are invisible; they only affect text layout. Safe to apply to
    values that are already plain ASCII.
    """
    text = "" if value is None else str(value)
    if not text:
        return ""
    # Avoid double-wrapping an already isolated value.
    if text.startswith(LRI) and text.endswith(PDI):
        return text
    return f"{LRI}{text}{PDI}"


def rtl(value: object) -> str:
    """Wrap a value in RTL isolate markers (Arabic inside an LTR sentence)."""
    text = "" if value is None else str(value)
    if not text:
        return ""
    if text.startswith(RLI) and text.endswith(PDI):
        return text
    return f"{RLI}{text}{PDI}"


def code(value: object) -> str:
    """Render an HTML ``<code>`` element with LTR isolation.

    ``<code>`` already hints at a monospace LTR run, but Telegram still applies
    paragraph-level BiDi to it, so the isolate is added as well. The value is
    HTML-escaped.
    """
    return f"{LRI}<code>{escape(value)}</code>{PDI}"


def bold(value: object) -> str:
    """Render an HTML ``<b>`` element (no isolation — for Arabic labels)."""
    return f"<b>{escape(value)}</b>"


def escape(value: object) -> str:
    """Escape HTML special characters for Telegram's HTML parse mode."""
    return (
        ("" if value is None else str(value))
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def num(value: object) -> str:
    """Isolate a bare number so it keeps its digits in order in RTL text."""
    return ltr(value)


def unit(value: object, suffix: str) -> str:
    """Isolate a number with a Latin unit, e.g. ``120 ms``."""
    return ltr(f"{value} {suffix}")


def ratio(left: object, right: object) -> str:
    """Isolate an ``a/b`` pair so the slash does not flip in RTL text."""
    return ltr(f"{left}/{right}")


def endpoint(host: object, port: object) -> str:
    """Isolate an ``IP:PORT`` endpoint."""
    return ltr(f"{host}:{port}")


def starts_rtl(text: str) -> bool:
    """Whether the first strong character of ``text`` is right-to-left.

    Used by tests to assert the line-start anchoring rule: every Arabic line
    must begin with an Arabic word (or an emoji followed by one).
    """
    for char in text:
        if char.isspace() or char in "🤖📖📊🔌🔑🌐🧠👮📋🗑️⚡🔓➕✏️🔀🔌🟢🟡🔴🔗✅⚠️❌⏳🕒📈🔁❗🔐🌍":
            continue
        if "\u0600" <= char <= "\u06FF" or "\u0750" <= char <= "\u077F":
            return True
        if char.isalpha():
            return False
    return False


def first_strong_char(text: str) -> str | None:
    """Return the first strong-directional character of a line, if any."""
    for char in text:
        if "\u0600" <= char <= "\u06FF" or "\u0750" <= char <= "\u077F":
            return char
        if char.isalpha():
            return char
    return None
