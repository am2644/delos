"""Strictly typed, LLM-callable agent tools.

Security contract: session_id, repositories, retriever, notification service,
and the per-turn card sink are injected server-side through LangChain's
``RunnableConfig`` (``config["configurable"]``) — NEVER exposed as
LLM-controlled tool arguments. The only arguments the LLM sees are the
validated Pydantic schemas below.

Tools are pure read/compute operations. No DB write tools exist here; lead
persistence happens only in the dedicated ``analyze_and_score_lead`` node.
"""

from __future__ import annotations

import json
from typing import Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ..repositories import ReadOnlyCatalogRepo, ReadOnlyShowroomRepo
from ..schemas import (
    CatalogCard,
    CatalogItemOut,
    ShowroomCard,
    ShowroomOut,
)
from ..services.estimate_service import quote_guidance
from .normalizers import (
    normalize_brand,
    normalize_category,
    normalize_style,
    normalize_subcategory,
)
from .rag.base import BaseCatalogRetriever

MAX_CATALOG_CARDS_PER_TURN = 6

FEATURED_ORDER = {"Brera": 0.5, "Maxima": 0.45, "Dao Soft": 0.4, "George": 0.35}

SUBCATEGORY_HELP = (
    "Optional subcategory filter: Modern Kitchens, Classic Kitchens, Borgo Antico Kitchens, "
    "Sofas, Armchairs, Chairs, Poufs, Stools, Benches, Coffee Tables, Consoles, Tables, "
    "Sideboards, Bookcases, Complements, Decorative Cushions, Lighting, Mirrors, "
    "Home Decoration, Rugs, Vases, Outdoor Furniture, Beds, Night Sets, Night Tables, "
    "Bedroom Furniture, Wardrobes, Walk-in Closets, Compositions, Wooden Floors, "
    "SPC Floors, Technical Flooring, Outdoor Floors, Raised Floors, "
    "Wall and Ceiling Coverings, or Sound-Absorbing Coverings."
)


def _normalize_brand(value: str | None, catalog_repo: ReadOnlyCatalogRepo) -> str | None:
    return normalize_brand(value, [item.brand for item in catalog_repo.get_all()])


def _configurable(config: RunnableConfig | None) -> dict:
    if not config:
        return {}
    configurable = config.get("configurable") if isinstance(config, dict) else None
    return configurable if isinstance(configurable, dict) else {}


def _append_card(sink: object, card: dict) -> None:
    if not isinstance(sink, list):
        return
    card_type = card.get("type")
    if card_type == "catalog_card":
        existing_ids = [
            existing.get("item", {}).get("id")
            for existing in sink
            if isinstance(existing, dict) and existing.get("type") == "catalog_card"
        ]
        if len(existing_ids) >= MAX_CATALOG_CARDS_PER_TURN:
            return
        if card.get("item", {}).get("id") in existing_ids:
            return
    elif card_type == "showroom_card":
        data = card.get("data", {})
        for existing in sink:
            if isinstance(existing, dict) and existing.get("type") == "showroom_card":
                if existing.get("data", {}).get("id") == data.get("id"):
                    return
    sink.append(card)


def _price_label(item) -> str:
    return "price on request (tailored quote)"


# ---------------------------------------------------------------------------
# Tool argument schemas (the only surface the LLM controls)
# ---------------------------------------------------------------------------


class SearchCatalogArgs(BaseModel):
    query: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description=(
            "ALWAYS an ENGLISH normalized search query. Translate the customer's wording "
            "(English / Iraqi Arabic / Sorani Kurdish) into concise English keywords while "
            "keeping brand and model names intact (e.g. LUBE, CREO, Brera, Maxima, Dao Soft)."
        ),
    )
    brand: Optional[str] = Field(
        default=None,
        description="Optional brand filter: LUBE, CREO, FAER Ambienti, Frigerio, Vittoria Frigerio, CANTORI, SKEMA.",
    )
    category: Optional[str] = Field(
        default=None,
        description="Optional category filter: Kitchen, Wardrobe, Living, Bedroom, Flooring, or Outdoor.",
    )
    style: Optional[str] = Field(
        default=None,
        description=(
            "Optional style filter: Modern, Classic, or Minimal. Only set it when the "
            "customer stated a style (or the lead profile already has one); when the "
            "customer has not chosen a style yet, ask them which style they prefer "
            "instead of assuming Modern."
        ),
    )
    subcategory: Optional[str] = Field(
        default=None,
        description=SUBCATEGORY_HELP,
    )


