#!/usr/bin/env python3
"""Scrape the Cucine LUBE English catalogue into a structured ``catalog/`` tree.

The scraper is polite (configurable delays, retries, limited concurrency) and
resumable (completed models are reused unless ``--force`` is passed).

Output layout::

    catalog/
    ├── manifest.json
    ├── catalog_items.jsonl
    ├── errors.log
    └── cucine-lube/
        └── <category>/<subcategory>/<model>/
            ├── metadata.json
            ├── description.md
            └── images/
                ├── 01_hero.webp
                ├── 02_gallery.webp
                └── ...

Usage::

    python scripts/scrape_cucine_lube.py
    python scripts/scrape_cucine_lube.py --models brera,sideboards --max-gallery 2
    python scripts/scrape_cucine_lube.py --force
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "catalog"

SITE_ORIGIN = "https://www.cucinelube.it"
SITE_EN = f"{SITE_ORIGIN}/en/"
SITEMAP_EN = f"{SITE_ORIGIN}/sitemap-en.xml"
SITE_SLUG = "cucine-lube"
BRAND = "LUBE"
SCRAPER_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0"
DEFAULT_USER_AGENT = (
    "DelosCatalogBot/1.0 (+https://www.delos-international.net; polite catalog ingestion)"
)
DEFAULT_MAX_IMAGE_DIM = 1920
DEFAULT_WEBP_QUALITY = 82
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
EXCLUDED_MODEL_SLUG_PREFIXES = (
    "doors-materials",
    "openings-",
    "plinths-",
    "let-yourself-be-inspired",
    "type-",
)

KITCHEN_SUBCATEGORIES = [
    {
        "category_slug": "kitchens",
        "category_label": "Kitchens",
        "delos_category": "Kitchen",
        "subcategory_slug": "modern",
        "subcategory_label": "Modern Kitchens",
        "source_section": "modern-kitchens",
        "style": "Modern",
        "fallback_models": [
            "materia",
            "nexa",
            "brera",
            "shade-lab",
            "clover",
            "immagina",
            "ready",
            "creativa",
            "gallery",
            "luna",
            "round",
            "unica",
        ],
    },
    {
        "category_slug": "kitchens",
        "category_label": "Kitchens",
        "delos_category": "Kitchen",
        "subcategory_slug": "classic",
        "subcategory_label": "Classic Kitchens",
        "source_section": "classic-kitchens",
        "style": "Classic",
        "fallback_models": [
            "agnese-style",
            "claudia",
            "flavour",
            "laura",
            "pantheon",
            "provenza",
            "veronica",
        ],
    },
    {
        "category_slug": "kitchens",
        "category_label": "Kitchens",
        "delos_category": "Kitchen",
        "subcategory_slug": "borgo-antico",
        "subcategory_label": "Borgo Antico Kitchens",
        "source_section": "borgo-antico-kitchens",
        "style": "Classic",
        "fallback_models": ["anita", "beatrice", "elena", "luisa", "onelia", "rebecca"],
    },
]

LIVING_PAGES = {
    "modern-style": {
        "subcategory_slug": "modern",
        "subcategory_label": "Modern",
        "style": "Modern",
        "display_name": "Modern Style",
    },
    "classic-style": {
        "subcategory_slug": "classic",
        "subcategory_label": "Classic",
        "style": "Classic",
        "display_name": "Classic Style",
    },
    "bookcases-with-finishing-sides": {
        "subcategory_slug": "bookcases",
        "subcategory_label": "Bookcases",
        "style": "Modern",
        "display_name": "Bookcases with Finishing Sides",
    },
    "modular-metal-bookcases": {
        "subcategory_slug": "bookcases",
        "subcategory_label": "Bookcases",
        "style": "Modern",
        "display_name": "Modular Metal Bookcases",
    },
    "integrated-living-space": {
        "subcategory_slug": "integrated-living",
        "subcategory_label": "Integrated Living",
        "style": "Modern",
        "display_name": "Integrated Living Space",
    },
    "partitions": {
        "subcategory_slug": "partitions",
        "subcategory_label": "Partitions",
        "style": "Modern",
        "display_name": "Partitions",
    },
    "panelling": {
        "subcategory_slug": "panelling",
        "subcategory_label": "Panelling",
        "style": "Modern",
        "display_name": "Panelling",
    },
    "sideboards": {
        "subcategory_slug": "sideboards",
        "subcategory_label": "Sideboards",
        "style": "Modern",
        "display_name": "Sideboards",
    },
}
FURNITURE_SUBCATEGORIES = [
    {
        "category_slug": "furniture",
        "category_label": "Tables & Chairs",
        "delos_category": "Living",
        "subcategory_slug": "tables",
        "subcategory_label": "Tables",
        "source_section": "tables-and-chairs/tables",
    },
    {
        "category_slug": "furniture",
        "category_label": "Tables & Chairs",
        "delos_category": "Living",
        "subcategory_slug": "chairs",
        "subcategory_label": "Chairs",
        "source_section": "tables-and-chairs/chairs",
    },
]

FILTER_LABEL_EN = {
    "Allungabili": "Extendable",
    "Fissi": "Fixed",
    "Benchs": "Bench",
    "Chairs / Stools": "Chair / Stool",
    "Impiallacciato": "Veneered",
    "Alluminio laccato opaco": "Matt lacquered aluminium",
}

MATERIAL_PHRASES = {
    "Alluminio laccato opaco": "matt lacquered aluminium",
    "Veneered with metal structure": "a veneer and metal structure",
    "Impiallacciato": "veneer",
    "Laminated with metal legs": "laminate with metal legs",
    "Metal": "metal",
    "Wood structure": "a wood structure",
    "Wood and metal structure": "a wood and metal structure",
    "Metal structure": "a metal structure",
    "Glass with metal structure": "glass with a metal structure",
    "Wood/Lacquered": "wood and lacquered finishes",
    "Plastic material": "plastic material",
    "Covered/Padded": "covered and padded upholstery",
}


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = value.replace("\xa0", " ")
    text = " ".join(text.split())
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return text.strip()


def clean_source_text(value: str | None) -> str:
    """Cleaned prose from the site, including the site's ``p rotagonists`` typo."""
    text = clean_text(value)
    text = text.replace("p rotagonists", "protagonists")
    return text


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug or "model"


def titlecase_name(value: str) -> str:
    small = {"a", "an", "and", "for", "in", "of", "on", "the", "to", "with"}
    words = []
    for index, word in enumerate(clean_text(value).split(" ")):
        if not word:
            continue
        if index > 0 and word.lower() in small:
            words.append(word.lower())
        else:
            words.append(word[:1].upper() + word[1:])
    return " ".join(words)


def shorten(value: str, limit: int = 340) -> str:
    text = clean_text(value)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "..."


def first_sentence(value: str, limit: int = 280) -> str:
    text = clean_source_text(value)
    if not text:
        return ""
    match = re.match(r"(.+?[.!?])(?:\s|$)", text)
    sentence = match.group(1) if match else text
    if len(sentence) > limit:
        sentence = sentence[:limit].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."
    return sentence


def ensure_period(value: str) -> str:
    text = clean_text(value)
    if text and text[-1] not in ".!?":
        text += "."
    return text


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def parse_asset_filename(cat: str, sub: str, slug: str) -> str:
    return f"lube-{cat}-{sub}-{slug}.webp"


def model_rel_dir(cat: str, sub: str, slug: str) -> str:
    return f"{SITE_SLUG}/{cat}/{sub}/{slug}"


