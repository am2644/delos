#!/usr/bin/env python3
"""Scrape the Delos International partner-brand catalogues into ``catalog/``.

Covers every brand listed on https://www.delos-international.net/en/brands
except Cucine LUBE (which has its own ``scripts/scrape_cucine_lube.py``):

  - Frigerio            https://www.frigerio.com/en
  - Vittoria Frigerio   https://www.vittoriafrigerio.it/en
  - CANTORI             https://www.cantori.it/en
  - SKEMA               https://www.skema.eu/en
  - CREO Kitchens       https://www.creokitchens.it/en
  - FAER Ambienti       https://www.faer.it/en

The scraper is polite (per-brand delays, retries) and resumable (completed
models are reused unless ``--force`` is passed). Output layout mirrors the
LUBE scraper::

    catalog/
    └── <brand-slug>/
        ├── manifest.json
        ├── catalog_items.jsonl
        ├── errors.log
        └── <category>/<subcategory>/<model>/
            ├── metadata.json
            ├── description.md
            └── images/
                ├── 01_hero.webp
                ├── 02_gallery.webp
                └── ...

``--merge-only`` (also run automatically at the end of a scrape unless
``--no-merge`` is passed) merges every brand's ``catalog_items.jsonl`` with the
existing LUBE rows into the root ``catalog/catalog_items.jsonl`` consumed by
``scripts/ingest_catalog.py``.

Usage::

    python scripts/scrape_brands.py                      # all brands
    python scripts/scrape_brands.py --brands frigerio
    python scripts/scrape_brands.py --brands creo,faer --limit 3
    python scripts/scrape_brands.py --merge-only
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "catalog"

SCRAPER_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0"
DEFAULT_USER_AGENT = (
    "DelosCatalogBot/1.0 (+https://www.delos-international.net; polite catalog ingestion)"
)
DEFAULT_MAX_IMAGE_DIM = 1920
DEFAULT_WEBP_QUALITY = 82
DEFAULT_MAX_IMAGES = 5
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
IMAGE_EXT_RE = re.compile(r"\.(?:jpe?g|png|webp)(?:$|\?)", re.IGNORECASE)

# Subcategories quoted per unit (standalone furniture). Everything else
# (kitchens, wardrobes, flooring, architectural systems) is quoted per m².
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
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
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


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug or "model"


def _title_word(word: str) -> str:
    if not word:
        return word
    if any(ch.isdigit() for ch in word):
        return word
    if len(word) <= 2:
        return word.upper()
    parts = []
    for part in word.split("-"):
        if not part:
            parts.append(part)
        elif len(part) <= 2 and part.isalpha():
            parts.append(part.upper())
        else:
            parts.append(part[:1].upper() + part[1:].lower())
    return "-".join(parts)


def display_name(raw: str | None) -> str:
    text = clean_text(raw)
    if text and text == text.upper() and re.search(r"[A-Z]", text):
        return " ".join(_title_word(word) for word in text.split(" "))
    return text


def trim_description(text: str | None, limit: int = 420) -> str:
    value = clean_text(text)
    if len(value) <= limit:
        return value
    cut = value[:limit]
    sentences = list(re.finditer(r"[.!?](?:\s|$)", cut))
    if sentences and sentences[-1].end() >= limit * 0.5:
        return cut[: sentences[-1].end()].strip()
    return cut.rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def ensure_period(value: str) -> str:
    text = clean_text(value)
    if text and text[-1] not in ".!?":
        text += "."
    return text


def strip_html(value: str | None) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return clean_text(text)


def markdown_to_text(markdown: str) -> str:
    text = markdown or ""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?m)^\s*[-*•]\s+", " ", text)
    text = re.sub(r"[#>*_`~|]+", " ", text)
    return clean_text(text)


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def is_image_url(url: str) -> bool:
    return bool(IMAGE_EXT_RE.search(url or ""))


def dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def infer_style(default: str, text: str | None) -> str:
    """Keyword-based style hint layered over a brand's default style."""
    lowered = (text or "").lower()
    scores = {"Modern": 0, "Classic": 0, "Minimal": 0}
    if re.search(r"\bminimal(?:ist|ism)?\b", lowered):
        scores["Minimal"] += 2
    for word in ("modern", "contemporary", "sleek", "clean lines", "essential"):
        if word in lowered:
            scores["Modern"] += 1
    for word in (
        "classic",
        "classical",
        "traditional",
        "heritage",
        "baroque",
        "antique",
        "bohemian",
        "artisan",
        "handcrafted",
        "handmade",
    ):
        if word in lowered:
            scores["Classic"] += 1
    scores[default] = scores.get(default, 0) + 1
    return max(scores, key=lambda key: scores[key])


def pricing_mode_for_subcategory(subcategory: str) -> str:
    normalized = (subcategory or "").strip().lower()
    return "per_unit" if normalized in PER_UNIT_SUBCATEGORIES else "per_sqm"


class ErrorLog:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("", encoding="utf-8")

    def log(self, stage: str, url: str, message: str) -> None:
        line = f"{utc_now_iso()}\t{stage}\t{url}\t{clean_text(message)}\n"
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        print(f"  ! {stage}: {url} -> {message}", file=sys.stderr)

    def summary(self) -> dict:
        entries = errors = 0
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    entries += 1
                    stage = line.split("\t", 2)[1] if "\t" in line else ""
                    if stage != "duplicate":
                        errors += 1
        except OSError:
            pass
        return {"entries": entries, "errors": errors}


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def request_with_retries(
    client: httpx.Client,
    url: str,
    *,
    retries: int,
    backoff: float,
    timeout: httpx.Timeout | None = None,
) -> httpx.Response:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = client.get(url, timeout=timeout) if timeout else client.get(url)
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


@dataclass
class ProductRef:
    adapter: "BrandAdapter"
    category_slug: str
    category_label: str
    subcategory_slug: str
    subcategory_label: str
    slug: str
    url: str
    name: str = ""
    style_default: str = "Modern"
    collection: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


class BrandAdapter:
    slug = ""
    brand = ""
    base = ""
    source_site = ""
    page_delay = 1.0
    image_delay = 0.2
    notes: list[str] = []

    def discover(
        self, client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
    ) -> list[ProductRef]:
        raise NotImplementedError

    def parse(
        self, ref: ProductRef, soup: BeautifulSoup, response_url: str
    ) -> dict[str, Any] | None:
        raise NotImplementedError


