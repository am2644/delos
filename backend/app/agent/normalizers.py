"""Canonical value normalization shared by tools, state schema, and analyzer."""

from __future__ import annotations

import re
from typing import Iterable, Optional

CATEGORY_ALIASES = {
    "kitchen": "Kitchen",
    "kitchens": "Kitchen",
    "مطبخ": "Kitchen",
    "المطبخ": "Kitchen",
    "مطابخ": "Kitchen",
    "چێشتخانە": "Kitchen",
    "wardrobe": "Wardrobe",
    "wardrobes": "Wardrobe",
    "closet": "Wardrobe",
    "closets": "Wardrobe",
    "dressing room": "Wardrobe",
    "خزائن": "Wardrobe",
    "خزانة": "Wardrobe",
    "جلوبەرگ": "Wardrobe",
    "living": "Living",
    "living room": "Living",
    "lounge": "Living",
    "sofa": "Living",
    "صالة": "Living",
    "دیوانخانە": "Living",
}

STYLE_ALIASES = {
    "modern": "Modern",
    "contemporary": "Modern",
    "مودرن": "Modern",
    "عصري": "Modern",
    "مۆدێرن": "Modern",
    "classic": "Classic",
    "classical": "Classic",
    "traditional": "Classic",
    "كلاسيك": "Classic",
    "کلاسیک": "Classic",
    "minimal": "Minimal",
    "minimalist": "Minimal",
    "minimalism": "Minimal",
    "مينيمال": "Minimal",
    "مینیمال": "Minimal",
}

BRAND_ALIASES = {
    "لوبي": "LUBE",
    "لوبێ": "LUBE",
    "كريو": "CREO",
    "کرێۆ": "CREO",
    "فريجيريو": "Frigerio",
    "فریجیریۆ": "Frigerio",
    "فاير": "FAER Ambienti",
    "فایەر": "FAER Ambienti",
    "فاير أمبينتي": "FAER Ambienti",
    "كانتوري": "CANTORI",
    "کانتۆری": "CANTORI",
    "vittoria": "Vittoria Frigerio",
    "فيتوريا": "Vittoria Frigerio",
}

VALID_CATEGORIES = {"Kitchen", "Wardrobe", "Living"}
VALID_STYLES = {"Modern", "Classic", "Minimal"}
VALID_BUDGET_TIERS = {"unknown", "standard", "premium", "luxury"}
VALID_STATUSES = {"new", "qualified", "hot", "vip"}

SUBCATEGORY_ALIASES = {
    "modern kitchens": "Modern Kitchens",
    "modern kitchen": "Modern Kitchens",
    "modern-kitchens": "Modern Kitchens",
    "classic kitchens": "Classic Kitchens",
    "classic kitchen": "Classic Kitchens",
    "classic-kitchens": "Classic Kitchens",
    "borgo antico kitchens": "Borgo Antico Kitchens",
    "borgo antico": "Borgo Antico Kitchens",
    "borgo-antico": "Borgo Antico Kitchens",
    "borgo-antico-kitchens": "Borgo Antico Kitchens",
    "modern living": "Modern Living",
    "modern style": "Modern Living",
    "modern-style": "Modern Living",
    "classic living": "Classic Living",
    "classic style": "Classic Living",
    "classic-style": "Classic Living",
    "bookcase": "Bookcases",
    "bookcases": "Bookcases",
    "bookcases with finishing sides": "Bookcases",
    "bookcases-with-finishing-sides": "Bookcases",
    "modular metal bookcases": "Bookcases",
    "modular-metal-bookcases": "Bookcases",
    "integrated living": "Integrated Living",
    "integrated living space": "Integrated Living",
    "integrated-living": "Integrated Living",
    "integrated-living-space": "Integrated Living",
    "partition": "Partitions",
    "partitions": "Partitions",
    "panelling": "Panelling",
    "paneling": "Panelling",
    "sideboard": "Sideboards",
    "sideboards": "Sideboards",
    "table": "Tables",
    "tables": "Tables",
    "dining table": "Tables",
    "dining tables": "Tables",
    "chair": "Chairs",
    "chairs": "Chairs",
    "chair / stool": "Chairs",
    "chairs / stools": "Chairs",
    "chairs and stools": "Chairs",
    "bench": "Benches",
    "benches": "Benches",
    "benchs": "Benches",
}
VALID_SUBCATEGORIES = frozenset(SUBCATEGORY_ALIASES.values()) | {
    "Kitchens",
    "Wardrobes",
    "Living",
    "General",
}


def _title_ascii(raw: str) -> str:
    return raw[:1].upper() + raw[1:] if raw.isascii() else raw


def normalize_category(value: str | None) -> str | None:
    if not value or not str(value).strip():
        return None
    raw = str(value).strip()
    return CATEGORY_ALIASES.get(raw.lower(), _title_ascii(raw))


def normalize_style(value: str | None) -> str | None:
    if not value or not str(value).strip():
        return None
    raw = str(value).strip()
    return STYLE_ALIASES.get(raw.lower(), _title_ascii(raw))


def normalize_subcategory(value: str | None) -> str | None:
    if not value or not str(value).strip():
        return None
    raw = str(value).strip()
    key = re.sub(r"\s+", " ", raw.lower())
    if key in SUBCATEGORY_ALIASES:
        return SUBCATEGORY_ALIASES[key]
    return _title_ascii(raw)