class ErrorLog:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def log(self, stage: str, url: str, message: str) -> None:
        line = f"{utc_now_iso()}\t{stage}\t{url}\t{clean_text(message)}\n"
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        print(f"  ! {stage}: {url} -> {message}", file=sys.stderr)

    def line_count(self) -> int:
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                return sum(1 for line in handle if line.strip())
        except OSError:
            return 0

    def summary(self) -> dict:
        entries = errors = duplicates = 0
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    entries += 1
                    stage = line.split("\t", 2)[1] if "\t" in line else ""
                    if stage == "duplicate":
                        duplicates += 1
                    else:
                        errors += 1
        except OSError:
            pass
        return {"entries": entries, "errors": errors, "duplicates": duplicates}


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def request_with_retries(
    client: httpx.Client,
    url: str,
    *,
    retries: int,
    backoff: float,
) -> httpx.Response:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = client.get(url)
        except httpx.HTTPError as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(backoff * (2 ** attempt))
                continue
            raise
        if response.status_code in RETRYABLE_STATUS and attempt < retries:
            delay = backoff * (2 ** attempt)
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    delay = max(delay, float(retry_after))
                except ValueError:
                    pass
            time.sleep(delay)
            continue
        return response
    raise last_error or RuntimeError(f"request failed: {url}")


def fetch_soup(
    client: httpx.Client,
    url: str,
    error_log: ErrorLog,
    args: argparse.Namespace,
) -> BeautifulSoup | None:
    try:
        response = request_with_retries(
            client, url, retries=args.retries, backoff=args.backoff
        )
    except Exception as exc:  # noqa: BLE001 - log and continue scraping
        error_log.log("page", url, f"request failed: {exc}")
        if args.page_delay > 0:
            time.sleep(args.page_delay)
        return None
    if args.page_delay > 0:
        time.sleep(args.page_delay)
    if response.status_code != 200:
        error_log.log("page", url, f"HTTP {response.status_code}")
        return None
    try:
        return BeautifulSoup(response.text, "html.parser")
    except Exception as exc:  # noqa: BLE001
        error_log.log("page", url, f"parse failed: {exc}")
        return None


def fetch_sitemap_url_count(
    client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
) -> int | None:
    try:
        response = request_with_retries(
            client, SITEMAP_EN, retries=max(0, args.retries - 1), backoff=args.backoff
        )
        if response.status_code == 200:
            return len(re.findall(r"<loc>", response.text))
        error_log.log("sitemap", SITEMAP_EN, f"HTTP {response.status_code}")
    except Exception as exc:  # noqa: BLE001
        error_log.log("sitemap", SITEMAP_EN, f"request failed: {exc}")
    return None


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def discover_kitchen_models(
    client: httpx.Client,
    subcfg: dict,
    args: argparse.Namespace,
    error_log: ErrorLog,
) -> list[dict]:
    url = urljoin(SITE_EN, f"{subcfg['source_section']}/")
    soup = fetch_soup(client, url, error_log, args)
    models: list[dict] = []
    if soup is not None:
        section = soup.find("section", class_="gb-section-lista-modelli-2026")
        if section is not None:
            pattern = re.compile(
                rf"^/en/{re.escape(subcfg['source_section'])}/([^/]+)/?$"
            )
            seen: set[str] = set()
            for anchor in section.find_all("a", href=True):
                match = pattern.match(anchor["href"].strip())
                if not match:
                    continue
                slug = match.group(1)
                if slug.startswith(EXCLUDED_MODEL_SLUG_PREFIXES) or slug in seen:
                    continue
                seen.add(slug)
                models.append(
                    {
                        "slug": slug,
                        "index_label": clean_text(anchor.get_text(" ", strip=True))[:160],
                    }
                )
    if not models:
        error_log.log("discover", url, "no models found in index; using fallback list")
        models = [
            {"slug": slug, "index_label": ""} for slug in subcfg["fallback_models"]
        ]
    return models


def discover_living_pages(
    client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
) -> list[dict]:
    url = urljoin(SITE_EN, "living-area/")
    soup = fetch_soup(client, url, error_log, args)
    pages: list[dict] = []
    if soup is not None:
        section = soup.find("section", class_="gb-section-lista-living")
        if section is not None:
            seen: set[str] = set()
            for anchor in section.find_all("a", href=True):
                match = re.match(r"^/en/living-area/([^/]+)/?$", anchor["href"].strip())
                if not match:
                    continue
                slug = match.group(1)
                if slug in seen or slug not in LIVING_PAGES:
                    continue
                seen.add(slug)
                pages.append(
                    {
                        "slug": slug,
                        "label": clean_text(anchor.get_text(" ", strip=True))[:160],
                    }
                )
    if not pages:
        error_log.log("discover", url, "no living pages found; using fallback list")
        pages = [
            {"slug": slug, "label": cfg["display_name"]}
            for slug, cfg in LIVING_PAGES.items()
        ]
    return pages


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def parse_photo_anchor(anchor: Any, base_url: str) -> dict | None:
    href = (anchor.get("href") or "").strip()
    if not href or href.startswith("#"):
        return None
    absolute = urljoin(base_url, href)
    title_html = anchor.get("data-title") or ""
    caption = (
        clean_text(BeautifulSoup(title_html, "html.parser").get_text(" ", strip=True))
        if title_html
        else ""
    )
    width = height = None
    size = anchor.get("data-size") or ""
    match = re.match(r"(\d+)\s*x\s*(\d+)", size)
    if match:
        width, height = int(match.group(1)), int(match.group(2))
    return {
        "source_url": absolute,
        "caption": caption,
        "source_width": width,
        "source_height": height,
    }


def dedupe_photos(photos: list[dict]) -> list[dict]:
    seen: set[str] = set()
    unique: list[dict] = []
    for photo in photos:
        url = photo.get("source_url")
        if not url or url in seen:
            continue
        seen.add(url)
        unique.append(photo)
    return unique


def make_image_plan(
    hero: dict | None,
    gallery: list[dict],
    max_gallery: int | None,
) -> list[dict]:
    plan: list[dict] = []
    seen: set[str] = set()
    if hero and hero.get("source_url") not in seen:
        seen.add(hero["source_url"])
        plan.append({**hero, "filename": "01_hero.webp", "role": "hero"})
    gallery_added = 0
    for photo in gallery:
        url = photo.get("source_url")
        if not url or url in seen:
            continue
        if max_gallery is not None and gallery_added >= max_gallery:
            break
        seen.add(url)
        gallery_added += 1
        index = len(plan) + 1
        plan.append(
            {
                **photo,
                "filename": f"{index:02d}_gallery.webp",
                "role": "gallery",
            }
        )
    return plan


def parse_model_heading(soup: BeautifulSoup, fallback: str) -> tuple[str, str]:
    h1 = soup.find("h1")
    if h1 is not None:
        span = h1.find("span")
        collection = clean_text(span.get_text(" ", strip=True)) if span else ""
        fragments: list[str] = []
        for child in h1.children:
            if getattr(child, "name", None) == "span":
                continue
            fragments.append(str(child))
        name = clean_text(
            BeautifulSoup("".join(fragments), "html.parser").get_text(" ", strip=True)
        )
        if name:
            return name, collection
        full = clean_text(h1.get_text(" ", strip=True))
        if collection and full.endswith(collection):
            name = clean_text(full[: -len(collection)])
            if name:
                return name, collection
        if full:
            return full, collection
    breadcrumb = soup.find("section", class_="gb-section-breadcrumb")
    if breadcrumb is not None and breadcrumb.find_all("li"):
        name = clean_text(breadcrumb.find_all("li")[-1].get_text(" ", strip=True))
        if name:
            return name, ""
    return titlecase_name(fallback), ""