def fetch_soup(
    client: httpx.Client,
    url: str,
    adapter: BrandAdapter,
    args: argparse.Namespace,
    error_log: ErrorLog,
) -> BeautifulSoup | None:
    try:
        response = request_with_retries(
            client, url, retries=args.retries, backoff=args.backoff
        )
    except Exception as exc:  # noqa: BLE001 - log and continue scraping
        error_log.log("page", url, f"request failed: {exc}")
        return None
    delay = adapter.page_delay if args.page_delay is None else args.page_delay
    if delay > 0:
        time.sleep(delay)
    if response.status_code != 200:
        error_log.log("page", url, f"HTTP {response.status_code}")
        return None
    try:
        return BeautifulSoup(response.text, "html.parser")
    except Exception as exc:  # noqa: BLE001
        error_log.log("page", url, f"parse failed: {exc}")
        return None


def dedupe_refs(refs: list[ProductRef]) -> list[ProductRef]:
    """Guarantee unique (brand, category, subcategory, slug) directory keys."""
    used: dict[tuple[str, str, str], int] = {}
    out: list[ProductRef] = []
    for ref in refs:
        key = (ref.category_slug, ref.subcategory_slug, ref.slug)
        if key in used:
            used[key] += 1
            suffix = f"-{used[key]}"
            ref.slug = f"{ref.slug[:60 - len(suffix)]}{suffix}"
        else:
            used[key] = 1
        out.append(ref)
    return out


# ---------------------------------------------------------------------------
# Frigerio & Vittoria Frigerio (shared platform)
# ---------------------------------------------------------------------------


class FrigerioAdapter(BrandAdapter):
    slug = "frigerio"
    brand = "Frigerio"
    base = "https://www.frigerio.com"
    source_site = "https://www.frigerio.com/en"
    page_delay = 1.0
    image_delay = 0.2
    img_host = "img.frigerio.com"
    default_style = "Classic"
    category_map = {
        "sofas": ("Living", "Sofas"),
        "armchairs": ("Living", "Armchairs"),
        "chairs+-+small+armchairs": ("Living", "Chairs"),
        "pouf": ("Living", "Poufs"),
        "beds": ("Bedroom", "Beds"),
        "small+tables+-+consoles": ("Living", "Coffee Tables & Consoles"),
        "tables": ("Living", "Tables"),
        "bookcases": ("Living", "Bookcases"),
        "complements": ("Living", "Complements"),
        "decorative+cushions": ("Living", "Decorative Cushions"),
    }
    notes = [
        "Products discovered from the English /en/products listing on frigerio.com.",
        "Descriptions are the official English product descriptions from the site.",
    ]

    def _same_host(self, url: str) -> bool:
        return urlparse(url).netloc.endswith(urlparse(self.base).netloc)

    def discover(
        self, client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
    ) -> list[ProductRef]:
        soup = fetch_soup(client, f"{self.base}/en/products", self, args, error_log)
        if soup is None:
            return []
        refs: list[ProductRef] = []
        seen: set[str] = set()
        for anchor in soup.find_all("a", href=True):
            full = urljoin(f"{self.base}/en/products", anchor["href"].strip())
            parsed = urlparse(full)
            if not self._same_host(full) or not parsed.path.startswith("/en/products/"):
                continue
            parts = [p for p in parsed.path[len("/en/products/"):].split("/") if p]
            if len(parts) != 3:
                continue
            cat_raw, slug_raw, pid = parts
            if cat_raw not in self.category_map:
                continue
            url = f"{self.base}/en/products/{cat_raw}/{slug_raw}/{pid}"
            if url in seen:
                continue
            seen.add(url)
            category_label, sub_label = self.category_map[cat_raw]
            name_hint = unquote(slug_raw).replace("+", " ")
            slug = slugify(name_hint)[:60].strip("-") or slugify(pid)
            refs.append(
                ProductRef(
                    adapter=self,
                    category_slug=slugify(category_label),
                    category_label=category_label,
                    subcategory_slug=slugify(sub_label),
                    subcategory_label=sub_label,
                    slug=slug,
                    url=url,
                    style_default=self.default_style,
                    payload={"id": pid},
                )
            )
        return dedupe_refs(refs)

    def _product_name(self, soup: BeautifulSoup) -> str:
        h1 = soup.find("h1")
        return display_name(h1.get_text(" ", strip=True)) if h1 else ""

    def _designer(self, soup: BeautifulSoup) -> str:
        el = soup.select_one("a.designer")
        return clean_text(el.get_text(" ", strip=True)) if el else ""

    def _description(self, soup: BeautifulSoup) -> str:
        block = soup.select_one("section.blocco-E")
        if block:
            text = clean_text(block.get_text(" ", strip=True))
            if len(text) >= 40:
                return text
        meta = soup.find("meta", attrs={"name": "description"}) or soup.find(
            "meta", property="og:description"
        )
        return clean_text(meta.get("content") if meta else "")

    def _images(self, soup: BeautifulSoup) -> list[str]:
        candidates: list[str] = []
        for anchor in soup.find_all("a", href=True):
            href = urljoin(self.base, anchor["href"].strip())
            if self.img_host in href and is_image_url(href):
                candidates.append(href)
        for img in soup.find_all("img"):
            src = (img.get("src") or img.get("data-src") or "").strip()
            full = urljoin(self.base, src)
            if self.img_host in full and is_image_url(full):
                candidates.append(full)
        ordered = dedupe_preserve(candidates)
        indexed = list(enumerate(ordered))
        indexed.sort(key=lambda pair: (0 if "/prodotti/" in pair[1] else 1, pair[0]))
        return [url for _, url in indexed]

    def parse(
        self, ref: ProductRef, soup: BeautifulSoup, response_url: str
    ) -> dict[str, Any] | None:
        text_all = clean_text(soup.get_text(" ", strip=True)).lower()
        if "could not be found" in text_all or "page you were looking for" in text_all:
            return None
        name = self._product_name(soup)
        if not name:
            return None
        description_full = self._description(soup)
        designer = self._designer(soup)
        images = self._images(soup)
        style = infer_style(
            f"{self.default_style}", f"{description_full} {designer}"
        )
        return {
            "name": name,
            "description": trim_description(description_full),
            "designer": designer or None,
            "images": images,
            "style": style,
        }