def canonical_subcategory_or_none(value: str | None) -> Optional[str]:
    normalized = normalize_subcategory(value)
    return normalized if normalized in VALID_SUBCATEGORIES else None


def normalize_brand(value: str | None, known_brands: Iterable[str]) -> str | None:
    if not value or not str(value).strip():
        return None
    raw = str(value).strip()
    if raw.lower() in BRAND_ALIASES:
        return BRAND_ALIASES[raw.lower()]
    known = {brand.strip().lower(): brand for brand in known_brands}
    return known.get(raw.lower(), raw)


def canonical_category_or_none(value: str | None) -> Optional[str]:
    normalized = normalize_category(value)
    return normalized if normalized in VALID_CATEGORIES else None


def canonical_style_or_none(value: str | None) -> Optional[str]:
    normalized = normalize_style(value)
    return normalized if normalized in VALID_STYLES else None


def normalize_budget_tier(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in VALID_BUDGET_TIERS:
        return raw
    if raw in {"high", "high-end", "mid-high", "premium-plus"}:
        return "premium"
    if raw in {"mid", "medium", "moderate", "entry"}:
        return "standard"
    if raw in {"ultra", "ultra-luxury", "ultra luxury", "vip"}:
        return "luxury"
    return "unknown"


def normalize_status(value: str | None) -> str:
    raw = (value or "").strip().lower()
    return raw if raw in VALID_STATUSES else "new"


def normalize_labels(value: object) -> list[str]:
    raw_labels: list = []
    if isinstance(value, str):
        raw_labels = value.replace(";", ",").split(",")
    elif isinstance(value, (list, tuple, set)):
        raw_labels = list(value)
    cleaned: list[str] = []
    for label in raw_labels:
        if label is None:
            continue
        text = str(label).strip().lower()
        if not text:
            continue
        text = "-".join(text.replace("_", " ").split())
        if text and text not in cleaned:
            cleaned.append(text[:40])
        if len(cleaned) >= 12:
            break
    return cleaned


_INTEREST_ALIASES = {
    "kitchen": "kitchen",
    "kitchens": "kitchen",
    "مطبخ": "kitchen",
    "المطبخ": "kitchen",
    "مطابخ": "kitchen",
    "چێشتخانە": "kitchen",
    "wardrobe": "wardrobe",
    "wardrobes": "wardrobe",
    "closet": "wardrobe",
    "closets": "wardrobe",
    "خزانة": "wardrobe",
    "خزانه": "wardrobe",
    "خزائن": "wardrobe",
    "جلوبەرگ": "wardrobe",
    "bookcase": "bookcase",
    "bookcases": "bookcase",
    "bookshelf": "bookcase",
    "bookshelves": "bookcase",
    "مكتبة": "bookcase",
    "مكتبه": "bookcase",
    "المكتبة": "bookcase",
    "کتێبخانە": "bookcase",
    "living": "living_room",
    "living room": "living_room",
    "living_room": "living_room",
    "lounge": "living_room",
    "living space": "living_room",
    "صالة": "living_room",
    "صاله": "living_room",
    "دیوانخانە": "living_room",
    "dining_table": "dining_table",
    "dining table": "dining_table",
    "dining tables": "dining_table",
    "tables": "dining_table",
    "table": "dining_table",
    "طاولة": "dining_table",
    "طاولات": "dining_table",
    "chair": "chairs",
    "chairs": "chairs",
    "stool": "chairs",
    "stools": "chairs",
    "كرسي": "chairs",
    "كراسي": "chairs",
    "flooring": "flooring",
    "floor": "flooring",
    "floors": "flooring",
    "أرضية": "flooring",
    "ارضية": "flooring",
    "ارضيه": "flooring",
    "full_home": "full_home",
    "full home": "full_home",
    "whole home": "full_home",
    "full house": "full_home",
    "full-house": "full_home",
    "sideboard": "sideboard",
    "sideboards": "sideboard",
    "partition": "partition",
    "partitions": "partition",
    "panelling": "panelling",
    "paneling": "panelling",
    "bench": "bench",
    "benches": "bench",
    "bedroom": "bedroom",
    "bedrooms": "bedroom",
}


def normalize_interest(value: str | None) -> str | None:
    if value is None:
        return None
    raw = str(value).strip().lower()
    if not raw:
        return None
    raw = re.sub(r"\s+", " ", raw)
    if raw in _INTEREST_ALIASES:
        return _INTEREST_ALIASES[raw]
    key = re.sub(r"[\s\-]+", "_", raw)
    key = re.sub(r"[^a-z0-9_]", "", key)
    if not key:
        return None
    return _INTEREST_ALIASES.get(key, key[:40]) or None


def normalize_interests(value: object) -> list[str]:
    raw_items: list = []
    if isinstance(value, str):
        raw_items = re.split(r"[,;|\n]+", value)
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    cleaned: list[str] = []
    for item in raw_items:
        interest = normalize_interest(None if item is None else str(item))
        if interest and interest not in cleaned:
            cleaned.append(interest)
        if len(cleaned) >= 20:
            break
    return cleaned


def normalize_cities(value: object) -> list[str]:
    raw_items: list = []
    if isinstance(value, str):
        raw_items = re.split(r"[,;|\n]+", value)
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        if item is None:
            continue
        text = re.sub(r"\s+", " ", str(item).strip().strip("\"'"))
        if not text:
            continue
        if text.isascii():
            text = text.title()
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text[:60])
        if len(cleaned) >= 20:
            break
    return cleaned
