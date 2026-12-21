"""SQLite FTS5 retrieval layer for the Delos catalog (single source of truth)."""

from .base import BaseCatalogRetriever, CatalogSearchResult
from .indexer import (
    FTS_TABLE,
    catalog_fts_stats,
    ensure_catalog_fts,
    rebuild_catalog_fts,
)
from .retriever import SQLiteFTSCatalogRetriever

__all__ = [
    "BaseCatalogRetriever",
    "CatalogSearchResult",
    "FTS_TABLE",
    "SQLiteFTSCatalogRetriever",
    "catalog_fts_stats",
    "ensure_catalog_fts",
    "rebuild_catalog_fts",
]