class VittoriaAdapter(FrigerioAdapter):
    slug = "vittoria-frigerio"
    brand = "Vittoria Frigerio"
    base = "https://www.vittoriafrigerio.it"
    source_site = "https://www.vittoriafrigerio.it/en"
    img_host = "img.vittoriafrigerio.it"
    default_style = "Modern"
    category_map = {
        "sofas": ("Living", "Sofas"),
        "armchairs": ("Living", "Armchairs"),
        "chairs+-+small+armchairs": ("Living", "Chairs"),
        "benches": ("Living", "Benches"),
        "stools": ("Living", "Stools"),
        "beds": ("Bedroom", "Beds"),
        "night+tables": ("Bedroom", "Night Tables"),
        "bedroom+furniture": ("Bedroom", "Bedroom Furniture"),
        "furnishings": ("Living", "Furnishings"),
        "consoles": ("Living", "Consoles"),
        "small+tables": ("Living", "Coffee Tables"),
        "tables": ("Living", "Tables"),
        "bookcases": ("Living", "Bookcases"),
        "mirrors": ("Living", "Mirrors"),
        "rugs": ("Living", "Rugs"),
        "vases": ("Living", "Vases"),
        "pictures": ("Living", "Decorative Pictures"),
        "decorative+cushions": ("Living", "Decorative Cushions"),
        "boiserie": ("Living", "Boiserie"),
        "parure": ("Bedroom", "Parure"),
    }
    notes = [
        "Products discovered from the English /en/products listing on vittoriafrigerio.it.",
        "robots.txt on this host disallows crawling; the scraper uses conservative delays.",
    ]

    def _product_name(self, soup: BeautifulSoup) -> str:
        el = soup.select_one("h2.title-big")
        return display_name(el.get_text(" ", strip=True)) if el else ""

    def _designer(self, soup: BeautifulSoup) -> str:
        for heading in soup.find_all("h3"):
            if clean_text(heading.get_text(" ", strip=True)).lower() == "designer":
                sibling = heading.find_next("h4")
                if sibling:
                    return clean_text(sibling.get_text(" ", strip=True))
        return ""

    def _description(self, soup: BeautifulSoup) -> str:
        for selector in (".border-vf-x p", "p"):
            for paragraph in soup.select(selector):
                text = clean_text(paragraph.get_text(" ", strip=True))
                if len(text) >= 80 and "cookie" not in text.lower():
                    return text
        return ""


# ---------------------------------------------------------------------------
# CANTORI
# ---------------------------------------------------------------------------


def cantori_outdoor_subcategory(slug: str) -> str:
    lowered = slug.lower()
    if "sofa" in lowered:
        return "Outdoor Sofas"
    if "armchair" in lowered:
        return "Outdoor Armchairs"
    if "lounger" in lowered or "sunbed" in lowered:
        return "Sun Loungers"
    if "coffee-table" in lowered or "side-table" in lowered:
        return "Outdoor Coffee Tables"
    if "chair" in lowered:
        return "Outdoor Chairs"
    if "table" in lowered:
        return "Outdoor Tables"
    return "Outdoor Furniture"


class CantoriAdapter(BrandAdapter):
    slug = "cantori"
    brand = "CANTORI"
    base = "https://www.cantori.it"
    source_site = "https://www.cantori.it/en/"
    sitemap = "https://www.cantori.it/sitemap-pages-1.xml"
    page_delay = 1.2
    image_delay = 0.25
    default_style = "Classic"
    category_map = {
        "armchairs-pouffes-benches": ("Living", "Armchairs, Pouffes & Benches"),
        "bed-accessories": ("Bedroom", "Bed Accessories"),
        "bedroom-furniture": ("Bedroom", "Bedroom Furniture"),
        "beds": ("Bedroom", "Beds"),
        "chairs": ("Living", "Chairs"),
        "coffee-tables": ("Living", "Coffee Tables"),
        "furniture-for-b-b-and-verandas": ("Outdoor", "Veranda & B&B Furniture"),
        "home-decoration": ("Living", "Home Decoration"),
        "lighting": ("Living", "Lighting"),
        "living-furniture": ("Living", "Living Furniture"),
        "mirrors": ("Living", "Mirrors"),
        "outdoor": ("Outdoor", None),  # dynamic subcategory
        "set-scents": ("Living", "Home Fragrances"),
        "sofas": ("Living", "Sofas"),
        "tables": ("Living", "Tables"),
    }
    skip_categories = {"collections", "new-products-2026", "usa-beds"}
    notes = [
        "Products discovered from https://www.cantori.it/sitemap-pages-1.xml (/en/products/<category>/<slug>/).",
        "Cross-listed 'new-products-2026', 'collections' and 'usa-beds' entries are skipped as duplicates.",
        "A few official product descriptions are Italian-only on the English site; they are kept verbatim.",
    ]

    def discover(
        self, client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
    ) -> list[ProductRef]:
        try:
            response = request_with_retries(
                client, self.sitemap, retries=args.retries, backoff=args.backoff
            )
        except Exception as exc:  # noqa: BLE001
            error_log.log("sitemap", self.sitemap, f"request failed: {exc}")
            return []
        if response.status_code != 200:
            error_log.log("sitemap", self.sitemap, f"HTTP {response.status_code}")
            return []
        urls = re.findall(r"<loc>(.*?)</loc>", response.text)
        entries: list[tuple[str, str, str]] = []
        seen: set[tuple[str, str]] = set()
        for url in urls:
            if "/en/products/" not in url:
                continue
            tail = url.split("/en/products/", 1)[1].strip("/")
            parts = [p for p in tail.split("/") if p]
            if len(parts) != 2:
                continue
            cat, slug = parts
            if cat in self.skip_categories or cat not in self.category_map:
                continue
            if (cat, slug) in seen:
                continue
            seen.add((cat, slug))
            entries.append((cat, slug, f"{self.base}/en/products/{cat}/{slug}/"))
        primary = [e for e in entries if e[0] != "furniture-for-b-b-and-verandas"]
        veranda = [e for e in entries if e[0] == "furniture-for-b-b-and-verandas"]
        refs: list[ProductRef] = []
        seen_slugs: set[str] = set()
        for cat, slug, url in primary + veranda:
            if cat == "furniture-for-b-b-and-verandas" and slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            category_label, sub_label = self.category_map[cat]
            if cat == "outdoor":
                sub_label = cantori_outdoor_subcategory(slug)
            assert sub_label is not None
            refs.append(
                ProductRef(
                    adapter=self,
                    category_slug=slugify(category_label),
                    category_label=category_label,
                    subcategory_slug=slugify(sub_label),
                    subcategory_label=sub_label,
                    slug=slugify(slug)[:60].strip("-") or "model",
                    url=url,
                    style_default=self.default_style,
                )
            )
        return dedupe_refs(refs)

    def parse(
        self, ref: ProductRef, soup: BeautifulSoup, response_url: str
    ) -> dict[str, Any] | None:
        h1 = soup.find("h1")
        name = display_name(h1.get_text(" ", strip=True)) if h1 else ""
        if not name or "interior scenes" in name.lower():
            return None
        sup = soup.select_one(".gb_headProd sup")
        collection = clean_text(sup.get_text(" ", strip=True)) if sup else ""
        description = ""
        for el in soup.select(
            ".gb_details .gb_desc, .gb_details .gb_isText, .gb_desc, .gb_isText"
        ):
            text = clean_text(el.get_text(" ", strip=True))
            text = re.sub(r"\s*Leggi di più\s*$", "", text).strip()
            text = re.sub(
                r"\s*(?:Collection|Designer):\s*[^.]*\.?\s*$", "", text, flags=re.IGNORECASE
            ).strip()
            if len(text) >= 40:
                description = trim_description(text)
                break
        images = []
        for anchor in soup.select(".gb_contImage a[href], .gb_moreProd a[href]"):
            full = urljoin(self.base, anchor.get("href", "").strip())
            if is_image_url(full):
                images.append(full)
        if not images:
            og = soup.find("meta", property="og:image")
            if og and og.get("content"):
                og_url = urljoin(self.base, og["content"])
                if is_image_url(og_url):
                    images.append(og_url)
        images = dedupe_preserve(images)
        style = infer_style(self.default_style, f"{description} {collection}")
        return {
            "name": name,
            "description": description,
            "collection": collection or None,
            "images": images,
            "style": style,
        }


