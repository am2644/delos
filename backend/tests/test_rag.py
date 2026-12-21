from app.agent.rag import (
    SQLiteFTSCatalogRetriever,
    catalog_fts_stats,
    ensure_catalog_fts,
    rebuild_catalog_fts,
)
from app.repositories import ReadOnlyCatalogRepo


async def test_sqlite_fts_retriever_returns_relevant_lube_models_without_duplicates(
    db, sample_catalog
):
    retriever = SQLiteFTSCatalogRetriever(ReadOnlyCatalogRepo(db))

    # Modern kitchen (metadata filters: brand + category + style)
    modern_hits = await retriever.search(
        "modern kitchen",
        brand="LUBE",
        category="Kitchen",
        style="Modern",
        top_k=5,
    )
    modern_items = [hit.item for hit in modern_hits if hit.item is not None]
    assert modern_items
    assert all(
        item.brand == "LUBE" and item.category == "Kitchen" and item.style == "Modern"
        for item in modern_items
    )
    assert any(item.name == "Brera" for item in modern_items)
    ids = [item.id for item in modern_items]
    assert len(ids) == len(set(ids))
    assert all(hit.source == "catalog_fts" for hit in modern_hits)

    # Borgo Antico kitchen
    borgo_hits = await retriever.search("Borgo Antico", category="Kitchen", top_k=5)
    borgo_names = [hit.item.name for hit in borgo_hits if hit.item is not None]
    assert "Anita" in borgo_names
    assert all(
        hit.item.category == "Kitchen" for hit in borgo_hits if hit.item is not None
    )

    # Bookcase with subcategory filter (slug alias "bookcases")
    bookcase_hits = await retriever.search(
        "bookcase",
        category="Living",
        subcategory="bookcases",
        top_k=4,
    )
    bookcase_items = [hit.item for hit in bookcase_hits if hit.item is not None]
    assert bookcase_items
    assert any(item.name == "Modular Metal Bookcases" for item in bookcase_items)
    assert all(item.subcategory == "Bookcases" for item in bookcase_items)

    # Dining table with subcategory filter; per-unit furniture is exposed as such
    table_hits = await retriever.search(
        "dining table",
        category="Living",
        subcategory="Tables",
        top_k=4,
    )
    table_items = [hit.item for hit in table_hits if hit.item is not None]
    assert table_items
    assert table_items[0].name == "Agata Table"
    assert all(
        item.subcategory == "Tables" and item.pricing_mode == "per_unit"
        for item in table_items
    )

    # Style filter must exclude non-matching styles
    classic_hits = await retriever.search(
        "modern", category="Kitchen", style="Classic", top_k=5
    )
    assert classic_hits
    assert all(
        hit.item.style == "Classic" for hit in classic_hits if hit.item is not None
    )

    # Zero duplicate catalog_item_ids within any result set
    for hits in (modern_hits, borgo_hits, bookcase_hits, table_hits, classic_hits):
        hit_ids = [hit.item.id for hit in hits if hit.item is not None]
        assert len(hit_ids) == len(set(hit_ids))


async def test_sqlite_fts_retriever_falls_back_to_like_when_fts_has_no_matches(
    db, sample_catalog
):
    retriever = SQLiteFTSCatalogRetriever(ReadOnlyCatalogRepo(db))

    hits = await retriever.search(
        "zzzzqqqq", brand="LUBE", category="Kitchen", style="Modern", top_k=3
    )
    assert hits
    assert all(hit.source == "catalog_fallback" for hit in hits)
    assert all(
        hit.item is not None
        and hit.item.brand == "LUBE"
        and hit.item.category == "Kitchen"
        and hit.item.style == "Modern"
        for hit in hits
    )
    assert any(hit.item.name == "Brera" for hit in hits)

    # No matching filter -> no results (never fabricated).
    assert await retriever.search("anything", brand="NOT-A-BRAND") == []


def test_catalog_fts_parity_and_trigger_sync(db, sample_catalog):
    info = ensure_catalog_fts(db)
    assert info["catalog_items"] == info["fts_rows"] == info["distinct_fts_rows"]
    assert info["duplicates"] == 0
    assert info["missing"] == 0
    assert info["extra"] == 0

    rebuilt = rebuild_catalog_fts(db)
    assert rebuilt["status"] == "rebuilt"
    stats = catalog_fts_stats(db)
    assert stats["catalog_items"] == stats["fts_rows"] == stats["distinct_fts_rows"]
    assert stats["duplicates"] == 0

    # Triggers keep catalog_fts in sync on INSERT/UPDATE/DELETE.
    from app.models import CatalogItem

    item = CatalogItem(
        name="Nexa",
        brand="LUBE",
        category="Kitchen",
        style="Modern",
        subcategory="Modern Kitchens",
        pricing_mode="per_sqm",
        description="Nexa fenix laminate modern kitchen",
        search_text="Nexa LUBE Kitchen Modern Modern Kitchens fenix laminate kitchen",
        image_url="/images/catalog/lube-kitchens-modern-nexa.webp",
        gallery_images_json=["/images/catalog/lube-kitchens-modern-nexa.webp"],
    )
    db.add(item)
    db.commit()
    after_insert = catalog_fts_stats(db)
    assert after_insert["catalog_items"] == after_insert["fts_rows"]
    assert after_insert["duplicates"] == 0

    item.search_text = "Nexa updated search text"
    db.commit()
    after_update = catalog_fts_stats(db)
    assert after_update["catalog_items"] == after_update["fts_rows"]
    assert after_update["duplicates"] == 0

    db.delete(item)
    db.commit()
    after_delete = catalog_fts_stats(db)
    assert after_delete["catalog_items"] == after_delete["fts_rows"]
    assert after_delete["duplicates"] == 0
