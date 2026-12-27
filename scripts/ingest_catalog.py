#!/usr/bin/env python3
"""Ingest the scraped Delos brand catalogues into the Delos backend.

Reads ``catalog/catalog_items.jsonl`` (produced by ``scripts/scrape_cucine_lube.py``
and ``scripts/scrape_brands.py``) and:

1. copies each model's hero WebP plus up to 4 gallery WebPs (max 5 total) into
   ``frontend/public/images/catalog/``;
2. upserts the model into the ``catalog_items`` table (``CatalogItem``) with the
   rich English description, subcategory, pricing mode, search text and gallery
   images — preserving the existing Phase 1/2 seed items and contracts;
3. rebuilds the SQLite FTS5 ``catalog_fts`` index directly from ``CatalogItem``
   (equivalent to ``backend/scripts/reindex_catalog.py``).

Usage::

    python scripts/ingest_catalog.py
    python scripts/ingest_catalog.py --dry-run
    python scripts/ingest_catalog.py --skip-reindex
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, select  # noqa: E402

from app.agent.rag.indexer import rebuild_catalog_fts  # noqa: E402
from app.catalog_utils import (  # noqa: E402
    DEFAULT_SUBCATEGORY_BY_CATEGORY,
    VALID_PRICING_MODES,
    backfill_catalog_items,
    compose_search_text,
)
from app.database import Base, SessionLocal, engine, ensure_catalog_schema  # noqa: E402
from app.models import CatalogItem  # noqa: E402
from app.seed import seed_database  # noqa: E402

DEFAULT_CATALOG_DIR = PROJECT_ROOT / "catalog"
DEFAULT_FRONTEND_IMAGES_DIR = PROJECT_ROOT / "frontend" / "public" / "images" / "catalog"
VALID_CATEGORIES = {"Kitchen", "Wardrobe", "Living", "Bedroom", "Flooring", "Outdoor"}
VALID_STYLES = {"Modern", "Classic", "Minimal"}
MAX_GALLERY_IMAGES = 5  # hero + up to 4 additional gallery images


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest catalog/catalog_items.jsonl into Delos DB, gallery assets and FTS5."
    )
    parser.add_argument(
        "--catalog-dir",
        default=str(DEFAULT_CATALOG_DIR),
        help="Catalog output directory containing catalog_items.jsonl",
    )
    parser.add_argument(
        "--frontend-images-dir",
        default=str(DEFAULT_FRONTEND_IMAGES_DIR),
        help="Destination for WebP catalog assets served by the frontend",
    )
    parser.add_argument(
        "--skip-reindex",
        action="store_true",
        help="Do not rebuild catalog_fts after ingesting",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Validate and report without writing"
    )
    return parser.parse_args(argv)


def load_catalog_items(catalog_dir: Path) -> list[dict]:
    path = catalog_dir / "catalog_items.jsonl"
    if not path.exists():
        raise SystemExit(
            f"Missing {path}; run scripts/scrape_cucine_lube.py and "
            "scripts/scrape_brands.py first"
        )
    items: list[dict] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path}:{line_number}: invalid JSON ({exc})") from exc
    return items


def resolve_inside(base: Path, relative: str) -> Path:
    candidate = (base / relative).resolve()
    base_resolved = base.resolve()
    if candidate != base_resolved and base_resolved not in candidate.parents:
        raise ValueError(f"path escapes catalog directory: {relative}")
    return candidate


def validate_item(item: dict) -> list[str]:
    problems: list[str] = []
    required = (
        "name",
        "brand",
        "category",
        "style",
        "subcategory",
        "pricing_mode",
        "description",
        "image_url",
        "asset_filename",
        "hero_image",
    )
    for field in required:
        if item.get(field) in (None, ""):
            problems.append(f"missing {field}")
    if problems:
        return problems
    if item["category"] not in VALID_CATEGORIES:
        problems.append(f"invalid category {item['category']!r}")
    if item["style"] not in VALID_STYLES:
        problems.append(f"invalid style {item['style']!r}")
    if item["pricing_mode"] not in VALID_PRICING_MODES:
        problems.append(f"invalid pricing_mode {item['pricing_mode']!r}")
    if len(str(item["subcategory"])) > 80:
        problems.append("subcategory exceeds 80 chars")
    if len(str(item["name"])) > 120:
        problems.append("name exceeds 120 chars")
    if len(str(item["brand"])) > 60:
        problems.append("brand exceeds 60 chars")
    if len(str(item["category"])) > 40 or len(str(item["style"])) > 40:
        problems.append("category/style exceeds 40 chars")
    if len(str(item["image_url"])) > 300:
        problems.append("image_url exceeds 300 chars")
    if item.get("source_url") and len(str(item["source_url"])) > 300:
        problems.append("source_url exceeds 300 chars")
    if not str(item["image_url"]).startswith("/images/catalog/"):
        problems.append("image_url must be under /images/catalog/")
    asset_name = str(item["asset_filename"])
    if Path(asset_name).name != asset_name or not asset_name.lower().endswith(".webp"):
        problems.append("asset_filename must be a plain .webp filename")
    return problems


def copy_asset_atomic(source: Path, destination: Path) -> bool:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size == source.stat().st_size:
        if destination.read_bytes() == source.read_bytes():
            return False
    tmp = destination.with_name(destination.name + ".tmp")
    shutil.copyfile(source, tmp)
    os.replace(tmp, destination)
    return True


def collect_gallery_sources(
    catalog_dir: Path, item: dict, hero_source: Path
) -> list[Path]:
    sources = [hero_source]
    seen = {hero_source.resolve()}
    candidates = item.get("gallery_files") or []
    for relative in candidates:
        if not isinstance(relative, str) or not relative:
            continue
        try:
            path = resolve_inside(catalog_dir, relative)
        except ValueError:
            continue
        if not path.exists():
            continue
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        sources.append(resolved)
        if len(sources) >= MAX_GALLERY_IMAGES:
            break
    if len(sources) < MAX_GALLERY_IMAGES:
        for path in sorted(hero_source.parent.glob("*.webp")):
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            sources.append(resolved)
            if len(sources) >= MAX_GALLERY_IMAGES:
                break
    return sources[:MAX_GALLERY_IMAGES]


def assembled_gallery(
    catalog_dir: Path,
    item: dict,
    hero_source: Path,
    frontend_images_dir: Path,
) -> tuple[list[Path], list[str], list[Path]]:
    sources = collect_gallery_sources(catalog_dir, item, hero_source)
    hero_filename = str(item["asset_filename"])
    stem = Path(hero_filename).stem
    expected_names = [hero_filename] + [
        f"{stem}-g{index}.webp" for index in range(2, len(sources) + 1)
    ]
    destinations = [frontend_images_dir / name for name in expected_names]
    gallery_urls = [str(item["image_url"])] + [
        f"/images/catalog/{name}" for name in expected_names[1:]
    ]
    return sources, gallery_urls, destinations


def find_existing(db, item: dict) -> CatalogItem | None:
    brand = str(item["brand"]).strip()
    name = str(item["name"]).strip()
    category = str(item["category"]).strip()
    subcategory = str(item["subcategory"]).strip()
    base = (
        func.lower(CatalogItem.brand) == brand.lower(),
        func.lower(CatalogItem.name) == name.lower(),
        func.lower(CatalogItem.category) == category.lower(),
    )
    exact = db.scalars(
        select(CatalogItem).where(
            *base, func.lower(CatalogItem.subcategory) == subcategory.lower()
        )
    ).first()
    if exact is not None:
        return exact
    # Products can share a name across subcategories (e.g. CANTORI "Circe" chair /
    # lamp / mirror), so only adopt a legacy row that still carries the default
    # placeholder subcategory for its category.
    candidates = db.scalars(select(CatalogItem).where(*base)).all()
    if not candidates:
        return None
    placeholder = (DEFAULT_SUBCATEGORY_BY_CATEGORY.get(category) or "").strip().lower()
    for row in candidates:
        existing_sub = (row.subcategory or "").strip().lower()
        if existing_sub in ("", placeholder):
            return row
    return None


def apply_item_updates(
    row: CatalogItem,
    item: dict,
    *,
    search_text: str,
    gallery_urls: list[str],
) -> bool:
    changed = False
    values = {
        "style": item["style"],
        "subcategory": item["subcategory"],
        "pricing_mode": item["pricing_mode"],
        "description": item["description"],
        "search_text": search_text,
        "source_url": str(item.get("source_url") or ""),
        "image_url": item["image_url"],
        "gallery_images_json": gallery_urls,
    }
    for attribute, value in values.items():
        if getattr(row, attribute) != value:
            setattr(row, attribute, value)
            changed = True
    return changed


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    catalog_dir = Path(args.catalog_dir).expanduser().resolve()
    frontend_images_dir = Path(args.frontend_images_dir).expanduser().resolve()

    items = load_catalog_items(catalog_dir)
    print(f"Loaded {len(items)} catalog items from {catalog_dir / 'catalog_items.jsonl'}")

    counts: dict[str, Any] = {
        "validated": 0,
        "skipped_invalid": 0,
        "skipped_duplicate": 0,
        "skipped_missing_asset": 0,
        "inserted": 0,
        "updated": 0,
        "unchanged": 0,
        "hero_assets_copied": 0,
        "hero_assets_unchanged": 0,
        "gallery_assets_copied": 0,
        "gallery_assets_unchanged": 0,
    }
    errors: list[str] = []
    seen_keys: set[tuple[str, str, str, str]] = set()

    if not args.dry_run:
        Base.metadata.create_all(bind=engine)
        ensure_catalog_schema(engine)

    with SessionLocal() as db:
        if not args.dry_run:
            seed_database(db)

        for index, item in enumerate(items, 1):
            label = item.get("item_key") or item.get("name") or f"line {index}"
            problems = validate_item(item)
            if problems:
                counts["skipped_invalid"] += 1
                errors.append(f"{label}: {'; '.join(problems)}")
                continue

            key = (
                str(item["brand"]).strip().lower(),
                str(item["name"]).strip().lower(),
                str(item["category"]).strip().lower(),
                str(item["subcategory"]).strip().lower(),
            )
            if key in seen_keys:
                counts["skipped_duplicate"] += 1
                errors.append(
                    f"{label}: duplicate (brand, name, category, subcategory) in catalog file"
                )
                continue
            seen_keys.add(key)

            try:
                hero_source = resolve_inside(catalog_dir, item["hero_image"])
            except ValueError as exc:
                counts["skipped_invalid"] += 1
                errors.append(f"{label}: {exc}")
                continue
            if not hero_source.exists():
                counts["skipped_missing_asset"] += 1
                errors.append(f"{label}: missing hero image {item['hero_image']}")
                continue

            counts["validated"] += 1
            if args.dry_run:
                continue

            sources, gallery_urls, destinations = assembled_gallery(
                catalog_dir, item, hero_source, frontend_images_dir
            )

            if copy_asset_atomic(sources[0], destinations[0]):
                counts["hero_assets_copied"] += 1
            else:
                counts["hero_assets_unchanged"] += 1
            for source, destination in zip(sources[1:], destinations[1:]):
                if copy_asset_atomic(source, destination):
                    counts["gallery_assets_copied"] += 1
                else:
                    counts["gallery_assets_unchanged"] += 1

            expected_gallery_names = {destination.name for destination in destinations}
            stem = Path(str(item["asset_filename"])).stem
            for stale in frontend_images_dir.glob(f"{stem}-g*.webp"):
                if stale.name not in expected_gallery_names:
                    try:
                        stale.unlink()
                    except OSError:
                        pass

            search_text = str(item.get("search_text") or "").strip() or compose_search_text(
                name=item["name"],
                brand=item["brand"],
                category=item["category"],
                style=item["style"],
                subcategory=item["subcategory"],
                description=item["description"],
            )

            existing = find_existing(db, item)
            if existing is None:
                db.add(
                    CatalogItem(
                        name=item["name"],
                        brand=item["brand"],
                        category=item["category"],
                        style=item["style"],
                        subcategory=item["subcategory"],
                        pricing_mode=item["pricing_mode"],
                        description=item["description"],
                        search_text=search_text,
                        source_url=str(item.get("source_url") or ""),
                        image_url=item["image_url"],
                        gallery_images_json=gallery_urls,
                    )
                )
                counts["inserted"] += 1
            else:
                if apply_item_updates(
                    existing,
                    item,
                    search_text=search_text,
                    gallery_urls=gallery_urls,
                ):
                    counts["updated"] += 1
                else:
                    counts["unchanged"] += 1

            if index % 25 == 0:
                db.commit()

        if not args.dry_run:
            db.commit()
            backfilled = backfill_catalog_items(db)
            total_rows = db.scalar(select(func.count()).select_from(CatalogItem)) or 0
        else:
            backfilled = 0
            total_rows = 0

    print("Ingest summary:")
    for key_name, value in counts.items():
        print(f"  {key_name}: {value}")
    if not args.dry_run:
        print(f"  catalog_items_rows: {total_rows}")
        print(f"  backfilled_legacy_rows: {backfilled}")
        print(f"  frontend_images_dir: {frontend_images_dir}")
    if errors:
        print(f"  warnings ({len(errors)}):")
        for message in errors[:20]:
            print(f"    - {message}")
        if len(errors) > 20:
            print(f"    ... and {len(errors) - 20} more")

    if args.dry_run:
        return 0 if not errors else 1

    if args.skip_reindex:
        print("Skipping catalog_fts rebuild (--skip-reindex).")
        return 0 if not errors else 1

    with SessionLocal() as db:
        info = rebuild_catalog_fts(db)
    print(f"catalog_fts rebuilt: {info}")
    parity_ok = (
        info["catalog_items"] == info["fts_rows"] == info["distinct_fts_rows"]
        and info["duplicates"] == 0
        and info["missing"] == 0
        and info["extra"] == 0
    )
    if not parity_ok:
        print("WARNING: catalog_fts parity check failed")
        return 1
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