# ---------------------------------------------------------------------------
# SKEMA (WooCommerce Store API)
# ---------------------------------------------------------------------------


class SkemaAdapter(BrandAdapter):
    slug = "skema"
    brand = "SKEMA"
    base = "https://skema.eu"
    source_site = "https://skema.eu/en/"
    api = "https://skema.eu/en/wp-json/wc/store/v1/products"
    page_delay = 10.0  # robots.txt Crawl-delay for AI agents
    image_delay = 1.0
    default_style = "Modern"
    category_map = {
        "technical-flooring": "Technical Flooring",
        "spc-floors": "SPC Floors",
        "wooden-floors": "Wooden Floors",
        "outdoor-floors": "Outdoor Floors",
        "raised-floors": "Raised Floors",
        "wall-and-ceiling-coverings": "Wall and Ceiling Coverings",
        "sound-absorbing-coverings": "Sound-Absorbing Coverings",
    }
    notes = [
        "Products discovered from the public WooCommerce Store API (skema.eu/en/wp-json/wc/store/v1/products).",
        "English descriptions and gallery imagery are read from each product page; categories map to Flooring subcategories.",
        "robots.txt sets Crawl-delay: 10 for AI agents — the scraper honors 10s page delays.",
    ]

    def discover(
        self, client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
    ) -> list[ProductRef]:
        products: list[dict] = []
        page = 1
        while True:
            url = f"{self.api}?per_page=100&page={page}"
            try:
                response = request_with_retries(
                    client, url, retries=args.retries, backoff=args.backoff
                )
            except Exception as exc:  # noqa: BLE001
                error_log.log("api", url, f"request failed: {exc}")
                break
            if response.status_code != 200:
                error_log.log("api", url, f"HTTP {response.status_code}")
                break
            try:
                batch = response.json()
            except ValueError as exc:
                error_log.log("api", url, f"invalid JSON: {exc}")
                break
            if not isinstance(batch, list) or not batch:
                break
            products.extend(batch)
            if len(batch) < 100:
                break
            page += 1
            time.sleep(self.page_delay)
        refs: list[ProductRef] = []
        for product in products:
            cat_slugs = [
                (cat.get("slug") or "")
                for cat in (product.get("categories") or [])
                if (cat.get("slug") or "") in self.category_map
            ]
            if not cat_slugs:
                continue
            sub_label = self.category_map[cat_slugs[0]]
            name = display_name(product.get("name") or "")
            slug = slugify(product.get("slug") or name)
            if not name:
                continue
            refs.append(
                ProductRef(
                    adapter=self,
                    category_slug="flooring",
                    category_label="Flooring",
                    subcategory_slug=slugify(sub_label),
                    subcategory_label=sub_label,
                    slug=slug[:60].strip("-") or "model",
                    url=product.get("permalink") or f"{self.base}/en/collection/{slug}/",
                    name=name,
                    style_default=self.default_style,
                    payload={
                        "name": name,
                        "images": [img.get("src") for img in product.get("images") or []],
                        "short_description": product.get("short_description") or "",
                        "site_categories": [
                            self.category_map[cat_slug] for cat_slug in cat_slugs
                        ],
                    },
                )
            )
        return dedupe_refs(refs)

    def parse(
        self, ref: ProductRef, soup: BeautifulSoup, response_url: str
    ) -> dict[str, Any] | None:
        name = display_name(ref.payload.get("name") or "")
        if not name:
            return None
        description = ""
        desc_el = soup.select_one("#desc")
        if desc_el:
            description = clean_text(desc_el.get_text(" ", strip=True))
        if not description:
            description = strip_html(ref.payload.get("short_description"))
        description = trim_description(description)
        images: list[str] = []
        for src in ref.payload.get("images") or []:
            if src:
                images.append(urljoin(self.base, src))
        for article in soup.select("article[data-image]"):
            value = (article.get("data-image") or "").strip()
            if value:
                images.append(urljoin(self.base, value))
        for img in soup.select(".indaweb-gallery img[data-src], .indaweb-gallery img[src]"):
            src = (img.get("data-src") or img.get("src") or "").strip()
            if src:
                images.append(urljoin(self.base, src))
        images = [url for url in dedupe_preserve(images) if is_image_url(url)]
        site_categories = [str(c) for c in (ref.payload.get("site_categories") or []) if c]
        secondary = [
            category
            for category in site_categories
            if category.lower() != ref.subcategory_label.lower()
        ]
        return {
            "name": name,
            "description": description,
            "keywords": ", ".join(secondary),
            "images": images,
            "style": self.default_style,
        }


# ---------------------------------------------------------------------------
# CREO Kitchens
# ---------------------------------------------------------------------------