class EstimateArgs(BaseModel):
    area_sqm: Optional[float] = Field(
        default=None,
        gt=0,
        le=5000,
        description=(
            "Optional approximate space area in square meters (m²) — helpful context for "
            "kitchens, wardrobes, flooring and architectural systems; never ask for m² for "
            "standalone furniture (tables, chairs, benches, sideboards, sofas, armchairs, "
            "beds, night sets, mirrors, lighting, decorations)."
        ),
    )
    catalog_item_id: Optional[int] = Field(
        default=None,
        description="Catalog item id when known from search_catalog_rag results.",
    )
    style: Optional[str] = Field(
        default=None,
        description="Optional style filter (Modern, Classic, Minimal) when no item id is known.",
    )
    brand: Optional[str] = Field(
        default=None,
        description="Optional brand filter (LUBE, CREO, ...) when no item id is known.",
    )
    subcategory: Optional[str] = Field(
        default=None,
        description=SUBCATEGORY_HELP + " Use this when no catalog_item_id is known.",
    )


class ShowroomArgs(BaseModel):
    city: Optional[str] = Field(
        default=None,
        max_length=80,
        description=(
            "Customer's Iraqi city or governorate name in English (e.g. Erbil, Baghdad, "
            "Sulaymaniyah, Kirkuk, Najaf, Karbala, Basra, Mosul, Duhok, Halabja, Tikrit). "
            "Every Iraqi city/governorate is mapped to its single nearest Delos showroom."
        ),
    )
    all_branches: bool = Field(
        default=False,
        description=(
            "Set true ONLY when the customer explicitly asks to see all Delos showroom "
            "branches. Otherwise keep false so only the single nearest showroom is returned."
        ),
    )


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@tool("search_catalog_rag", args_schema=SearchCatalogArgs)
async def search_catalog_rag(
    query: str,
    brand: Optional[str] = None,
    category: Optional[str] = None,
    style: Optional[str] = None,
    subcategory: Optional[str] = None,
    config: RunnableConfig = None,  # type: ignore[assignment]
) -> str:
    """Search the Delos International Italian catalog (SQLite FTS5) for matching pieces.

    IMPORTANT: Always translate and normalize the `query` argument into ENGLISH
    before calling this tool, regardless of whether the customer writes in
    English, Iraqi Arabic, or Sorani Kurdish. Keep brand and model names exactly
    as written (LUBE, CREO, FAER Ambienti, Frigerio, Vittoria Frigerio, CANTORI,
    SKEMA, Brera, Maxima, Dao Soft, George) and translate the descriptive words
    (e.g. "مطبخ مودرن" -> "modern kitchen", "چێشتخانە" -> "kitchen").
    Use short English keyword queries like "modern handleless kitchen with oak".

    Optionally pass canonical English metadata filters (brand / category / style /
    subcategory) to narrow the results. If the customer only names a category or
    brand without a style, ask which style they prefer (Modern, Classic, Minimal;
    kitchens also Borgo Antico) before calling this tool — never default to
    Modern. Returns concise item summaries; matching catalog cards are
    automatically attached to the UI response for this turn (strictly
    deduplicated by catalog item id).
    """
    cfg = _configurable(config)
    retriever: BaseCatalogRetriever = cfg["retriever"]
    catalog_repo: ReadOnlyCatalogRepo = cfg["catalog_repo"]
    top_k = int(cfg.get("rag_top_k") or 3)
    brand_value = _normalize_brand(brand, catalog_repo)
    category_value = normalize_category(category)
    style_value = normalize_style(style)
    subcategory_value = normalize_subcategory(subcategory)

    results = await retriever.search(
        query,
        brand=brand_value,
        category=category_value,
        style=style_value,
        subcategory=subcategory_value,
        top_k=top_k,
    )
    item_results = []
    seen_ids: set[int] = set()
    for result in results:
        if result.item is None or result.item.id in seen_ids:
            continue
        seen_ids.add(result.item.id)
        item_results.append(result)
    doc_results = [result for result in results if result.item is None]

    sink = cfg.get("cards_sink")
    if isinstance(sink, list):
        for result in item_results:
            card = CatalogCard(item=CatalogItemOut.model_validate(result.item)).model_dump(mode="json")
            _append_card(sink, card)

    lines: list[str] = []
    for result in item_results:
        item = result.item
        assert item is not None
        subcategory_label = item.subcategory or "General"
        lines.append(
            f"- id={item.id} | {item.brand} {item.name} | {item.category} / {subcategory_label} | "
            f"{item.style} | {_price_label(item)} | {item.description}"
        )
    if not item_results:
        for result in doc_results[:2]:
            snippet = " ".join(result.text.split())[:240]
            lines.append(f"- note ({result.title}): {snippet}")

    if not lines:
        return (
            "No catalog items matched that query. Try a broader English query, or relax the "
            "brand/category/style/subcategory filters."
        )
    return "Top catalog matches (English canonical SQLite FTS index):\n" + "\n".join(lines[:5])


