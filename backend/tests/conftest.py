"""Offline test configuration.

Environment variables are set BEFORE importing the app so the test database lives
in a temporary directory (zero API calls, zero network access).
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_TMP_ROOT = Path(tempfile.mkdtemp(prefix="delos_test_"))

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_ROOT / 'test.db').as_posix()}"
os.environ["AGENT_MODE"] = "mock"
os.environ["LLM_PROVIDER"] = "openai"
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_ANALYZER_MODEL"] = ""
os.environ["STT_API_KEY"] = ""
os.environ["STT_BASE_URL"] = ""
os.environ["ADMIN_API_KEY"] = ""
os.environ["ADMIN_WEBHOOK_URL"] = ""
# Pin known test-only admin credentials so offline tests stay isolated from
# hardened local .env secrets.
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "delos2026"
os.environ["ADMIN_SESSION_SECRET"] = ""
os.environ["RATE_LIMIT_PER_MINUTE"] = "200"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AdminNotification,
    AppSetting,
    CatalogItem,
    ChatMessage,
    Lead,
    SessionUsage,
)
from app.security import reset_rate_limiters  # noqa: E402
from app.seed import seed_database  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _init_database():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as session:
        seed_database(session)
    yield
    shutil.rmtree(_TMP_ROOT, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_dynamic_tables():
    with SessionLocal() as session:
        for model in (AdminNotification, AppSetting, ChatMessage, Lead, SessionUsage):
            session.execute(delete(model))
        session.commit()
    reset_rate_limiters()
    yield


@pytest.fixture()
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def sample_catalog(db):
    """Representative scraped-catalog rows (removed after the test)."""
    items = [
        CatalogItem(
            name="Anita",
            brand="LUBE",
            category="Kitchen",
            style="Classic",
            subcategory="Borgo Antico Kitchens",
            pricing_mode="per_sqm",
            description=(
                "LUBE Anita is a classic kitchen model from the Borgo Antico collection, "
                "with a solid wood and masonry finish."
            ),
            search_text=(
                "Anita LUBE Kitchen Classic Borgo Antico Kitchens solid wood masonry "
                "finish borgo antico kitchen"
            ),
            image_url="/images/catalog/lube-kitchens-borgo-antico-anita.webp",
            gallery_images_json=["/images/catalog/lube-kitchens-borgo-antico-anita.webp"],
        ),
        CatalogItem(
            name="Modular Metal Bookcases",
            brand="LUBE",
            category="Living",
            style="Modern",
            subcategory="Bookcases",
            pricing_mode="per_sqm",
            description=(
                "LUBE Modular Metal Bookcases: modern living solution with a metal "
                "structure for the living area."
            ),
            search_text=(
                "Modular Metal Bookcases LUBE Living Modern Bookcases modular metal "
                "bookcases bookcase shelving living area"
            ),
            image_url="/images/catalog/lube-living-bookcases-modular-metal-bookcases.webp",
            gallery_images_json=[
                "/images/catalog/lube-living-bookcases-modular-metal-bookcases.webp"
            ],
        ),
        CatalogItem(
            name="Agata Table",
            brand="LUBE",
            category="Living",
            style="Classic",
            subcategory="Tables",
            pricing_mode="per_unit",
            description=(
                "Agata is a classic extendable dining table by LUBE with a wood structure. "
                "Materials: Wood structure · Type: Extendable."
            ),
            search_text=(
                "Agata Table LUBE Living Classic Tables extendable dining table wood "
                "structure"
            ),
            image_url="/images/catalog/lube-furniture-tables-agata.webp",
            gallery_images_json=["/images/catalog/lube-furniture-tables-agata.webp"],
        ),
        CatalogItem(
            name="Folk Chair",
            brand="LUBE",
            category="Living",
            style="Modern",
            subcategory="Chairs",
            pricing_mode="per_unit",
            description="Folk is a modern chair by LUBE with plastic material.",
            search_text=(
                "Folk Chair LUBE Living Modern Chairs modern chair plastic material "
                "seating"
            ),
            image_url="/images/catalog/lube-furniture-chairs-folk.webp",
            gallery_images_json=["/images/catalog/lube-furniture-chairs-folk.webp"],
        ),
        CatalogItem(
            name="Sideboards",
            brand="LUBE",
            category="Living",
            style="Modern",
            subcategory="Sideboards",
            pricing_mode="per_unit",
            description=(
                "LUBE Sideboards: modern living solution. Sideboards for storing things "
                "in the living area."
            ),
            search_text=(
                "Sideboards LUBE Living Modern Sideboards sideboard storage living area"
            ),
            image_url="/images/catalog/lube-living-sideboards-sideboards.webp",
            gallery_images_json=[
                "/images/catalog/lube-living-sideboards-sideboards.webp",
                "/images/catalog/lube-living-sideboards-sideboards-g2.webp",
            ],
        ),
    ]
    db.add_all(items)
    db.commit()
    for item in items:
        db.refresh(item)
    yield items
    for item in items:
        row = db.get(CatalogItem, item.id)
        if row is not None:
            db.delete(row)
    db.commit()
    from app.agent.rag.indexer import ensure_catalog_fts

    ensure_catalog_fts(db)


@pytest.fixture()
def settings_env(monkeypatch):
    """Temporarily override environment variables and refresh cached settings."""

    def apply(**values: str) -> None:
        for key, value in values.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()

    yield apply
    get_settings.cache_clear()