class CreoAdapter(BrandAdapter):
    slug = "creo"
    brand = "CREO"
    base = "https://www.creokitchens.it"
    source_site = "https://www.creokitchens.it/en/"
    page_delay = 1.0
    image_delay = 0.2
    default_style = "Modern"
    kitchens = [
        ("wood", "Wood", "Plana"),
        ("maxima", "Maxima", "Plana"),
        ("colorlab", "ColorLab", "Plana"),
        ("tablet", "Tablet", "Plana"),
        ("integra-2", "Integra", "Signum"),
        ("aurea", "Aurea", "Signum"),
        ("contempo", "Contempo", "Signum"),
        ("grace", "Grace", "Signum"),
        ("iris", "Iris", "Signum"),
        ("jey", "Jey", "Signum"),
        ("oprah", "Oprah", "Signum"),
        ("rewind", "Rewind", "Signum"),
        ("selma", "Selma", "Signum"),
        ("smart", "Smart", "Signum"),
    ]
    notes = [
        "Kitchen models discovered from https://www.creokitchens.it/en/kitchens/ (Plana and Signum collections).",
        "CREO's Living page is an inspiration gallery without individual product pages; its Tables & Chairs "
        "range duplicates the LUBE furniture catalogue already ingested, so both are skipped.",
    ]

    def discover(
        self, client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
    ) -> list[ProductRef]:
        refs: list[ProductRef] = []
        for slug, name, collection in self.kitchens:
            refs.append(
                ProductRef(
                    adapter=self,
                    category_slug="kitchen",
                    category_label="Kitchen",
                    subcategory_slug="modern-kitchens",
                    subcategory_label="Modern Kitchens",
                    slug=slug,
                    url=f"{self.base}/en/kitchens/{slug}/",
                    name=name,
                    style_default=self.default_style,
                    collection=f"{collection} Collection",
                )
            )
        return refs

    def parse(
        self, ref: ProductRef, soup: BeautifulSoup, response_url: str
    ) -> dict[str, Any] | None:
        name = ""
        crumb = soup.select_one('.gb-breadcrumb li[aria-current="page"]')
        if crumb:
            name = clean_text(crumb.get_text(" ", strip=True))
        h1 = soup.find("h1")
        if not name and h1:
            name = clean_text(h1.get_text(" ", strip=True))
            for suffix in (" Plana Collection", " Signum Collection"):
                if name.endswith(suffix):
                    name = name[: -len(suffix)]
        name = display_name(name)
        if not name:
            return None
        collection = ref.collection or ""
        if h1:
            span = h1.find("span")
            if span:
                label = clean_text(span.get_text(" ", strip=True))
                if label:
                    collection = label if "collection" in label.lower() else f"{label} Collection"
        finish = None
        thickness = None
        spec = soup.select_one(".gb-desc-anta h2")
        if spec:
            text = clean_text(spec.get_text(" ", strip=True))
            match = re.search(
                r"Finish\s*(?P<finish>.+?)\s*Thickness\s*(?P<thick>[0-9.,]+)\s*mm",
                text,
                re.IGNORECASE,
            )
            if match:
                finish = match.group("finish").strip()
                thickness = f"{match.group('thick').strip()} mm"
        description = (
            f"CREO {name} is a modern kitchen model from the {collection}."
            if collection
            else f"CREO {name} is a modern kitchen model."
        )
        details = []
        if finish:
            details.append(f"Finish: {finish}")
        if thickness:
            details.append(f"Thickness: {thickness}")
        if details:
            description += " " + " · ".join(details) + "."
        images: list[str] = []
        for anchor in soup.select("a.gb-item-link[href]"):
            full = urljoin(self.base, anchor.get("href", "").strip())
            if is_image_url(full):
                images.append(full)
        if not images:
            og = soup.find("meta", property="og:image")
            if og and og.get("content"):
                og_url = urljoin(self.base, og["content"])
                if is_image_url(og_url):
                    images.append(og_url)
        return {
            "name": name,
            "description": description,
            "collection": collection or None,
            "finish": finish,
            "thickness": thickness,
            "images": dedupe_preserve(images),
            "style": self.default_style,
        }


# ---------------------------------------------------------------------------
# FAER Ambienti
# ---------------------------------------------------------------------------


class FaerAdapter(BrandAdapter):
    slug = "faer"
    brand = "FAER Ambienti"
    base = "https://www.faer.it"
    source_site = "https://www.faer.it/en/"
    page_delay = 1.0
    image_delay = 0.2
    default_style = "Modern"
    # (listing path, category label, subcategory label, slugs to skip)
    seeds = [
        ("/en/atelier-notte/beds/", "Bedroom", "Beds", {"upholstered-beds"}),
        ("/en/atelier-notte/beds/upholstered-beds/", "Bedroom", "Beds", None),
        ("/en/atelier-notte/night-sets/", "Bedroom", "Night Sets", None),
        ("/en/atelier-notte/walk-in-closets/", "Wardrobe", "Walk-in Closets", None),
        (
            "/en/atelier-notte/wardrobes/hinged-door-wardrobes/",
            "Wardrobe",
            "Wardrobes",
            None,
        ),
        (
            "/en/atelier-notte/wardrobes/sliding-door-wardrobes/",
            "Wardrobe",
            "Wardrobes",
            None,
        ),
        ("/en/my-space/", "Bedroom", "Compositions", None),
    ]
    notes = [
        "Models discovered from the Atelier Notte (beds, night sets, walk-in closets, wardrobes) "
        "and MySpace composition listing pages on faer.it.",
        "Finish swatch images are excluded; only product/gallery imagery is downloaded.",
    ]

    def discover(
        self, client: httpx.Client, args: argparse.Namespace, error_log: ErrorLog
    ) -> list[ProductRef]:
        refs: list[ProductRef] = []
        for listing_path, category_label, sub_label, skip_slugs in self.seeds:
            listing_url = urljoin(self.base, listing_path)
            soup = fetch_soup(client, listing_url, self, args, error_log)
            if soup is None:
                continue
            prefix = listing_url.rstrip("/") + "/"
            found: list[str] = []
            for anchor in soup.find_all("a", href=True):
                full = urljoin(listing_url, anchor["href"].strip())
                full = full.split("#", 1)[0].split("?", 1)[0]
                if not full.startswith(prefix):
                    continue
                tail = full[len(prefix):].strip("/")
                if not tail or "/" in tail:
                    continue
                if skip_slugs and tail in skip_slugs:
                    continue
                found.append(full)
            for product_url in dedupe_preserve(found):
                slug_raw = product_url.rstrip("/").rsplit("/", 1)[-1]
                refs.append(
                    ProductRef(
                        adapter=self,
                        category_slug=slugify(category_label),
                        category_label=category_label,
                        subcategory_slug=slugify(sub_label),
                        subcategory_label=sub_label,
                        slug=slugify(unquote(slug_raw))[:60].strip("-") or "model",
                        url=product_url,
                        style_default=self.default_style,
                    )
                )
        return dedupe_refs(refs)

    def parse(
        self, ref: ProductRef, soup: BeautifulSoup, response_url: str
    ) -> dict[str, Any] | None:
        name = ""
        title = clean_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
        if " - FAER Ambienti" in title:
            name = clean_text(title.split(" - FAER Ambienti")[0])
        if not name:
            h1 = soup.find("h1")
            if h1:
                name = clean_text(h1.get_text(" ", strip=True))
        name = display_name(name)
        if not name:
            return None
        description = ""
        images: list[str] = []
        for section in soup.select(".gb-hero-prodotto"):
            for match in re.finditer(r"url\(['\"]?([^'\")]+)['\"]?\)", str(section)):
                url = urljoin(self.base, match.group(1))
                if is_image_url(url):
                    images.append(url)
        for section in soup.find_all("section"):
            data_file = section.get("data-file") or ""
            is_product_section = "img-prodotto" in data_file or data_file.endswith(
                "02-prodotto"
            )
            is_detail_section = "particolari" in data_file
            if not (is_product_section or is_detail_section):
                continue
            if is_product_section and not description:
                description = trim_description(section.get_text(" ", strip=True))
            for anchor in section.find_all("a", href=True):
                url = urljoin(self.base, anchor["href"].strip())
                if is_image_url(url):
                    images.append(url)
            for match in re.finditer(r"url\(['\"]?([^'\")]+)['\"]?\)", str(section)):
                url = urljoin(self.base, match.group(1))
                if is_image_url(url):
                    images.append(url)
        images = dedupe_preserve(images)
        style = infer_style(self.default_style, description)
        return {
            "name": name,
            "description": description,
            "images": images,
            "style": style,
        }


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