def extract_documents(scope: Any, base_url: str) -> list[dict]:
    documents: list[dict] = []
    seen: set[str] = set()
    if scope is None:
        return documents
    for anchor in scope.find_all("a", href=True):
        href = anchor.get("href") or ""
        if ".pdf" not in href.lower():
            continue
        absolute = urljoin(base_url, href)
        if absolute in seen:
            continue
        seen.add(absolute)
        title = clean_text(anchor.get_text(" ", strip=True))
        if not title:
            title = Path(urlparse(href).path).name
        if title.lower() in {"view pdfs", "close"}:
            continue
        documents.append({"title": title, "url": absolute})
    return documents


def extract_finish_and_opening(info: Any) -> tuple[str, str]:
    finish = ""
    opening = ""
    if info is None:
        return finish, opening
    for h2 in info.find_all("h2"):
        small = h2.find("small")
        if small is None:
            continue
        if "finish" not in clean_text(small.get_text(" ", strip=True)).lower():
            continue
        full = clean_text(h2.get_text(" ", strip=True))
        small_text = clean_text(small.get_text(" ", strip=True))
        rest = clean_text(full[len(small_text):]) if full.lower().startswith(small_text.lower()) else full
        if rest:
            finish = rest
            break
    info_text = clean_text(info.get_text(" ", strip=True))
    match = re.search(r"to choose from:\s*([^.]+)\.", info_text, flags=re.IGNORECASE)
    if match:
        opening = clean_text(match.group(1))
    else:
        match = re.search(
            r"Discover the different ([^.]+?) to choose from", info_text, flags=re.IGNORECASE
        )
        if match:
            opening = clean_text(match.group(1))
    return finish, opening


def kitchen_summary(
    name: str,
    style: str,
    collection: str,
    finish: str,
    subcategory_label: str,
    meta_description: str,
) -> str:
    if meta_description and len(meta_description) >= 20:
        return ensure_period(meta_description)
    family = collection or re.sub(
        r"\s*Kitchens?$", "", subcategory_label, flags=re.IGNORECASE
    )
    parts = [f"LUBE {name} is a {style.lower()} kitchen model"]
    if family:
        suffix = "" if family.lower().endswith("collection") else " collection"
        parts.append(f" from the {family}{suffix}")
    if finish:
        parts.append(f", with a {finish.lower()} finish")
    parts.append(".")
    return "".join(parts)


