import json

from app.config import PROJECT_ROOT


def test_catalog_api_exposes_gallery_images_defaulting_to_image_url(client):
    response = client.get("/api/catalog")
    assert response.status_code == 200
    items = response.json()
    assert items
    for item in items:
        assert isinstance(item["gallery_images"], list)
        assert item["gallery_images"]
        assert item["gallery_images"][0] == item["image_url"]
        assert "subcategory" in item
        assert item["pricing_mode"] in {"per_sqm", "per_unit"}
        assert "price_per_sqm_min" not in item
        assert "price_per_sqm_max" not in item


def test_scraped_gallery_images_resolve_to_webp_files_on_disk():
    catalog_file = PROJECT_ROOT / "catalog" / "catalog_items.jsonl"
    assert catalog_file.exists(), "scraped catalog/catalog_items.jsonl is required"
    public_dir = PROJECT_ROOT / "frontend" / "public"

    checked = 0
    multi_image_models = 0
    for line in catalog_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        gallery = item.get("gallery_images") or [item["image_url"]]
        assert 1 <= len(gallery) <= 5, f"{item.get('name')} has {len(gallery)} images"
        if len(gallery) > 1:
            multi_image_models += 1
        for url in gallery:
            assert url.startswith("/images/catalog/") and url.endswith(".webp"), url
            path = public_dir / url.lstrip("/")
            assert path.exists(), f"missing gallery asset {url}"
            assert path.stat().st_size > 0, f"empty gallery asset {url}"
            header = path.read_bytes()[:12]
            assert header[:4] == b"RIFF" and header[8:12] == b"WEBP", (
                f"not a WebP file: {url}"
            )
            checked += 1
    assert checked > 0
    assert multi_image_models > 0