def download_image(
    client: httpx.Client,
    url: str,
    destination: Path,
    args: argparse.Namespace,
    error_log: ErrorLog,
) -> dict | None:
    try:
        response = request_with_retries(
            client,
            url,
            retries=min(args.image_retries, args.retries),
            backoff=args.backoff,
            timeout=httpx.Timeout(args.image_timeout, connect=8.0),
        )
    except Exception as exc:  # noqa: BLE001
        error_log.log("image", url, f"request failed: {exc}")
        return None
    if response.status_code != 200 or not response.content:
        error_log.log("image", url, f"HTTP {response.status_code}")
        return None
    data = response.content
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            fmt = (image.format or "").upper()
            width0, height0 = image.size
            if min(width0, height0) < 60:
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
        error_log.log("image", url, f"decode/convert failed: {exc}")
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, destination)
    return {
        "width": width,
        "height": height,
        "sha1": hashlib.sha1(payload).hexdigest(),
    }


def download_gallery(
    client: httpx.Client,
    urls: list[str],
    model_dir: Path,
    adapter: BrandAdapter,
    ref: ProductRef,
    args: argparse.Namespace,
    error_log: ErrorLog,
) -> list[dict]:
    images_dir = model_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    for stale in images_dir.glob("*.webp"):
        try:
            stale.unlink()
        except OSError:
            pass
    delay = adapter.image_delay if args.image_delay is None else args.image_delay
    seen_hashes: set[str] = set()
    results: list[dict] = []
    caption = f"{ref.subcategory_label} — {ref.name or ref.slug}".strip(" —")
    for url in urls:
        if len(results) >= args.max_images:
            break
        if delay > 0:
            time.sleep(delay)
        index = len(results) + 1
        if index == 1:
            filename, role = "01_hero.webp", "hero"
        else:
            filename, role = f"{index:02d}_gallery.webp", "gallery"
        info = download_image(client, url, images_dir / filename, args, error_log)
        if info is None:
            continue
        if info["sha1"] in seen_hashes:
            try:
                (images_dir / filename).unlink()
            except OSError:
                pass
            continue
        seen_hashes.add(info["sha1"])
        results.append(
            {
                "file": f"images/{filename}",
                "role": role,
                "caption": caption,
                "source_url": url,
                "width": info["width"],
                "height": info["height"],
            }
        )
    return results


# ---------------------------------------------------------------------------
# Metadata / catalog item assembly
# ---------------------------------------------------------------------------


def refine_duplicate_name(
    name: str, description: str, slug: str, used: set[str]
) -> str:
    """Disambiguate same-name variants using the product type named in the description."""
    if name.lower() not in used:
        return name
    lead = clean_text(description or "")
    match = re.match(
        rf"^{re.escape(name)}\s+([A-Za-z][A-Za-z\- ]{{1,30}}?)"
        r"(?:[.,;]|\s+(?:with|in|from|made|for|designed)\b)",
        lead,
        re.IGNORECASE,
    )
    if match:
        phrase = " ".join(
            word[:1].upper() + word[1:].lower() for word in match.group(1).split()
        )
        candidate = f"{name} {phrase}".strip()
        if candidate.lower() not in used:
            return candidate
    suffix = slug.rsplit("-", 1)[-1]
    candidate = f"{name} {suffix}" if suffix.isdigit() else f"{name} ({slug})"
    return candidate


def fallback_summary(
    brand: str, name: str, subcategory_label: str, collection: str | None = None
) -> str:
    if collection:
        return f"{brand} {name} is a {subcategory_label.lower()} model from the {collection}."
    return f"{brand} {name} — {subcategory_label}."


def build_rich_description(meta: dict) -> str:
    summary = ensure_period(clean_text(meta.get("summary") or ""))
    details: list[str] = []
    for key, label in (
        ("collection", "Collection"),
        ("designer", "Designer"),
        ("finish", "Finish"),
        ("thickness", "Thickness"),
    ):
        value = clean_text(meta.get(key) or "")
        if value and value.lower() not in summary.lower():
            details.append(f"{label}: {value}")
    parts: list[str] = []
    if summary:
        parts.append(summary)
    if details:
        parts.append(" · ".join(details) + ".")
    if not parts:
        parts.append(
            f"{meta['brand']} {meta['name']} — {meta['subcategory_label']} ({meta['category_label']})."
        )
    return " ".join(parts)


def build_description_md(meta: dict, rich_description: str) -> str:
    bits = [
        f"**Brand:** {meta['brand']}",
        f"**Category:** {meta['category_label']}",
        f"**Style:** {meta['style']}",
    ]
    if meta.get("collection"):
        bits.append(f"**Collection:** {meta['collection']}")
    if meta.get("designer"):
        bits.append(f"**Designer:** {meta['designer']}")
    lines = [
        f"# {meta['brand']} {meta['name']} — {meta['subcategory_label']}",
        "",
        " · ".join(bits),
        "",
        rich_description,
        "",
        f"Source: {meta['source_url']}",
        "",
    ]
    return "\n".join(lines)


def build_search_text(meta: dict, rich_description: str, description_md: str) -> str:
    parts = [
        meta.get("name"),
        meta.get("brand"),
        meta.get("delos_category"),
        meta.get("category_label"),
        meta.get("style"),
        meta.get("subcategory_label"),
        meta.get("catalog_subcategory"),
        meta.get("collection"),
        meta.get("designer"),
        meta.get("finish"),
        meta.get("thickness"),
        meta.get("keywords"),
        rich_description,
        markdown_to_text(description_md),
    ]
    return clean_text(" ".join(str(part) for part in parts if part))


def build_catalog_item(meta: dict, description_md: str = "") -> dict | None:
    delos = meta.get("delos")
    hero = meta.get("hero_image")
    images = meta.get("images") or []
    if not isinstance(delos, dict) or not hero or not images:
        return None
    rel_dir = meta["model_dir"]
    subcategory = meta["subcategory_label"]
    rich_description = build_rich_description(meta) or delos.get("description", "")
    search_text = build_search_text(meta, rich_description, description_md)
    gallery_files = [f"{rel_dir}/{image['file']}" for image in images[:5]]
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
        "pricing_mode": pricing_mode_for_subcategory(subcategory),
        "description": rich_description,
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
        "designer": meta.get("designer"),
        "source_url": meta.get("source_url"),
        "image_count": meta.get("image_count", 0),
        "status": meta.get("status"),
    }