def build_description_document(
    *,
    heading: str,
    facts: list[str],
    body: str,
    documents: list[dict],
    source_url: str,
    extra_lines: list[str] | None = None,
) -> str:
    lines = [f"# {heading}", ""]
    if facts:
        lines.append(" · ".join(facts))
        lines.append("")
    if body:
        lines.append(body)
        lines.append("")
    if extra_lines:
        for line in extra_lines:
            lines.append(line)
            lines.append("")
    if documents:
        lines.append("## Documents")
        for document in documents:
            lines.append(f"- [{document['title']}]({document['url']})")
        lines.append("")
    lines.append(f"Source: {source_url}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Draft builders (metadata + image plan + markdown before downloading images)
# ---------------------------------------------------------------------------


def base_delos_block(
    *,
    delos_name: str,
    delos_category: str,
    style: str,
    description: str,
    cat: str,
    sub: str,
    slug: str,
) -> dict:
    asset_filename = parse_asset_filename(cat, sub, slug)
    return {
        "name": delos_name,
        "brand": BRAND,
        "category": delos_category,
        "style": style,
        "description": shorten(description, 340),
        "asset_filename": asset_filename,
        "image_url": f"/images/catalog/{asset_filename}",
    }


def build_kitchen_draft(
    soup: BeautifulSoup,
    url: str,
    slug: str,
    subcfg: dict,
    discovered: dict,
    args: argparse.Namespace,
) -> dict:
    name, collection = parse_model_heading(soup, slug)
    meta_tag = soup.find("meta", attrs={"name": "description"})
    meta_description = clean_text(meta_tag.get("content") or "") if meta_tag else ""

    info = soup.find("section", class_="gb-section-infomodello")
    finish, opening = extract_finish_and_opening(info)
    documents = extract_documents(info, url)
    if not documents:
        documents = extract_documents(soup.find("main"), url)

    hero_section = soup.find("section", class_="gb-section-hero-modello")
    hero_photo = None
    hero_video = None
    hero_source = "hero_anchor"
    if hero_section is not None:
        anchor = hero_section.find("a", attrs={"data-type": "foto"})
        if anchor is not None:
            hero_photo = parse_photo_anchor(anchor, url)
        if hero_photo is None:
            video = hero_section.find("video")
            if video is not None:
                source = video.find("source")
                if source is not None and source.get("src"):
                    hero_video = urljoin(url, source["src"])

    gallery_section = soup.find("section", class_="gb-section-gallery-modello")
    gallery_photos: list[dict] = []
    if gallery_section is not None:
        for anchor in gallery_section.find_all("a", attrs={"data-type": "foto"}):
            photo = parse_photo_anchor(anchor, url)
            if photo is not None:
                gallery_photos.append(photo)
    gallery_photos = dedupe_photos(gallery_photos)

    if hero_photo is None and gallery_photos:
        hero_photo = gallery_photos[0]
        gallery_photos = gallery_photos[1:]
        hero_source = "gallery_fallback"
    if hero_photo is None and not gallery_photos:
        og_image = soup.find("meta", attrs={"property": "og:image"}) or soup.find(
            "meta", attrs={"name": "twitter:image"}
        )
        if og_image is not None and og_image.get("content"):
            hero_photo = {
                "source_url": urljoin(url, og_image["content"]),
                "caption": name,
                "source_width": None,
                "source_height": None,
            }
            hero_source = "og_image_fallback"

    max_gallery = args.max_gallery or None
    plan = make_image_plan(hero_photo, gallery_photos, max_gallery)

    style = subcfg["style"]
    summary = kitchen_summary(
        name=name,
        style=style,
        collection=collection,
        finish=finish,
        subcategory_label=subcfg["subcategory_label"],
        meta_description=meta_description,
    )

    rel_dir = model_rel_dir(subcfg["category_slug"], subcfg["subcategory_slug"], slug)
    facts = ["**Brand:** LUBE", "**Category:** Kitchen", f"**Style:** {style}"]
    if collection:
        facts.append(f"**Collection:** {collection}")
    if finish:
        facts.append(f"**Finish:** {finish}")
    extra_lines = []
    if opening:
        extra_lines.append(f"**Opening systems:** {opening}.")
    if hero_video:
        extra_lines.append(f"**Hero video:** {hero_video}")
    description_md = build_description_document(
        heading=f"LUBE {name} — {style} Kitchen",
        facts=facts,
        body=summary,
        documents=documents,
        source_url=url,
        extra_lines=extra_lines,
    )

    metadata = {
        "schema_version": SCHEMA_VERSION,
        "source": "cucinelube",
        "source_url": url,
        "source_section": subcfg["source_section"],
        "scraped_at": utc_now_iso(),
        "status": "pending",
        "slug": slug,
        "name": name,
        "brand": BRAND,
        "catalog_category": subcfg["category_slug"],
        "catalog_subcategory": subcfg["subcategory_slug"],
        "category_label": subcfg["category_label"],
        "subcategory_label": subcfg["subcategory_label"],
        "delos_category": subcfg["delos_category"],
        "style": style,
        "collection": collection or None,
        "finish": finish or None,
        "opening_systems": opening or None,
        "hero_video": hero_video,
        "hero_source": hero_source,
        "index_label": discovered.get("index_label") or None,
        "summary": summary,
        "description_file": "description.md",
        "documents": documents,
        "model_dir": rel_dir,
        "delos": base_delos_block(
            delos_name=name,
            delos_category=subcfg["delos_category"],
            style=style,
            description=summary,
            cat=subcfg["category_slug"],
            sub=subcfg["subcategory_slug"],
            slug=slug,
        ),
    }
    return {"metadata": metadata, "image_plan": plan, "description_md": description_md}


def build_living_draft(
    soup: BeautifulSoup,
    url: str,
    slug: str,
    discovered: dict,
    args: argparse.Namespace,
) -> dict | None:
    cfg = LIVING_PAGES.get(slug)
    if cfg is None:
        return None
    section = soup.find("section", class_="gb-section-dettaglio-living")
    title = ""
    paragraphs: list[str] = []
    photos: list[dict] = []
    if section is not None:
        h2 = section.find("h2")
        if h2 is not None:
            title = clean_text(h2.get_text(" ", strip=True))
        for wrapper in section.select(".gb-text-wrapper"):
            for paragraph in wrapper.find_all("p"):
                text = clean_source_text(paragraph.get_text(" ", strip=True))
                if text and text not in paragraphs:
                    paragraphs.append(text)
        for anchor in section.find_all("a", attrs={"data-type": "foto"}):
            photo = parse_photo_anchor(anchor, url)
            if photo is not None:
                photos.append(photo)
    photos = dedupe_photos(photos)

    display_name = cfg["display_name"]
    style = cfg["style"]
    max_gallery = args.max_gallery or None
    plan = make_image_plan(photos[0] if photos else None, photos[1:], max_gallery)

    specific = paragraphs[-1] if len(paragraphs) > 1 else (paragraphs[0] if paragraphs else "")
    sentence = first_sentence(specific, limit=240)
    base = (
        f"LUBE {display_name}: {style.lower()} living solution from the "
        "Living LUBE collection."
    )
    summary = shorten(f"{base} {sentence}".strip(), 360) if sentence else base

    rel_dir = model_rel_dir("living", cfg["subcategory_slug"], slug)
    facts = [
        "**Brand:** LUBE",
        "**Category:** Living",
        f"**Style:** {style}",
        "**Collection:** Living LUBE",
    ]
    description_md = build_description_document(
        heading=f"LUBE {display_name} — Living Area",
        facts=facts,
        body="\n\n".join(paragraphs) if paragraphs else summary,
        documents=[],
        source_url=url,
        extra_lines=[f"**Gallery:** {len(plan)} high-resolution images."] if plan else None,
    )

    metadata = {
        "schema_version": SCHEMA_VERSION,
        "source": "cucinelube",
        "source_url": url,
        "source_section": "living-area",
        "scraped_at": utc_now_iso(),
        "status": "pending",
        "slug": slug,
        "name": display_name,
        "brand": BRAND,
        "catalog_category": "living",
        "catalog_subcategory": cfg["subcategory_slug"],
        "category_label": "Living area",
        "subcategory_label": cfg["subcategory_label"],
        "delos_category": "Living",
        "style": style,
        "source_heading": title or None,
        "index_label": discovered.get("label") or None,
        "summary": summary,
        "description_file": "description.md",
        "documents": [],
        "model_dir": rel_dir,
        "delos": base_delos_block(
            delos_name=display_name,
            delos_category="Living",
            style=style,
            description=summary,
            cat="living",
            sub=cfg["subcategory_slug"],
            slug=slug,
        ),
    }
    return {"metadata": metadata, "image_plan": plan, "description_md": description_md}


def parse_furniture_items(
    soup: BeautifulSoup, page_url: str, cfg: dict
) -> list[dict]:
    filter_maps: dict[str, dict[str, str]] = {}
    for checkbox in soup.select("input[type=checkbox]"):
        name = checkbox.get("name")
        value = checkbox.get("value")
        if not name or not value:
            continue
        label = soup.find("label", attrs={"for": checkbox.get("id")})
        text = clean_text(label.get_text(" ", strip=True)) if label else value
        filter_maps.setdefault(name, {})[value] = text
    tipologia = filter_maps.get("tipologia[]", {})
    materiale = filter_maps.get("materiale[]", {})
    elementi = filter_maps.get("elementi[]", {})

    items: list[dict] = []
    used_slugs: set[str] = set()
    for anchor in soup.select("a.gb-tavsedie"):
        image = anchor.find("img")
        if image is None:
            continue
        image_src = image.get("src") or image.get("data-src") or ""
        if not image_src:
            continue
        description_el = anchor.find(class_="gb-description")
        raw_name = clean_text(
            description_el.get_text(" ", strip=True) if description_el else anchor.get_text(" ", strip=True)
        )
        if not raw_name:
            continue
        pdf_href = anchor.get("href") or ""
        try:
            filter_ids = [str(value) for value in json.loads(anchor.get("data-filtri") or "[]")]
        except (json.JSONDecodeError, TypeError):
            filter_ids = []

        style = None
        for value in filter_ids:
            if value in tipologia and tipologia[value] in {"Classic", "Modern"}:
                style = tipologia[value]
                break
        if style is None:
            style = "Modern"

        materials = [materiale[value] for value in filter_ids if value in materiale]
        elements = [elementi[value] for value in filter_ids if value in elementi]

        if cfg["subcategory_slug"] == "tables":
            kind = "table"
        else:
            is_bench = any(element.lower().startswith("bench") for element in elements)
            kind = "bench" if is_bench else "chair"

        slug_source = Path(urlparse(pdf_href).path).stem or Path(urlparse(image_src).path).stem
        slug = slugify(slug_source or raw_name)
        if slug in used_slugs:
            suffix = 2
            while f"{slug}-{suffix}" in used_slugs:
                suffix += 1
            slug = f"{slug}-{suffix}"
        used_slugs.add(slug)

        documents = []
        if pdf_href:
            documents.append(
                {"title": "Technical sheet", "url": urljoin(page_url, pdf_href)}
            )

        items.append(
            {
                "raw_name": raw_name,
                "slug": slug,
                "style": style,
                "kind": kind,
                "materials": materials,
                "elements": elements,
                "filter_ids": filter_ids,
                "alt": clean_text(image.get("alt") or ""),
                "image_url": urljoin(page_url, image_src),
                "documents": documents,
                "source_url": page_url,
            }
        )
    return items


def furniture_summary(item: dict) -> str:
    raw_name = item["raw_name"]
    style = item["style"]
    kind = item["kind"]
    materials = item["materials"]
    elements = item["elements"]
    elements_lower = {element.lower() for element in elements}
    if kind == "table":
        modifiers = []
        if "allungabili" in elements_lower or "extendable" in elements_lower:
            modifiers.append("extendable")
        elif "fissi" in elements_lower or "fixed" in elements_lower:
            modifiers.append("fixed")
        phrase = " ".join([style.lower()] + modifiers + ["dining table"])
    else:
        phrase = f"{style.lower()} {kind}"
    summary = f"{raw_name} is a {phrase} by LUBE"
    material_phrases = [
        MATERIAL_PHRASES.get(material, material.lower()) for material in materials
    ]
    if material_phrases:
        if len(material_phrases) == 1:
            summary += f" with {material_phrases[0]}"
        else:
            summary += (
                " with "
                + ", ".join(material_phrases[:-1])
                + " and "
                + material_phrases[-1]
            )
    return ensure_period(summary)


def build_furniture_draft(item: dict, cfg: dict, args: argparse.Namespace) -> dict:
    raw_name = item["raw_name"]
    kind = item["kind"]
    style = item["style"]
    suffix = {"table": "Table", "chair": "Chair", "bench": "Bench"}[kind]
    heading_kind = {"table": "Dining Table", "chair": "Chair", "bench": "Bench"}[kind]
    delos_name = f"{raw_name} {suffix}"
    slug = item["slug"]
    max_gallery = args.max_gallery or None
    hero_photo = {
        "source_url": item["image_url"],
        "caption": item["alt"] or f"{raw_name} — {heading_kind} (LUBE)",
        "source_width": None,
        "source_height": None,
    }
    plan = make_image_plan(hero_photo, [], max_gallery)

    summary = furniture_summary(item)
    rel_dir = model_rel_dir("furniture", cfg["subcategory_slug"], slug)
    materials_en = [FILTER_LABEL_EN.get(m, m) for m in item["materials"]]
    elements_en = [FILTER_LABEL_EN.get(e, e) for e in item["elements"]]

    facts = [
        "**Brand:** LUBE",
        f"**Category:** Furniture — {cfg['subcategory_label']}",
        f"**Style:** {style}",
    ]
    extra_lines = []
    if materials_en:
        extra_lines.append(f"**Material:** {', '.join(materials_en)}.")
    if elements_en:
        extra_lines.append(f"**Type:** {', '.join(elements_en)}.")

    description_md = build_description_document(
        heading=f"LUBE {raw_name} — {heading_kind}",
        facts=facts,
        body=summary,
        documents=item["documents"],
        source_url=item["source_url"],
        extra_lines=extra_lines,
    )

    metadata = {
        "schema_version": SCHEMA_VERSION,
        "source": "cucinelube",
        "source_url": item["source_url"],
        "source_section": cfg["source_section"],
        "scraped_at": utc_now_iso(),
        "status": "pending",
        "slug": slug,
        "name": raw_name,
        "brand": BRAND,
        "catalog_category": "furniture",
        "catalog_subcategory": cfg["subcategory_slug"],
        "category_label": cfg["category_label"],
        "subcategory_label": cfg["subcategory_label"],
        "delos_category": cfg["delos_category"],
        "style": style,
        "collection": None,
        "summary": summary,
        "description_file": "description.md",
        "documents": item["documents"],
        "attributes": {
            "item_kind": kind,
            "style": style,
            "materials": item["materials"],
            "elements": item["elements"],
            "materials_en": materials_en,
            "elements_en": elements_en,
            "filter_ids": item["filter_ids"],
        },
        "model_dir": rel_dir,
        "delos": base_delos_block(
            delos_name=delos_name,
            delos_category=cfg["delos_category"],
            style=style,
            description=summary,
            cat="furniture",
            sub=cfg["subcategory_slug"],
            slug=slug,
        ),
    }
    return {"metadata": metadata, "image_plan": plan, "description_md": description_md}


# ---------------------------------------------------------------------------
# Image downloading / conversion
# ---------------------------------------------------------------------------


def probe_existing_webp(path: Path) -> dict | None:
    try:
        if not path.exists() or path.stat().st_size == 0:
            return None
        with Image.open(path) as image:
            if (image.format or "").upper() != "WEBP":
                return None
            width, height = image.size
        return {"width": width, "height": height}
    except Exception:  # noqa: BLE001 - unreadable file gets re-downloaded
        return None


def ensure_image(
    client: httpx.Client,
    plan_entry: dict,
    model_dir: Path,
    args: argparse.Namespace,
    error_log: ErrorLog,
) -> dict:
    images_dir = model_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    dest = images_dir / plan_entry["filename"]
    source_url = plan_entry["source_url"]

    if not args.force:
        existing = probe_existing_webp(dest)
        if existing is not None:
            return {"ok": True, "reused": True, **existing}

    candidates: list[str] = []
    parsed = urlparse(source_url)
    if parsed.path.startswith("/public/images/") and re.search(
        r"\.(jpe?g|png)$", parsed.path, flags=re.IGNORECASE
    ):
        candidates.append(
            re.sub(r"\.(jpe?g|png)$", ".webp", source_url, flags=re.IGNORECASE)
        )
    candidates.append(source_url)

    data: bytes | None = None
    used_url = source_url
    last_error = "download failed"
    for candidate in candidates:
        if args.image_delay > 0:
            time.sleep(args.image_delay)
        try:
            response = request_with_retries(
                client, candidate, retries=args.retries, backoff=args.backoff
            )
        except Exception as exc:  # noqa: BLE001
            last_error = f"{candidate}: {exc}"
            continue
        if response.status_code == 200 and response.content:
            data = response.content
            used_url = candidate
            break
        last_error = f"{candidate}: HTTP {response.status_code}"

    if data is None:
        error_log.log("image", source_url, last_error)
        return {"ok": False, "error": last_error}

    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            fmt = (image.format or "").upper()
            width0, height0 = image.size
            if min(width0, height0) < 50:
                raise ValueError(f"image too small ({width0}x{height0})")
            if fmt == "WEBP" and max(width0, height0) <= args.max_image_dim:
                payload = data
                width, height = width0, height0
            else:
                working = image
                if max(width0, height0) > args.max_image_dim:
                    ratio = args.max_image_dim / float(max(width0, height0))
                    new_size = (
                        max(1, round(width0 * ratio)),
                        max(1, round(height0 * ratio)),
                    )
                    working = image.resize(new_size, Image.Resampling.LANCZOS)
                if working.mode in ("RGBA", "LA") or (
                    working.mode == "P" and "transparency" in working.info
                ):
                    working = working.convert("RGBA")
                else:
                    working = working.convert("RGB")
                buffer = io.BytesIO()
                working.save(buffer, format="WEBP", quality=args.webp_quality, method=4)
                payload = buffer.getvalue()
                width, height = working.size
    except Exception as exc:  # noqa: BLE001
        error_log.log("image", source_url, f"decode/convert failed: {exc}")
        return {"ok": False, "error": str(exc)}

    tmp = dest.with_name(f"{dest.name}.tmp{threading.get_ident()}")
    tmp.write_bytes(payload)
    os.replace(tmp, dest)
    return {
        "ok": True,
        "reused": False,
        "width": width,
        "height": height,
        "used_source_url": used_url,
        "bytes": len(payload),
    }


def download_image_plan(
    client: httpx.Client,
    plan: list[dict],
    model_dir: Path,
    args: argparse.Namespace,
    error_log: ErrorLog,
) -> list[dict]:
    if not plan:
        return []
    results: list[dict | None] = [None] * len(plan)
    pending: list[int] = []
    for index, entry in enumerate(plan):
        dest = model_dir / "images" / entry["filename"]
        if not args.force:
            existing = probe_existing_webp(dest)
            if existing is not None:
                results[index] = {"ok": True, "reused": True, **existing}
                continue
        pending.append(index)
    if pending:
        workers = max(1, args.image_concurrency)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    ensure_image, client, plan[index], model_dir, args, error_log
                ): index
                for index in pending
            }
            for future in concurrent.futures.as_completed(futures):
                index = futures[future]
                try:
                    results[index] = future.result()
                except Exception as exc:  # noqa: BLE001
                    url = plan[index]["source_url"]
                    error_log.log("image", url, f"unexpected error: {exc}")
                    results[index] = {"ok": False, "error": str(exc)}
    return [result or {"ok": False, "error": "missing result"} for result in results]


