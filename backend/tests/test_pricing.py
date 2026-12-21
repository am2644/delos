import json

from app.agent.rag import SQLiteFTSCatalogRetriever
from app.agent.tools import calculate_price_estimate, search_catalog_rag
from app.repositories import ReadOnlyCatalogRepo
from app.services.estimate_service import is_per_unit, quote_guidance


async def _call_tool(tool_obj, args: dict, config: dict) -> str:
    result = await tool_obj.ainvoke(
        {"type": "tool_call", "name": tool_obj.name, "args": args, "id": "call_test"},
        config=config,
    )
    return result.content if hasattr(result, "content") else str(result)


def _config(db, sink: list[dict], **extra) -> dict:
    return {
        "configurable": {
            "catalog_repo": ReadOnlyCatalogRepo(db),
            "cards_sink": sink,
            **extra,
        }
    }


async def test_calculate_price_estimate_returns_quote_guidance_without_fake_prices(db):
    # Per-m² kitchen: no dollar amounts and no estimate_card.
    sink: list[dict] = []
    content = await _call_tool(
        calculate_price_estimate,
        {"area_sqm": 24, "catalog_item_id": 1},
        _config(db, sink),
    )
    payload = json.loads(content)
    assert payload["status"] == "quote_required"
    assert payload["pricing_mode"] == "per_sqm"
    assert payload["catalog_item_id"] == 1
    assert "does not publish list prices" in payload["message"]
    assert "site survey" in payload["message"]
    assert "$" not in content
    assert "estimated_min" not in content and "estimated_max" not in content
    assert not any(card.get("type") == "estimate_card" for card in sink)
    catalog_cards = [card for card in sink if card.get("type") == "catalog_card"]
    assert len(catalog_cards) == 1 and catalog_cards[0]["item"]["id"] == 1
    assert "price_per_sqm_min" not in catalog_cards[0]["item"]


async def test_calculate_price_estimate_per_unit_furniture_returns_quote_guidance(
    db, sample_catalog
):
    agata = next(item for item in sample_catalog if item.name == "Agata Table")
    assert is_per_unit(agata)

    sink: list[dict] = []
    content = await _call_tool(
        calculate_price_estimate,
        {"catalog_item_id": agata.id},
        _config(db, sink),
    )
    payload = json.loads(content)
    assert payload["status"] == "quote_required"
    assert payload["pricing_mode"] == "per_unit"
    assert payload["catalog_item_id"] == agata.id
    message = payload["message"].lower()
    assert "dimensions" in message and "finish" in message and "quantity" in message
    assert payload["next_steps"]
    assert "$" not in content
    assert not any(card.get("type") == "estimate_card" for card in sink)
    catalog_cards = [card for card in sink if card.get("type") == "catalog_card"]
    assert len(catalog_cards) == 1
    assert catalog_cards[0]["item"]["id"] == agata.id

    # Even if an area is supplied, per-unit furniture still returns quote guidance only.
    sink.clear()
    content_with_area = await _call_tool(
        calculate_price_estimate,
        {"area_sqm": 12, "catalog_item_id": agata.id},
        _config(db, sink),
    )
    assert json.loads(content_with_area)["pricing_mode"] == "per_unit"
    assert "$" not in content_with_area
    assert not any(card.get("type") == "estimate_card" for card in sink)

    # Resolution by subcategory also routes standalone furniture to quote guidance.
    sink.clear()
    by_subcategory = await _call_tool(
        calculate_price_estimate,
        {"subcategory": "Tables", "style": "Classic"},
        _config(db, sink),
    )
    assert json.loads(by_subcategory)["pricing_mode"] == "per_unit"
    assert not any(card.get("type") == "estimate_card" for card in sink)


def test_quote_guidance_has_no_price_numbers(db, sample_catalog):
    agata = next(item for item in sample_catalog if item.name == "Agata Table")
    brera = ReadOnlyCatalogRepo(db).get_by_id(1)
    for item in (agata, brera):
        guidance = quote_guidance(item)
        assert guidance["status"] == "quote_required"
        assert "$" not in json.dumps(guidance)
        assert "estimated_min" not in guidance
        assert "price_per_sqm_min" not in guidance


def test_estimate_api_returns_structured_quote_guidance(client, db, sample_catalog):
    agata = next(item for item in sample_catalog if item.name == "Agata Table")
    response = client.post(
        "/api/estimate", json={"area_sqm": 10, "catalog_item_id": agata.id}
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "quote_required"
    assert payload["pricing_mode"] == "per_unit"
    assert payload["catalog_item_id"] == agata.id
    assert "does not publish list prices" in payload["message"]
    assert "estimated_min" not in payload and "price_per_sqm_min" not in payload
    assert "$" not in json.dumps(payload)

    # Per-m² kitchen gets the same honest quote guidance.
    kitchen = client.post("/api/estimate", json={"area_sqm": 24, "catalog_item_id": 1})
    assert kitchen.status_code == 200
    assert kitchen.json()["pricing_mode"] == "per_sqm"
    assert kitchen.json()["status"] == "quote_required"


async def test_search_catalog_tool_returns_deduplicated_cards_and_price_hints(db, sample_catalog):
    sink: list[dict] = []
    config = _config(
        db,
        sink,
        retriever=SQLiteFTSCatalogRetriever(ReadOnlyCatalogRepo(db)),
        rag_top_k=6,
    )
    content = await _call_tool(
        search_catalog_rag,
        {"query": "modern chair sideboard dining table", "category": "Living"},
        config,
    )
    card_ids = [
        card["item"]["id"] for card in sink if card.get("type") == "catalog_card"
    ]
    assert card_ids
    assert len(card_ids) == len(set(card_ids))
    assert "id=" in content
    assert any("price on request" in line for line in content.splitlines())
    assert "$" not in content