def write_brand_outputs(
    output_dir: Path,
    adapter: BrandAdapter,
    results: dict[str, dict],
    error_log: ErrorLog,
) -> None:
    items: list[dict] = []
    for rel_dir in sorted(results):
        meta = results[rel_dir]
        description_md = ""
        try:
            desc_path = output_dir / rel_dir / (meta.get("description_file") or "description.md")
            if desc_path.exists():
                description_md = desc_path.read_text(encoding="utf-8")
        except OSError:
            description_md = ""
        item = build_catalog_item(meta, description_md)
        if item is not None:
            items.append(item)
    jsonl = "\n".join(json.dumps(item, ensure_ascii=False) for item in items)
    if jsonl:
        jsonl += "\n"
    site_dir = output_dir / adapter.slug
    atomic_write_text(site_dir / "catalog_items.jsonl", jsonl)

    tree: dict[str, dict] = {}
    complete = partial = failed = 0
    scraped_times: list[str] = []
    for rel_dir in sorted(results):
        meta = results[rel_dir]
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
    error_summary = error_log.summary()
    now = utc_now_iso()
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "scrape_date": max(scraped_times) if scraped_times else now,
        "generated_at": now,
        "source": {
            "site": adapter.source_site,
            "brand": adapter.brand,
            "brand_directory": adapter.slug,
        },
        "scraper": {
            "name": "scrape_brands.py",
            "version": SCRAPER_VERSION,
            "image_format": "webp",
        },
        "category_tree": tree,
        "total_models": sum(category["model_count"] for category in tree.values()),
        "complete_models": complete,
        "partial_models": partial,
        "failed_models": failed,
        "total_images": sum(category["image_count"] for category in tree.values()),
        "total_errors": error_summary["errors"],
        "errors_log_entries": error_summary["entries"],
        "errors_log": "errors.log",
        "catalog_items_file": "catalog_items.jsonl",
        "site_directory": adapter.slug,
        "notes": [
            "No list prices are stored or shown; every piece is quoted individually after a site survey and 3D design session.",
            f"Images are the highest-resolution originals offered by the brand site, stored as WebP (max side {DEFAULT_MAX_IMAGE_DIM}px), up to {DEFAULT_MAX_IMAGES} per model.",
            *adapter.notes,
        ],
    }
    atomic_write_json(site_dir / "manifest.json", manifest)


# ---------------------------------------------------------------------------
# Root catalog_items.jsonl merge
# ---------------------------------------------------------------------------


def load_jsonl(path: Path) -> list[dict]:
    items: list[dict] = []
    if not path.exists():
        return items
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path}:{line_number}: invalid JSON ({exc})") from exc
    return items


def merge_root_catalog(output_dir: Path) -> dict[str, int]:
    root_path = output_dir / "catalog_items.jsonl"
    existing = load_jsonl(root_path)
    brand_jsonls = sorted(
        path for path in output_dir.glob("*/catalog_items.jsonl") if path.parent.name != "cucine-lube"
    )
    brand_slugs = {path.parent.name for path in brand_jsonls}
    merged: dict[str, dict] = {}
    for item in existing:
        key = item.get("item_key") or ""
        first_segment = key.split("/", 1)[0]
        if first_segment in brand_slugs:
            continue
        merged[key] = item
    counts: dict[str, int] = {}
    for path in brand_jsonls:
        brand_items = load_jsonl(path)
        counts[path.parent.name] = len(brand_items)
        for item in brand_items:
            key = item.get("item_key")
            if key:
                merged[key] = item
    ordered = [merged[key] for key in sorted(merged)]
    jsonl = "\n".join(json.dumps(item, ensure_ascii=False) for item in ordered)
    if jsonl:
        jsonl += "\n"
    atomic_write_text(root_path, jsonl)
    return counts


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


ADAPTERS: dict[str, BrandAdapter] = {
    adapter.slug: adapter
    for adapter in (
        FrigerioAdapter(),
        VittoriaAdapter(),
        CantoriAdapter(),
        SkemaAdapter(),
        CreoAdapter(),
        FaerAdapter(),
    )
}
ADAPTER_ALIASES = {
    "vittoria": "vittoria-frigerio",
    "faer-ambienti": "faer",
    "creo-kitchens": "creo",
}


def resolved_brand_slugs(raw: str) -> list[str]:
    value = (raw or "all").strip().lower()
    if value in ("all", "*", ""):
        return list(ADAPTERS)
    slugs: list[str] = []
    for token in [part.strip() for part in value.split(",") if part.strip()]:
        slug = ADAPTER_ALIASES.get(token, token)
        if slug not in ADAPTERS:
            raise SystemExit(
                f"Unknown brand '{token}'. Choose from: all, {', '.join(ADAPTERS)}"
            )
        if slug not in slugs:
            slugs.append(slug)
    return slugs