# ---------------------------------------------------------------------------
# Model processing + resume
# ---------------------------------------------------------------------------


def metadata_is_reusable(
    meta: dict, model_dir: Path, args: argparse.Namespace
) -> bool:
    if meta.get("status") != "complete":
        return False
    stored_max_gallery = (meta.get("scrape_settings") or {}).get("max_gallery")
    if stored_max_gallery != (args.max_gallery or None):
        return False
    hero = meta.get("hero_image")
    if not hero or not (model_dir / hero).exists():
        return False
    if not (model_dir / "description.md").exists():
        return False
    for image in meta.get("images") or []:
        if not (model_dir / image.get("file", "")).exists():
            return False
    return True


def dedupe_and_renumber_images(
    model_dir: Path,
    images: list[dict],
    error_log: ErrorLog,
) -> list[dict]:
    """Drop byte-identical duplicates within a model and number files sequentially."""
    if not images:
        return []
    images_dir = model_dir / "images"
    kept: list[dict] = []
    seen_hashes: dict[str, str] = {}
    duplicates = 0
    for image in images:
        path = model_dir / image["file"]
        try:
            digest = hashlib.md5(path.read_bytes()).hexdigest()
        except OSError as exc:
            error_log.log("image", image["source_url"], f"finalize failed: {exc}")
            continue
        if digest in seen_hashes:
            try:
                path.unlink()
            except OSError:
                pass
            duplicates += 1
            error_log.log(
                "duplicate",
                image["source_url"],
                f"identical to {seen_hashes[digest]} — skipped",
            )
            continue
        seen_hashes[digest] = image["file"]
        kept.append(image)

    temp_moves: list[tuple[Path, dict]] = []
    for index, image in enumerate(kept):
        old = model_dir / image["file"]
        temp_path = images_dir / f".renumber_{index:03d}.tmp"
        os.replace(old, temp_path)
        temp_moves.append((temp_path, image))

    final_images: list[dict] = []
    final_names: set[str] = set()
    for index, (temp_path, image) in enumerate(temp_moves):
        new_name = "01_hero.webp" if index == 0 else f"{index + 1:02d}_gallery.webp"
        os.replace(temp_path, images_dir / new_name)
        final_names.add(new_name)
        updated = dict(image)
        updated["file"] = f"images/{new_name}"
        updated["role"] = "hero" if index == 0 else "gallery"
        final_images.append(updated)

    for child in images_dir.iterdir():
        if child.is_file() and child.name not in final_names:
            try:
                child.unlink()
            except OSError:
                pass
    return final_images


