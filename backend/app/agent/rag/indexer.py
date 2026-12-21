"""SQLite FTS5 index maintenance for the Delos catalog (single source of truth).

``CatalogItem`` rows are the only source of truth. A contentful FTS5 virtual
table (``catalog_fts``) mirrors them 1:1 (rowid == catalog_items.id) and is kept
in sync automatically by SQLite triggers on ``catalog_items``. ``ensure_catalog_fts``
repairs/rebuilds the index whenever it is missing, out of parity, or duplicated.
"""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

FTS_TABLE = "catalog_fts"
FTS_TRIGGERS = (
    "catalog_items_fts_ai",
    "catalog_items_fts_ad",
    "catalog_items_fts_au",
)

_CREATE_FTS_SQL = """
CREATE VIRTUAL TABLE catalog_fts USING fts5(
    name,
    brand,
    category,
    style,
    subcategory,
    search_text,
    tokenize = 'unicode61 remove_diacritics 2'
)
"""

_TRIGGER_SQL = (
    """
    CREATE TRIGGER catalog_items_fts_ai AFTER INSERT ON catalog_items BEGIN
        INSERT INTO catalog_fts(rowid, name, brand, category, style, subcategory, search_text)
        VALUES (
            new.id,
            coalesce(new.name, ''),
            coalesce(new.brand, ''),
            coalesce(new.category, ''),
            coalesce(new.style, ''),
            coalesce(new.subcategory, ''),
            coalesce(new.search_text, new.description, '')
        );
    END
    """,
    """
    CREATE TRIGGER catalog_items_fts_ad AFTER DELETE ON catalog_items BEGIN
        DELETE FROM catalog_fts WHERE rowid = old.id;
    END
    """,
    """
    CREATE TRIGGER catalog_items_fts_au AFTER UPDATE ON catalog_items BEGIN
        DELETE FROM catalog_fts WHERE rowid = old.id;
        INSERT INTO catalog_fts(rowid, name, brand, category, style, subcategory, search_text)
        VALUES (
            new.id,
            coalesce(new.name, ''),
            coalesce(new.brand, ''),
            coalesce(new.category, ''),
            coalesce(new.style, ''),
            coalesce(new.subcategory, ''),
            coalesce(new.search_text, new.description, '')
        );
    END
    """,
)

_INSERT_FTS_SQL = text(
    "INSERT INTO catalog_fts(rowid, name, brand, category, style, subcategory, search_text) "
    "VALUES (:item_id, :name, :brand, :category, :style, :subcategory, :search_text)"
)


def _drop_fts_objects(db: Session) -> None:
    conn = db.connection()
    for trigger in FTS_TRIGGERS:
        conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS {trigger}")
    conn.exec_driver_sql(f"DROP TABLE IF EXISTS {FTS_TABLE}")


def _create_fts_objects(db: Session) -> None:
    conn = db.connection()
    conn.exec_driver_sql(_CREATE_FTS_SQL)
    for sql in _TRIGGER_SQL:
        conn.exec_driver_sql(sql)


def catalog_fts_stats(db: Session) -> dict:
    """Counts used to verify 1:1 parity between catalog_items and catalog_fts."""
    catalog_items = int(
        db.execute(text("SELECT COUNT(*) FROM catalog_items")).scalar() or 0
    )
    try:
        fts_rows = int(db.execute(text(f"SELECT COUNT(*) FROM {FTS_TABLE}")).scalar() or 0)
        distinct_rows = int(
            db.execute(text(f"SELECT COUNT(DISTINCT rowid) FROM {FTS_TABLE}")).scalar() or 0
        )
        missing = int(
            db.execute(
                text(
                    "SELECT COUNT(*) FROM catalog_items AS c "
                    f"LEFT JOIN {FTS_TABLE} AS f ON f.rowid = c.id "
                    "WHERE f.rowid IS NULL"
                )
            ).scalar()
            or 0
        )
        extra = int(
            db.execute(
                text(
                    f"SELECT COUNT(*) FROM {FTS_TABLE} AS f "
                    "LEFT JOIN catalog_items AS c ON c.id = f.rowid "
                    "WHERE c.id IS NULL"
                )
            ).scalar()
            or 0
        )
    except Exception as exc:  # noqa: BLE001 - table may not exist yet
        logger.debug("catalog_fts stats unavailable: %s", exc)
        fts_rows = distinct_rows = 0
        missing = catalog_items
        extra = 0
    return {
        "catalog_items": catalog_items,
        "fts_rows": fts_rows,
        "distinct_fts_rows": distinct_rows,
        "duplicates": fts_rows - distinct_rows,
        "missing": missing,
        "extra": extra,
    }


def rebuild_catalog_fts(db: Session) -> dict:
    """Drop and rebuild ``catalog_fts`` + triggers from ``CatalogItem`` rows."""
    rows = db.execute(
        text(
            "SELECT id, name, brand, category, style, "
            "COALESCE(subcategory, ''), COALESCE(search_text, description, '') "
            "FROM catalog_items ORDER BY id"
        )
    ).fetchall()
    _drop_fts_objects(db)
    _create_fts_objects(db)
    payload = [
        {
            "item_id": int(row[0]),
            "name": row[1] or "",
            "brand": row[2] or "",
            "category": row[3] or "",
            "style": row[4] or "",
            "subcategory": row[5] or "",
            "search_text": row[6] or "",
        }
        for row in rows
    ]
    if payload:
        db.execute(_INSERT_FTS_SQL, payload)
    db.commit()
    stats = catalog_fts_stats(db)
    logger.info("Rebuilt catalog_fts: %s", stats)
    return {"status": "rebuilt", **stats}


def ensure_catalog_fts(db: Session) -> dict:
    """Create or repair ``catalog_fts`` so it exactly mirrors ``catalog_items``."""
    conn = db.connection()
    table_exists = (
        conn.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'catalog_fts'"
        ).scalar()
        is not None
    )
    trigger_names = {
        row[0]
        for row in conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall()
    }
    if not table_exists or not all(name in trigger_names for name in FTS_TRIGGERS):
        return rebuild_catalog_fts(db)
    stats = catalog_fts_stats(db)
    if (
        stats["catalog_items"] == stats["fts_rows"] == stats["distinct_fts_rows"]
        and stats["missing"] == 0
        and stats["extra"] == 0
    ):
        return {"status": "existing", **stats}
    return rebuild_catalog_fts(db)