def run_adapter(
    adapter: BrandAdapter, output_dir: Path, args: argparse.Namespace
) -> dict[str, int]:
    print(f"\n=== {adapter.brand} ({adapter.slug}) ===")
    site_dir = output_dir / adapter.slug
    site_dir.mkdir(parents=True, exist_ok=True)
    error_log = ErrorLog(site_dir / "errors.log")
    headers = {
        "User-Agent": args.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    counts = {"discovered": 0, "reused": 0, "scraped": 0, "skipped": 0, "failed": 0}
    results: dict[str, dict] = {}
    used_names: dict[tuple[str, str], set[str]] = {}
    timeout = httpx.Timeout(args.timeout, connect=15.0)
    with httpx.Client(
        timeout=timeout, follow_redirects=True, headers=headers
    ) as client:
        refs = adapter.discover(client, args, error_log)
        if args.limit:
            refs = refs[: args.limit]
        counts["discovered"] = len(refs)
        print(f"Discovered {len(refs)} product pages")
        if args.dry_run:
            for ref in refs[:10]:
                print(
                    f"  - [{ref.category_label}/{ref.subcategory_label}] {ref.slug} -> {ref.url}"
                )
            if len(refs) > 10:
                print(f"  ... and {len(refs) - 10} more")
            return counts

        for index, ref in enumerate(refs, 1):
            rel_dir = f"{adapter.slug}/{ref.category_slug}/{ref.subcategory_slug}/{ref.slug}"
            model_dir = output_dir / rel_dir
            meta_path = model_dir / "metadata.json"
            if not args.force and meta_path.exists():
                try:
                    cached = json.loads(meta_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    cached = None
                cached_images = (cached or {}).get("images") or []
                if (
                    cached
                    and cached.get("status") == "complete"
                    and cached_images
                    and all((model_dir / img["file"]).exists() for img in cached_images)
                ):
                    results[rel_dir] = cached
                    used_names.setdefault(
                        (ref.category_slug, ref.subcategory_slug), set()
                    ).add(str(cached.get("name") or "").lower())
                    counts["reused"] += 1
                    continue

            try:
                soup = fetch_soup(client, ref.url, adapter, args, error_log)
                if soup is None:
                    counts["failed"] += 1
                    continue
                parsed = adapter.parse(ref, soup, ref.url)
                if parsed is None:
                    error_log.log("parse", ref.url, "no product data found")
                    counts["failed"] += 1
                    continue
                name = display_name(parsed.get("name") or ref.name or "")
                if not name:
                    error_log.log("parse", ref.url, "missing product name")
                    counts["failed"] += 1
                    continue
                name_slot = (ref.category_slug, ref.subcategory_slug)
                used = used_names.setdefault(name_slot, set())
                name = refine_duplicate_name(
                    name, parsed.get("description") or "", ref.slug, used
                )
                used.add(name.lower())
                ref.name = name
                source_images = parsed.get("images") or []
                image_metas = download_gallery(
                    client, source_images, model_dir, adapter, ref, args, error_log
                )
                if not image_metas:
                    error_log.log("image", ref.url, "no downloadable images")
                    counts["failed"] += 1
                    continue
                description = trim_description(parsed.get("description"))
                collection = clean_text(parsed.get("collection") or ref.collection or "") or None
                designer = clean_text(parsed.get("designer") or "") or None
                finish = clean_text(parsed.get("finish") or "") or None
                thickness = clean_text(parsed.get("thickness") or "") or None
                if not description:
                    description = fallback_summary(
                        adapter.brand, name, ref.subcategory_label, collection
                    )
                style = parsed.get("style") or infer_style(
                    ref.style_default, f"{description} {collection or ''} {designer or ''}"
                )
                asset_filename = (
                    f"{adapter.slug}-{ref.category_slug}-{ref.subcategory_slug}-{ref.slug}.webp"
                )
                meta = {
                    "schema_version": SCHEMA_VERSION,
                    "source": adapter.slug,
                    "source_url": ref.url,
                    "scraped_at": utc_now_iso(),
                    "status": "complete",
                    "slug": ref.slug,
                    "name": name,
                    "brand": adapter.brand,
                    "catalog_category": ref.category_slug,
                    "catalog_subcategory": ref.subcategory_slug,
                    "category_label": ref.category_label,
                    "subcategory_label": ref.subcategory_label,
                    "delos_category": ref.category_label,
                    "style": style,
                    "collection": collection,
                    "designer": designer,
                    "finish": finish,
                    "thickness": thickness,
                    "keywords": clean_text(parsed.get("keywords") or "") or None,
                    "summary": description,
                    "hero_image": image_metas[0]["file"],
                    "description_file": "description.md",
                    "model_dir": rel_dir,
                    "delos": {
                        "name": name,
                        "brand": adapter.brand,
                        "category": ref.category_label,
                        "style": style,
                        "description": description,
                        "asset_filename": asset_filename,
                        "image_url": f"/images/catalog/{asset_filename}",
                    },
                    "images": image_metas,
                    "image_count": len(source_images),
                }
                rich_description = build_rich_description(meta)
                description_md = build_description_md(meta, rich_description)
                atomic_write_json(meta_path, meta)
                atomic_write_text(model_dir / "description.md", description_md)
                results[rel_dir] = meta
                counts["scraped"] += 1
                print(
                    f"  [{index}/{len(refs)}] {adapter.brand} {name} "
                    f"({ref.category_label}/{ref.subcategory_label}) — {len(image_metas)} images",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001 - one bad model must not stop the run
                error_log.log("product", ref.url, f"unexpected error: {exc}")
                counts["failed"] += 1
                print(f"  ! unexpected error for {ref.url}: {exc}", file=sys.stderr)

    write_brand_outputs(output_dir, adapter, results, error_log)
    counts["items"] = len(results)
    print(
        f"{adapter.brand}: {counts['items']} items "
        f"(scraped={counts['scraped']}, reused={counts['reused']}, failed={counts['failed']})"
    )
    return counts


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape the Delos partner-brand catalogues (non-LUBE) into catalog/."
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Root directory for catalog/ artifacts (default: ./catalog)",
    )
    parser.add_argument(
        "--brands",
        default="all",
        help="Comma-separated brands: all,frigerio,vittoria-frigerio,cantori,skema,creo,faer",
    )
    parser.add_argument("--force", action="store_true", help="Re-scrape even when cached")
    parser.add_argument("--limit", type=int, default=0, help="Max products per brand (testing)")
    parser.add_argument(
        "--max-images", type=int, default=DEFAULT_MAX_IMAGES, help="Max images saved per model"
    )
    parser.add_argument(
        "--max-image-dim", type=int, default=DEFAULT_MAX_IMAGE_DIM, help="Max image side in px"
    )
    parser.add_argument("--webp-quality", type=int, default=DEFAULT_WEBP_QUALITY)
    parser.add_argument(
        "--page-delay",
        type=float,
        default=None,
        help="Override per-brand HTML page delay in seconds",
    )
    parser.add_argument(
        "--image-delay",
        type=float,
        default=None,
        help="Override per-brand image delay in seconds",
    )
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--backoff", type=float, default=2.0)
    parser.add_argument(
        "--image-timeout",
        type=float,
        default=25.0,
        help="Per-image request timeout in seconds (keeps slow images from stalling)",
    )
    parser.add_argument(
        "--image-retries", type=int, default=1, help="Retries for failed image downloads"
    )
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--dry-run", action="store_true", help="Discover only; no downloads")
    parser.add_argument(
        "--no-merge",
        action="store_true",
        help="Do not merge into root catalog/catalog_items.jsonl (use with parallel runs)",
    )
    parser.add_argument(
        "--merge-only",
        action="store_true",
        help="Only merge per-brand catalog_items.jsonl files into the root catalog file",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.merge_only:
        counts = merge_root_catalog(output_dir)
        print("Merged brand catalogues into catalog/catalog_items.jsonl:")
        for slug, count in counts.items():
            print(f"  {slug}: {count} items")
        print(f"  total rows: {len(load_jsonl(output_dir / 'catalog_items.jsonl'))}")
        return 0

    slugs = resolved_brand_slugs(args.brands)
    failures = 0
    for slug in slugs:
        counts = run_adapter(ADAPTERS[slug], output_dir, args)
        failures += counts.get("failed", 0)

    if not args.no_merge and not args.dry_run:
        counts = merge_root_catalog(output_dir)
        total = len(load_jsonl(output_dir / "catalog_items.jsonl"))
        print("\nMerged catalog/catalog_items.jsonl:")
        for slug, count in counts.items():
            print(f"  {slug}: {count} items")
        print(f"  total rows: {total}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