def process_draft(
    client: httpx.Client,
    draft: dict,
    output_dir: Path,
    args: argparse.Namespace,
    error_log: ErrorLog,
) -> dict:
    metadata = dict(draft["metadata"])
    rel_dir = metadata["model_dir"]
    model_dir = output_dir / rel_dir
    model_dir.mkdir(parents=True, exist_ok=True)
    plan = draft["image_plan"]

    if not plan:
        error_log.log("images", metadata["source_url"], "no images discovered")

    raw_results = download_image_plan(client, plan, model_dir, args, error_log)
    images: list[dict] = []
    failed = 0
    for entry, result in zip(plan, raw_results):
        if result.get("ok"):
            images.append(
                {
                    "file": f"images/{entry['filename']}",
                    "role": entry["role"],
                    "caption": entry.get("caption") or "",
                    "source_url": entry["source_url"],
                    "width": result.get("width"),
                    "height": result.get("height"),
                }
            )
        else:
            failed += 1

    images = dedupe_and_renumber_images(model_dir, images, error_log)
    hero = images[0] if images else None
    if images and failed == 0:
        status = "complete"
    elif images:
        status = "partial"
    else:
        status = "failed"

    metadata.update(
        {
            "status": status,
            "scraped_at": utc_now_iso(),
            "images": images,
            "image_count": len(images),
            "hero_image": hero["file"] if hero else None,
            "image_errors": failed,
            "description_file": "description.md",
            "scrape_settings": {
                "max_gallery": args.max_gallery or None,
                "max_image_dim": args.max_image_dim,
                "webp_quality": args.webp_quality,
            },
        }
    )
    atomic_write_text(model_dir / "description.md", draft["description_md"])
    atomic_write_json(model_dir / "metadata.json", metadata)
    return metadata


