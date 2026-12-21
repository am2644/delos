"""Tailored pricing guidance — Delos does not store or compute list prices."""

from __future__ import annotations

from typing import Any

from ..models import CatalogItem


def is_per_unit(item: CatalogItem) -> bool:
    return (getattr(item, "pricing_mode", None) or "per_sqm") == "per_unit"


def quote_guidance(item: CatalogItem) -> dict[str, Any]:
    if is_per_unit(item):
        basis = "its dimensions, finish and quantity"
    else:
        basis = "the space's area (m²), layout, finishes and installation requirements"
    return {
        "status": "quote_required",
        "pricing_mode": getattr(item, "pricing_mode", None) or "per_sqm",
        "catalog_item_id": item.id,
        "item_name": item.name,
        "brand": item.brand,
        "category": item.category,
        "subcategory": item.subcategory or "",
        "style": item.style,
        "message": (
            f"Delos does not publish list prices online. {item.brand} {item.name} is quoted "
            f"individually after a site survey and 3D design session, based on {basis}."
        ),
        "next_steps": [
            "Recommend viewing the catalog_card for design details.",
            "Invite the customer to a Delos showroom for a tailored quotation.",
        ],
    }
