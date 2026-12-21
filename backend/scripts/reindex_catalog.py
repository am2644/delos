#!/usr/bin/env python3
"""Rebuild the SQLite FTS5 catalog index (``catalog_fts``) from ``CatalogItem``.

Usage (from the ``backend/`` directory):

    python scripts/reindex_catalog.py
    python scripts/reindex_catalog.py --force
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.rag.indexer import rebuild_catalog_fts  # noqa: E402
from app.catalog_utils import backfill_catalog_items  # noqa: E402
from app.database import Base, SessionLocal, engine, ensure_catalog_schema  # noqa: E402
from app.seed import seed_database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild the SQLite FTS5 catalog index")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Kept for backwards compatibility; the index is always rebuilt",
    )
    parser.parse_args()

    Base.metadata.create_all(bind=engine)
    ensure_catalog_schema(engine)
    with SessionLocal() as db:
        seed_database(db)
        backfilled = backfill_catalog_items(db)
        info = rebuild_catalog_fts(db)

    print(f"catalog_fts: {info}")
    if backfilled:
        print(f"backfilled catalog items: {backfilled}")
    parity_ok = (
        info["catalog_items"] == info["fts_rows"] == info["distinct_fts_rows"]
        and info["duplicates"] == 0
        and info["missing"] == 0
        and info["extra"] == 0
    )
    return 0 if parity_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