def preload_existing_metadata(output_dir: Path) -> dict[str, dict]:
    results: dict[str, dict] = {}
    base = output_dir / SITE_SLUG
    if not base.exists():
        return results
    for meta_path in sorted(base.glob("*/*/*/metadata.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rel_dir = meta_path.parent.relative_to(output_dir).as_posix()
        meta["model_dir"] = rel_dir
        results[rel_dir] = meta
    return results


# ---------------------------------------------------------------------------
# Output files: catalog_items.jsonl + manifest.json
# ---------------------------------------------------------------------------


CANONICAL_SUBCATEGORY = {
    ("kitchens", "modern"): "Modern Kitchens",
    ("kitchens", "classic"): "Classic Kitchens",
    ("kitchens", "borgo-antico"): "Borgo Antico Kitchens",
    ("living", "modern"): "Modern Living",
    ("living", "classic"): "Classic Living",
    ("living", "bookcases"): "Bookcases",
    ("living", "integrated-living"): "Integrated Living",
    ("living", "partitions"): "Partitions",
    ("living", "panelling"): "Panelling",
    ("living", "sideboards"): "Sideboards",
    ("furniture", "tables"): "Tables",
    ("furniture", "chairs"): "Chairs",
}
PER_UNIT_SUBCATEGORIES = frozenset({"Tables", "Chairs", "Benches", "Sideboards"})


def markdown_to_text(markdown: str) -> str:
    text = markdown or ""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?m)^\s*[-*•]\s+", " ", text)
    text = re.sub(r"[#>*_`~|]+", " ", text)
    return clean_text(text)


def canonical_subcategory(meta: dict) -> str:
    cat = meta.get("catalog_category")
    sub = meta.get("catalog_subcategory")
    if cat == "furniture" and sub == "chairs":
        kind = (meta.get("attributes") or {}).get("item_kind")
        return "Benches" if kind == "bench" else "Chairs"
    return (
        CANONICAL_SUBCATEGORY.get((cat, sub))
        or meta.get("subcategory_label")
        or titlecase_name(sub or "General")
    )


def pricing_mode_for_subcategory(subcategory: str) -> str:
    return "per_unit" if subcategory in PER_UNIT_SUBCATEGORIES else "per_sqm"


def build_rich_description(meta: dict) -> str:
    summary = ensure_period(clean_text(meta.get("summary") or ""))
    details: list[str] = []
    if meta.get("collection") and meta["collection"].lower() not in summary.lower():
        details.append(f"Collection: {meta['collection']}")
    if meta.get("finish"):
        details.append(f"Finish: {meta['finish']}")
    if meta.get("opening_systems"):
        details.append(f"Opening systems: {meta['opening_systems']}")
    attributes = meta.get("attributes") or {}
    if attributes.get("materials_en"):
        details.append("Materials: " + ", ".join(attributes["materials_en"]))
    if attributes.get("elements_en"):
        details.append("Type: " + ", ".join(attributes["elements_en"]))
    parts = [summary] if summary else []
    if details:
        parts.append(" · ".join(details) + ".")
    return " ".join(parts).strip()


def build_search_text(meta: dict, rich_description: str, description_md: str) -> str:
    delos = meta.get("delos") or {}
    attributes = meta.get("attributes") or {}
    parts: list[Any] = [
        delos.get("name") or meta.get("name"),
        meta.get("brand"),
        meta.get("delos_category"),
        meta.get("category_label"),
        meta.get("style"),
        canonical_subcategory(meta),
        meta.get("subcategory_label"),
        meta.get("collection"),
        meta.get("finish"),
        meta.get("opening_systems"),
        attributes.get("item_kind"),
        *(attributes.get("materials") or []),
        *(attributes.get("materials_en") or []),
        *(attributes.get("elements") or []),
        *(attributes.get("elements_en") or []),
        rich_description,
        markdown_to_text(description_md),
    ]
    return clean_text(" ".join(str(part) for part in parts if part))


def build_catalog_item(meta: dict, description_md: str = "") -> dict | None:
    delos = meta.get("delos")
    hero = meta.get("hero_image")
    if not isinstance(delos, dict) or not hero:
        return None
    rel_dir = meta["model_dir"]
    subcategory = canonical_subcategory(meta)
    pricing_mode = pricing_mode_for_subcategory(subcategory)
    description = build_rich_description(meta) or delos.get("description", "")
    search_text = build_search_text(meta, description, description_md)
    gallery_files = [
        f"{rel_dir}/{image['file']}"
        for image in (meta.get("images") or [])[:5]
        if image.get("file")
    ] or [f"{rel_dir}/{hero}"]
    asset_stem = Path(delos["asset_filename"]).stem
    gallery_images = [delos["image_url"]] + [
        f"/images/catalog/{asset_stem}-g{index}.webp"
        for index in range(2, len(gallery_files) + 1)
    ]
    return {
        "item_key": rel_dir,
        "name": delos["name"],
        "brand": delos["brand"],
        "category": delos["category"],
        "style": delos["style"],
        "subcategory": subcategory,
        "pricing_mode": pricing_mode,
        "description": description,
        "search_text": search_text,
        "image_url": delos["image_url"],
        "gallery_images": gallery_images,
        "asset_filename": delos["asset_filename"],
        "hero_image": f"{rel_dir}/{hero}",
        "gallery_files": gallery_files,
        "metadata_file": f"{rel_dir}/metadata.json",
        "description_file": f"{rel_dir}/description.md",
        "catalog_category": meta.get("catalog_category"),
        "catalog_subcategory": meta.get("catalog_subcategory"),
        "category_label": meta.get("category_label"),
        "subcategory_label": meta.get("subcategory_label"),
        "collection": meta.get("collection"),
        "source_url": meta.get("source_url"),
        "image_count": meta.get("image_count", 0),
        "status": meta.get("status"),
    }


def write_outputs(
    output_dir: Path,
    ordered_keys: list[str],
    results: dict[str, dict],
    args: argparse.Namespace,
    error_log: ErrorLog,
    sitemap_url_count: int | None,
) -> None:
    effective_order = [key for key in ordered_keys if key in results]
    seen = set(effective_order)
    effective_order.extend(key for key in sorted(results) if key not in seen)

    items: list[dict] = []
    for key in effective_order:
        meta = results.get(key)
        if not meta:
            continue
        description_md = ""
        try:
            rel_dir = meta.get("model_dir") or key
            desc_path = output_dir / rel_dir / (meta.get("description_file") or "description.md")
            if desc_path.exists():
                description_md = desc_path.read_text(encoding="utf-8")
        except OSError:
            description_md = ""
        item = build_catalog_item(meta, description_md)
        if item is None:
            continue
        items.append(item)

    jsonl = "\n".join(json.dumps(item, ensure_ascii=False) for item in items)
    if jsonl:
        jsonl += "\n"
    atomic_write_text(output_dir / "catalog_items.jsonl", jsonl)

    tree: dict[str, dict] = {}
    complete = partial = failed = 0
    scraped_times: list[str] = []
    for key in effective_order:
        meta = results.get(key)
        if not meta:
            continue
        status = meta.get("status")
        if status == "complete":
            complete += 1
        elif status == "partial":
            partial += 1
        elif status == "failed":
            failed += 1
        if meta.get("scraped_at"):
            scraped_times.append(meta["scraped_at"])
        cat_slug = meta.get("catalog_category")
        sub_slug = meta.get("catalog_subcategory")
        if not cat_slug or not sub_slug:
            continue
        category = tree.setdefault(
            cat_slug,
            {
                "label": meta.get("category_label") or cat_slug,
                "delos_category": meta.get("delos_category"),
                "model_count": 0,
                "image_count": 0,
                "subcategories": {},
            },
        )
        subcategory = category["subcategories"].setdefault(
            sub_slug,
            {
                "label": meta.get("subcategory_label") or sub_slug,
                "model_count": 0,
                "image_count": 0,
                "models": [],
            },
        )
        slug = meta.get("slug")
        if slug and slug not in subcategory["models"]:
            subcategory["models"].append(slug)
            subcategory["model_count"] += 1
            subcategory["image_count"] += int(meta.get("image_count") or 0)
            category["model_count"] += 1
            category["image_count"] += int(meta.get("image_count") or 0)

    total_models = sum(category["model_count"] for category in tree.values())
    total_images = sum(category["image_count"] for category in tree.values())
    now = utc_now_iso()
    error_summary = error_log.summary()
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "scrape_date": max(scraped_times) if scraped_times else now,
        "generated_at": now,
        "source": {
            "site": SITE_EN,
            "brand": BRAND,
            "sitemap": SITEMAP_EN,
            "sitemap_en_url_count": sitemap_url_count,
        },
        "scraper": {
            "name": "scrape_cucine_lube.py",
            "version": SCRAPER_VERSION,
            "image_format": "webp",
            "max_image_dimension": args.max_image_dim,
            "webp_quality": args.webp_quality,
            "max_gallery": args.max_gallery or None,
        },
        "category_tree": tree,
        "total_models": total_models,
        "complete_models": complete,
        "partial_models": partial,
        "failed_models": failed,
        "total_images": total_images,
        "total_documents": sum(len(meta.get("documents") or []) for meta in results.values()),
        "total_errors": error_summary["errors"],
        "skipped_duplicates": error_summary["duplicates"],
        "errors_log_entries": error_summary["entries"],
        "errors_log": "errors.log",
        "catalog_items_file": "catalog_items.jsonl",
        "site_directory": SITE_SLUG,
        "notes": [
            "No list prices are stored or shown; every piece is quoted individually after a site survey and 3D design session.",
            "Images are the highest-resolution originals offered by cucinelube.it, stored as WebP (max side "
            f"{args.max_image_dim}px). Byte-identical duplicate images within a model are skipped.",
            "Store locator and news pages from the sitemap are intentionally excluded; this catalogue covers "
            "kitchens, living-area collections, tables and chairs.",
        ],
    }
    atomic_write_json(output_dir / "manifest.json", manifest)


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape the Cucine LUBE English catalogue into catalog/."
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Root directory for catalog/ artifacts (default: ./catalog)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-scrape and re-download even when cached metadata/images exist",
    )
    parser.add_argument(
        "--categories",
        default="kitchens,living,furniture",
        help="Comma-separated subset of: kitchens,living,furniture",
    )
    parser.add_argument(
        "--models",
        default="",
        help="Optional comma-separated model slugs to restrict processing (for testing/resume)",
    )
    parser.add_argument(
        "--max-gallery",
        type=int,
        default=0,
        help="Cap gallery images per model (0 = all images)",
    )
    parser.add_argument(
        "--max-image-dim",
        type=int,
        default=DEFAULT_MAX_IMAGE_DIM,
        help="Maximum image side length in pixels after conversion",
    )
    parser.add_argument(
        "--webp-quality",
        type=int,
        default=DEFAULT_WEBP_QUALITY,
        help="WebP quality for images converted from source formats",
    )
    parser.add_argument(
        "--page-delay",
        type=float,
        default=0.2,
        help="Delay in seconds after each HTML page request",
    )
    parser.add_argument(
        "--image-delay",
        type=float,
        default=0.08,
        help="Delay in seconds before each image request (per worker)",
    )
    parser.add_argument(
        "--image-concurrency",
        type=int,
        default=4,
        help="Concurrent image download workers",
    )
    parser.add_argument("--timeout", type=float, default=60.0, help="HTTP timeout in seconds")
    parser.add_argument("--retries", type=int, default=3, help="Retries for failed requests")
    parser.add_argument("--backoff", type=float, default=2.0, help="Retry backoff base in seconds")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="HTTP User-Agent")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    errors_path = output_dir / "errors.log"
    if args.force and errors_path.exists():
        errors_path.unlink()
    errors_path.touch()
    error_log = ErrorLog(errors_path)

    selected_categories = {
        category.strip().lower()
        for category in (args.categories or "").split(",")
        if category.strip()
    }
    selected_models = {
        slug.strip().lower() for slug in (args.models or "").split(",") if slug.strip()
    }

    results = preload_existing_metadata(output_dir)
    ordered_keys: list[str] = []
    seen_keys: set[str] = set()

    def record_key(key: str) -> None:
        if key not in seen_keys:
            seen_keys.add(key)
            ordered_keys.append(key)

    sitemap_url_count: int | None = None

    def flush() -> None:
        write_outputs(
            output_dir, ordered_keys, results, args, error_log, sitemap_url_count
        )

    limits = httpx.Limits(
        max_connections=max(10, args.image_concurrency * 2),
        max_keepalive_connections=max(4, args.image_concurrency),
    )
    headers = {
        "User-Agent": args.user_agent,
        "Accept": "text/html,application/xhtml+xml,image/webp,image/*;q=0.8,*/*;q=0.5",
        "Accept-Language": "en-US,en;q=0.9",
    }

    processed = 0
    reused = 0
    try:
        with httpx.Client(
            headers=headers,
            timeout=httpx.Timeout(args.timeout),
            follow_redirects=True,
            limits=limits,
        ) as client:
            sitemap_url_count = fetch_sitemap_url_count(client, args, error_log)

            # ----- Kitchens -----
            if "kitchens" in selected_categories:
                for subcfg in KITCHEN_SUBCATEGORIES:
                    if "kitchens" not in selected_categories:
                        break
                    discovered = discover_kitchen_models(client, subcfg, args, error_log)
                    for entry in discovered:
                        slug = entry["slug"]
                        if selected_models and slug.lower() not in selected_models:
                            continue
                        rel_dir = model_rel_dir(
                            subcfg["category_slug"], subcfg["subcategory_slug"], slug
                        )
                        record_key(rel_dir)
                        cached = results.get(rel_dir)
                        if (
                            not args.force
                            and cached
                            and metadata_is_reusable(cached, output_dir / rel_dir, args)
                        ):
                            reused += 1
                            print(
                                f"[cached] {rel_dir} — {cached.get('image_count', 0)} images",
                                flush=True,
                            )
                            continue
                        url = urljoin(
                            SITE_EN, f"{subcfg['source_section']}/{slug}/"
                        )
                        soup = fetch_soup(client, url, error_log, args)
                        if soup is None:
                            continue
                        draft = build_kitchen_draft(
                            soup, url, slug, subcfg, entry, args
                        )
                        meta = process_draft(client, draft, output_dir, args, error_log)
                        results[rel_dir] = meta
                        processed += 1
                        flush()
                        print(
                            f"[{meta['status']}] {rel_dir} — {meta['image_count']} images"
                            + (
                                f" ({meta['image_errors']} failed)"
                                if meta.get("image_errors")
                                else ""
                            ),
                            flush=True,
                        )

            # ----- Living -----
            if "living" in selected_categories:
                pages = discover_living_pages(client, args, error_log)
                for entry in pages:
                    slug = entry["slug"]
                    if selected_models and slug.lower() not in selected_models:
                        continue
                    cfg = LIVING_PAGES.get(slug)
                    if cfg is None:
                        continue
                    rel_dir = model_rel_dir(
                        "living", cfg["subcategory_slug"], slug
                    )
                    record_key(rel_dir)
                    cached = results.get(rel_dir)
                    if (
                        not args.force
                        and cached
                        and metadata_is_reusable(cached, output_dir / rel_dir, args)
                    ):
                        reused += 1
                        print(
                            f"[cached] {rel_dir} — {cached.get('image_count', 0)} images",
                            flush=True,
                        )
                        continue
                    url = urljoin(SITE_EN, f"living-area/{slug}/")
                    soup = fetch_soup(client, url, error_log, args)
                    if soup is None:
                        continue
                    draft = build_living_draft(soup, url, slug, entry, args)
                    if draft is None:
                        error_log.log("parse", url, f"unsupported living page: {slug}")
                        continue
                    meta = process_draft(client, draft, output_dir, args, error_log)
                    results[rel_dir] = meta
                    processed += 1
                    flush()
                    print(
                        f"[{meta['status']}] {rel_dir} — {meta['image_count']} images"
                        + (
                            f" ({meta['image_errors']} failed)"
                            if meta.get("image_errors")
                            else ""
                        ),
                        flush=True,
                    )

            # ----- Furniture (tables & chairs) -----
            if "furniture" in selected_categories:
                for subcfg in FURNITURE_SUBCATEGORIES:
                    page_url = urljoin(SITE_EN, f"{subcfg['source_section']}/")
                    soup = fetch_soup(client, page_url, error_log, args)
                    if soup is None:
                        continue
                    items = parse_furniture_items(soup, page_url, subcfg)
                    if not items:
                        error_log.log(
                            "discover", page_url, "no furniture items found on listing page"
                        )
                    for item in items:
                        slug = item["slug"]
                        if selected_models and slug.lower() not in selected_models:
                            continue
                        rel_dir = model_rel_dir(
                            "furniture", subcfg["subcategory_slug"], slug
                        )
                        record_key(rel_dir)
                        cached = results.get(rel_dir)
                        if (
                            not args.force
                            and cached
                            and metadata_is_reusable(cached, output_dir / rel_dir, args)
                        ):
                            reused += 1
                            print(
                                f"[cached] {rel_dir} — {cached.get('image_count', 0)} images",
                                flush=True,
                            )
                            continue
                        draft = build_furniture_draft(item, subcfg, args)
                        meta = process_draft(
                            client, draft, output_dir, args, error_log
                        )
                        results[rel_dir] = meta
                        processed += 1
                        flush()
                        print(
                            f"[{meta['status']}] {rel_dir} — {meta['image_count']} images"
                            + (
                                f" ({meta['image_errors']} failed)"
                                if meta.get("image_errors")
                                else ""
                            ),
                            flush=True,
                        )
    finally:
        flush()

    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    print(
        "\nCatalog scrape summary:\n"
        f"  output: {output_dir}\n"
        f"  processed: {processed}, reused: {reused}\n"
        f"  models: {manifest['total_models']} "
        f"(complete {manifest['complete_models']}, partial {manifest['partial_models']}, "
        f"failed {manifest['failed_models']})\n"
        f"  images: {manifest['total_images']}\n"
        f"  errors: {manifest['total_errors']} (see {errors_path})\n"
        f"  manifest: {output_dir / 'manifest.json'}\n"
        f"  items: {output_dir / 'catalog_items.jsonl'}",
        flush=True,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