@tool("calculate_price_estimate", args_schema=EstimateArgs)
async def calculate_price_estimate(
    area_sqm: Optional[float] = None,
    catalog_item_id: Optional[int] = None,
    style: Optional[str] = None,
    brand: Optional[str] = None,
    subcategory: Optional[str] = None,
    config: RunnableConfig = None,  # type: ignore[assignment]
) -> str:
    """Provide tailored pricing guidance for a Delos catalog item.

    Delos does not publish list prices online, so NEVER guess, invent, state or
    imply a price or numeric range. Always call this tool for any price, cost,
    budget or quote question. It resolves the item and returns a structured
    quote-required response (every piece is quoted individually after a site
    survey and 3D design session) plus the matching catalog_card — no
    estimate_card is emitted.

    Standalone furniture (tables, chairs, benches, sideboards, sofas, armchairs,
    beds, night sets, mirrors, lighting, decorations) is quoted per unit: never
    ask the customer for m²; its quote depends on dimensions, finish and
    quantity. For kitchens, wardrobes, flooring and architectural systems
    (bookcases, integrated living, partitions, panelling, walk-in closets,
    compositions), sharing the approximate area in m² helps the showroom team
    prepare the quote.
    """
    cfg = _configurable(config)
    catalog_repo: ReadOnlyCatalogRepo = cfg["catalog_repo"]

    item = None
    if catalog_item_id is not None:
        item = catalog_repo.get_by_id(catalog_item_id)
    if item is None:
        brand_value = _normalize_brand(brand, catalog_repo)
        style_value = normalize_style(style)
        subcategory_value = normalize_subcategory(subcategory)
        candidates = catalog_repo.filter_items(
            brand=brand_value,
            style=style_value,
            subcategory=subcategory_value,
        )
        if candidates:
            item = sorted(
                candidates,
                key=lambda candidate: (-FEATURED_ORDER.get(candidate.name, 0.0), candidate.id),
            )[0]
    if item is None:
        return (
            "I could not resolve a catalog item for that quote request. Ask the customer which "
            "brand, model or subcategory they prefer — or call search_catalog_rag first."
        )

    guidance = quote_guidance(item)
    sink = cfg.get("cards_sink")
    if isinstance(sink, list):
        _append_card(
            sink,
            CatalogCard(item=CatalogItemOut.model_validate(item)).model_dump(mode="json"),
        )
    return json.dumps(guidance, ensure_ascii=False)


@tool("find_nearest_showroom", args_schema=ShowroomArgs)
async def find_nearest_showroom(
    city: Optional[str] = None,
    all_branches: bool = False,
    config: RunnableConfig = None,  # type: ignore[assignment]
) -> str:
    """Find the nearest Delos International showroom branch for an Iraqi city.

    Use this for any branch, address, phone, WhatsApp, or working-hours question.
    Never fabricate branch addresses or phone numbers — always call this tool.
    Pass the customer's city/governorate in English (Erbil, Baghdad, Sulaymaniyah,
    Kirkuk, Najaf, Karbala, Basra, Mosul, Duhok, Halabja, Tikrit, ...). Every Iraqi
    city/governorate resolves to its single nearest Delos showroom, and only that
    one showroom card is attached to the UI response for this turn. Set
    all_branches=true only when the customer explicitly asks to see all branches.
    """
    cfg = _configurable(config)
    showroom_repo: ReadOnlyShowroomRepo = cfg["showroom_repo"]
    sink = cfg.get("cards_sink")

    if all_branches:
        showrooms = showroom_repo.get_all()
        if not showrooms:
            return "No Delos showrooms are currently available."
        if isinstance(sink, list):
            for showroom in showrooms:
                _append_card(
                    sink,
                    ShowroomCard(data=ShowroomOut.model_validate(showroom)).model_dump(
                        mode="json"
                    ),
                )
        lines = [
            f"{branch.name} — {branch.address}, {branch.city}. "
            f"Phone: {branch.phone}. WhatsApp: {branch.whatsapp_number}. "
            f"Working hours: {branch.working_hours}."
            for branch in showrooms
        ]
        return "Delos International showrooms:\n" + "\n".join(lines)

    cities = ", ".join(branch.city for branch in showroom_repo.get_all()) or "Erbil, Baghdad, Sulaymaniyah, Kirkuk"
    if not city or not city.strip():
        return (
            "Ask the customer which Iraqi city they are in so I can find the nearest "
            f"Delos showroom. Available showroom cities: {cities}."
        )

    showroom = showroom_repo.find_by_city(city)
    if showroom is None:
        return f"No Delos showroom found for '{city}'. Available showroom cities: {cities}."

    if isinstance(sink, list):
        _append_card(
            sink,
            ShowroomCard(data=ShowroomOut.model_validate(showroom)).model_dump(mode="json"),
        )

    return (
        f"{showroom.name} — {showroom.address}, {showroom.city}. "
        f"Phone: {showroom.phone}. WhatsApp: {showroom.whatsapp_number}. "
        f"Working hours: {showroom.working_hours}."
    )


TOOLS = [search_catalog_rag, calculate_price_estimate, find_nearest_showroom]
TOOL_REGISTRY = {tool_obj.name: tool_obj for tool_obj in TOOLS}
