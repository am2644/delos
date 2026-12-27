from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

_settings = get_settings()
DATABASE_URL = _settings.database_url

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


_CATALOG_ITEM_COLUMN_MIGRATIONS = {
    "subcategory": "VARCHAR(80) NOT NULL DEFAULT ''",
    "pricing_mode": "VARCHAR(20) NOT NULL DEFAULT 'per_sqm'",
    "search_text": "TEXT NOT NULL DEFAULT ''",
    "source_url": "VARCHAR(300) NOT NULL DEFAULT ''",
    "gallery_images_json": "JSON",
}

_LEGACY_CATALOG_ITEM_COLUMNS_TO_DROP = ("price_per_sqm_min", "price_per_sqm_max")

_LEAD_COLUMN_MIGRATIONS = {
    "pipeline_status": "VARCHAR(20) NOT NULL DEFAULT 'new'",
    "notes": "TEXT",
    "cities_json": "JSON",
    "interests_json": "JSON",
}


def ensure_leads_schema(bind=None) -> None:
    """Add newer leads columns on existing SQLite databases (in-place)."""
    bind = bind or engine
    if not str(bind.url).startswith("sqlite"):
        return
    with bind.begin() as conn:
        table_rows = conn.exec_driver_sql("PRAGMA table_info(leads)").fetchall()
        if not table_rows:
            return
        existing = {row[1] for row in table_rows}
        for name, ddl in _LEAD_COLUMN_MIGRATIONS.items():
            if name not in existing:
                conn.exec_driver_sql(f"ALTER TABLE leads ADD COLUMN {name} {ddl}")


def ensure_catalog_schema(bind=None) -> None:
    """Add newer catalog_items columns on existing SQLite databases (in-place)."""
    bind = bind or engine
    if not str(bind.url).startswith("sqlite"):
        return
    with bind.begin() as conn:
        table_rows = conn.exec_driver_sql("PRAGMA table_info(catalog_items)").fetchall()
        if not table_rows:
            return
        existing = {row[1] for row in table_rows}
        for name, ddl in _CATALOG_ITEM_COLUMN_MIGRATIONS.items():
            if name not in existing:
                conn.exec_driver_sql(f"ALTER TABLE catalog_items ADD COLUMN {name} {ddl}")
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_catalog_items_subcategory "
            "ON catalog_items (subcategory)"
        )
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_catalog_items_pricing_mode "
            "ON catalog_items (pricing_mode)"
        )
        for name in _LEGACY_CATALOG_ITEM_COLUMNS_TO_DROP:
            if name in existing:
                conn.exec_driver_sql(f"ALTER TABLE catalog_items DROP COLUMN {name}")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
