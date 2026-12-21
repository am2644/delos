"""Seed the local demo database with real Delos International data.

Showrooms, brands, featured models and service facts are taken from
https://www.delos-international.net (see DESIGN_SYSTEM.md).
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .catalog_utils import (
    VALID_PRICING_MODES,
    compose_search_text,
    default_subcategory,
    pricing_mode_for_subcategory,
)
from .models import CatalogItem, Showroom

SHOWROOMS = [
    Showroom(
        city="Erbil",
        name="Delos International — Erbil",
        address="Gulan Street, Opposite the Chamber of Commerce",
        phone="0750 200 1003",
        whatsapp_number="9647502001003",
        working_hours="Sat – Thu · 9:00 – 21:00",
        lat=36.1911,
        lng=44.0092,
    ),
    Showroom(
        city="Kirkuk",
        name="Delos International — Kirkuk",
        address="Arafa — opposite of Hi city",
        phone="0750 600 8200",
        whatsapp_number="9647506008200",
        working_hours="Sat – Thu · 9:00 – 22:00",
        lat=35.4667,
        lng=44.3950,
    ),
    Showroom(
        city="Sulaymaniyah",
        name="Delos International — Sulaymaniyah",
        address="Main street of Malik Mahmood — Near Kobane Bridge",
        phone="0772 665 6363",
        whatsapp_number="9647726656363",
        working_hours="Sat – Thu · 9:00 – 20:00",
        lat=35.5605,
        lng=45.4322,
    ),
    Showroom(
        city="Baghdad",
        name="Delos International — Baghdad",
        address="Karada street 7 — AL-Kasour",
        phone="0774 021 0099",
        whatsapp_number="9647740210099",
        working_hours="Sat – Thu · 10:00 – 19:00",
        lat=33.2965,
        lng=44.4239,
    ),
]

CATALOG_ITEMS = [
    # ---- Kitchens ----
    CatalogItem(
        name="Brera",
        brand="LUBE",
        category="Kitchen",
        style="Modern",
        description=(
            "A handleless island kitchen with warm oak fronts and generous stone worktops — "
            "LUBE's signature of quiet, engineered elegance."
        ),
        image_url="/images/catalog/brera.webp",
    ),
    CatalogItem(
        name="Classica Treia",
        brand="LUBE",
        category="Kitchen",
        style="Classic",
        description=(
            "Timeless framed cabinetry in rich walnut and cream, hand-finished in Treia — "
            "a classic Italian kitchen built for generations."
        ),
        image_url="/images/catalog/lube-classic.webp",
    ),
    CatalogItem(
        name="Linea Chiaro",
        brand="LUBE",
        category="Kitchen",
        style="Minimal",
        description=(
            "Light, architectural and pared-back: matte volumes, slim profiles and a seamless "
            "island for modern family living."
        ),
        image_url="/images/catalog/lube-chiaro.webp",
    ),
    CatalogItem(
        name="Maxima",
        brand="CREO",
        category="Kitchen",
        style="Modern",
        description=(
            "CREO's flagship composition — sculpted volumes, soft-touch lacquer and smart "
            "storage with an unmistakably Italian rhythm."
        ),
        image_url="/images/catalog/creo-maxima.webp",
    ),
    CatalogItem(
        name="Soul",
        brand="CREO",
        category="Kitchen",
        style="Minimal",
        description=(
            "Natural wood and dark stone in honest dialogue: a warm minimal kitchen from "
            "the Gruppo LUBE house of CREO."
        ),
        image_url="/images/catalog/creo-soul.webp",
    ),
    CatalogItem(
        name="Flora",
        brand="CREO",
        category="Kitchen",
        style="Classic",
        description=(
            "A contemporary take on the classic kitchen — walnut warmth, glass display "
            "tall units and refined bronze detailing."
        ),
        image_url="/images/catalog/creo-flora.webp",
    ),
    # ---- Wardrobes ----
    CatalogItem(
        name="Suite Walk-In",
        brand="FAER Ambienti",
        category="Wardrobe",
        style="Modern",
        description=(
            "A walk-in dressing room with open shelving, integrated lighting and bespoke "
            "organisation from Gruppo LUBE's wardrobe specialists."
        ),
        image_url="/images/catalog/faer-suite.webp",
    ),
    CatalogItem(
        name="Notte Bedroom & Wardrobe",
        brand="FAER Ambienti",
        category="Wardrobe",
        style="Classic",
        description=(
            "Bedroom and wardrobe ensemble in soft neutrals — bespoke cabinetry that turns "
            "storage into a calm daily ritual."
        ),
        image_url="/images/catalog/faer-notte.webp",
    ),
    # ---- Living ----
    CatalogItem(
        name="Dao Soft",
        brand="Frigerio",
        category="Living",
        style="Modern",
        description=(
            "Low, enveloping modular seating in velvet and leather — Frigerio's Dao Soft "
            "brings sculptural ease to the Italian living room."
        ),
        image_url="/images/catalog/frigerio-dao-soft.webp",
    ),
    CatalogItem(
        name="Ego Living",
        brand="Frigerio",
        category="Living",
        style="Classic",
        description=(
            "Timeless Brianza upholstery and warm wood case pieces — an elegant living "
            "collection handcrafted since 1938."
        ),
        image_url="/images/catalog/frigerio-ego.webp",
    ),
    CatalogItem(
        name="Aria Living",
        brand="Vittoria Frigerio",
        category="Living",
        style="Minimal",
        description=(
            "Contemporary luxury in its purest form: sumptuous yet simple silhouettes, "
            "precious materials and a light architectural presence."
        ),
        image_url="/images/catalog/vittoria-aria.webp",
    ),
    CatalogItem(
        name="George",
        brand="CANTORI",
        category="Living",
        style="Classic",
        description=(
            "Artisan statement pieces in metal and glass — CANTORI's George collection "
            "turns the living room into a gallery."
        ),
        image_url="/images/catalog/cantori-george.webp",
    ),
    CatalogItem(
        name="Penthouse Suite",
        brand="CANTORI",
        category="Living",
        style="Minimal",
        description=(
            "A complete living suite composed for high-rise living — clean lines, warm "
            "textures and CANTORI's unmistakable craft."
        ),
        image_url="/images/catalog/cantori-penthouse.webp",
    ),
]


def _prepare_catalog_item(item: CatalogItem) -> None:
    if not (item.subcategory or "").strip():
        item.subcategory = default_subcategory(item.category)
    if item.pricing_mode not in VALID_PRICING_MODES:
        item.pricing_mode = pricing_mode_for_subcategory(item.subcategory)
    if not item.gallery_images_json:
        item.gallery_images_json = [item.image_url] if item.image_url else []
    if not (item.search_text or "").strip():
        item.search_text = compose_search_text(
            name=item.name,
            brand=item.brand,
            category=item.category,
            style=item.style,
            subcategory=item.subcategory,
            description=item.description,
        )


def seed_database(db: Session) -> None:
    """Populate catalog + showrooms on first run (idempotent)."""
    if not db.scalar(select(func.count()).select_from(Showroom)):
        db.add_all([Showroom(**vars(s)) if isinstance(s, dict) else s for s in SHOWROOMS])
    if not db.scalar(select(func.count()).select_from(CatalogItem)):
        for item in CATALOG_ITEMS:
            _prepare_catalog_item(item)
        db.add_all(CATALOG_ITEMS)
    db.commit()
