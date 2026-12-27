"""Shared catalog metadata helpers (subcategory, pricing mode, search text)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CatalogItem

PER_UNIT_SUBCATEGORIES = frozenset(
    {
        "tables",
        "chairs",
        "benches",
        "sideboards",
        "sofas",
        "armchairs",
        "armchairs, pouffes & benches",
        "poufs",
        "stools",
        "coffee tables",
        "coffee tables & consoles",
        "consoles",
        "complements",
        "decorative cushions",
        "lighting",
        "mirrors",
        "home decoration",
        "vases",
        "decorative pictures",
        "rugs",
        "furnishings",
        "living furniture",
        "home fragrances",
        "beds",
        "night sets",
        "night tables",
        "bedroom furniture",
        "bed accessories",
        "outdoor sofas",
        "outdoor tables",
        "outdoor chairs",
        "outdoor armchairs",
        "outdoor coffee tables",
        "sun loungers",
        "outdoor furniture",
        "veranda & b&b furniture",
        "parure",
    }
)
VALID_PRICING_MODES = frozenset({"per_sqm", "per_unit"})
DEFAULT_SUBCATEGORY_BY_CATEGORY = {
    "Kitchen": "Kitchens",
    "Wardrobe": "Wardrobes",
    "Living": "Living",
    "Bedroom": "Bedroom",
    "Flooring": "Flooring",
    "Outdoor": "Outdoor",
}


def default_subcategory(category: str | None) -> str:
    return DEFAULT_SUBCATEGORY_BY_CATEGORY.get(category or "", "General")


def pricing_mode_for_subcategory(subcategory: str | None) -> str:
    normalized = (subcategory or "").strip().lower()
    return "per_unit" if normalized in PER_UNIT_SUBCATEGORIES else "per_sqm"


def compose_search_text(
    *,
    name: str,
    brand: str,
    category: str,
    style: str,
    subcategory: str = "",
    description: str = "",
    extra: str = "",
) -> str:
    parts = [name, brand, category, style, subcategory, description, extra]
    return " ".join(str(part).strip() for part in parts if part and str(part).strip())


def backfill_catalog_items(db: Session) -> int:
    """Fill new catalog columns on legacy/seed rows without overwriting rich data."""
    rows = db.scalars(select(CatalogItem)).all()
    changed = 0
    for row in rows:
        dirty = False
        if not (row.subcategory or "").strip():
            row.subcategory = default_subcategory(row.category)
            dirty = True
        if row.pricing_mode not in VALID_PRICING_MODES:
            row.pricing_mode = pricing_mode_for_subcategory(row.subcategory)
            dirty = True
        if not row.gallery_images_json:
            row.gallery_images_json = [row.image_url] if row.image_url else []
            dirty = True
        if not (row.search_text or "").strip():
            row.search_text = compose_search_text(
                name=row.name,
                brand=row.brand,
                category=row.category,
                style=row.style,
                subcategory=row.subcategory,
                description=row.description,
            )
            dirty = True
        if dirty:
            changed += 1
    if changed:
        db.commit()
    return changed
