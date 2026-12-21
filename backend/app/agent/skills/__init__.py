"""Reusable, domain-agnostic prompt skills (dialect/tone only, no business logic)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

FORBIDDEN_ARABIC_CHARS = set("چپگژڤۆێڵڕ")

# Sorani-exclusive markers for *input* detection only: colloquial Iraqi typing
# commonly uses چ/گ (شگد، گلي، باچر), so those must not block activation.
_SORANI_EXCLUSIVE_CHARS = set("ێۆڵڕە")

_KURDISH_WORDS = (
    "چێشتخانە",
    "سڵاو",
    "بەخێربێیت",
    "دەمەوێت",
    "چەند",
)

# Standard Arabic letters (Kurdish/Persian extensions live outside this range).
_ARABIC_LETTER_RE = re.compile(r"[ء-ي]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_URL_RE = re.compile(r"https?://\S+|www\.\S+")

# Deterministic output normalization for Iraqi Arabic turns (all nine letters
# in FORBIDDEN_ARABIC_CHARS map to their standard Arabic counterparts).
_OUTPUT_TRANSLATION = str.maketrans(
    {
        "چ": "ج",
        "گ": "ك",
        "پ": "ب",
        "ژ": "ز",
        "ڤ": "ف",
        "ۆ": "و",
        "ێ": "ي",
        "ڵ": "ل",
        "ڕ": "ر",
    }
)


def _has_kurdish_markers(message: str) -> bool:
    if any(char in _SORANI_EXCLUSIVE_CHARS for char in message):
        return True
    return any(word in message for word in _KURDISH_WORDS)


def should_activate_iraqi_dialect(message: str, locale: str | None = None) -> bool:
    """Return True when the turn should carry the Iraqi Arabic dialect skill."""
    text = message or ""
    if _has_kurdish_markers(text):
        return False
    if _ARABIC_LETTER_RE.search(text):
        return True
    if (locale or "").lower() == "ar":
        # Short/ambiguous replies (numbers, phone numbers, standalone brand
        # names) hold at most one Latin token; English sentences hold several.
        return len(_LATIN_WORD_RE.findall(text)) <= 1
    return False


@lru_cache(maxsize=16)
def load_dialect_skill(name: str = "iraqi_dialect") -> str:
    path = Path(__file__).resolve().parent / f"{name}.md"
    return path.read_text(encoding="utf-8").strip()


def sanitize_iraqi_arabic_output(text: str) -> str:
    """Normalize stray Persian/Kurdish letters to standard Arabic in Iraqi replies.

    URLs, Latin text, numbers, and Markdown are left intact.
    """
    if not text:
        return text
    parts: list[str] = []
    last = 0
    for match in _URL_RE.finditer(text):
        parts.append(text[last : match.start()].translate(_OUTPUT_TRANSLATION))
        parts.append(match.group(0))
        last = match.end()
    parts.append(text[last:].translate(_OUTPUT_TRANSLATION))
    return "".join(parts)
