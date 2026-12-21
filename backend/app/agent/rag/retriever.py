"""SQLite FTS5 catalog retriever backed by the single-source-of-truth DB."""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import text

from ...repositories import ReadOnlyCatalogRepo
from ..normalizers import normalize_subcategory
from .base import BaseCatalogRetriever, CatalogSearchResult
from .indexer import ensure_catalog_fts

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "at", "by",
    "from", "is", "are", "was", "were", "be", "this", "that", "it", "as", "we", "our",
    "you", "your", "i", "my", "me", "please", "show", "want", "need", "looking",
}
# bm25 column weights: name, brand, category, style, subcategory, search_text
_BM25_ARGS = "8.0, 3.0, 2.0, 1.5, 2.5, 1.0"


class SQLiteFTSCatalogRetriever(BaseCatalogRetriever):
    """BM25 search over the SQLite FTS5 ``catalog_fts`` table with SQL filters.

    Metadata filters (brand / category / style / subcategory) are applied in SQL
    against ``catalog_items``. If FTS5 is unavailable or a query yields no
    matches, a clean LIKE/lexical filter fallback over ``CatalogItem`` is used.
    """

    def __init__(
        self,
        catalog_repo: ReadOnlyCatalogRepo,
        settings: Any | None = None,  # kept for call-site compatibility
    ):
        self.catalog_repo = catalog_repo
        self.settings = settings
        self._db = catalog_repo.session
        self._fts_ready = False
        self._fts_available = True

    def _ensure_ready(self) -> None:
        if self._fts_ready:
            return
        try:
            ensure_catalog_fts(self._db)
            self._fts_available = True
        except Exception as exc:  # noqa: BLE001 - retriever still works via LIKE
            logger.warning("SQLite FTS5 unavailable (%s); using LIKE fallback", exc)
            self._fts_available = False
        self._fts_ready = True

    @staticmethod
    def _tokens(query: str) -> list[str]:
        return [
            token
            for token in _TOKEN_RE.findall((query or "").lower())
            if len(token) > 1 and token not in _STOPWORDS
        ]

    @staticmethod
    def _match_expression(tokens: list[str], operator: str) -> str:
        parts: list[str] = []
        for token in tokens:
            if len(token) >= 4:
                parts.append(f'"{token}"*')
            else:
                parts.append(f'"{token}"')
        return f" {operator} ".join(parts)

    def _fts_search(
        self,
        match_expression: str,
        *,
        brand: str | None,
        category: str | None,
        style: str | None,
        subcategory: str | None,
        top_k: int,
    ) -> list[tuple[int, float]] | None:
        clauses = [
            "SELECT catalog_fts.rowid AS item_id, "
            f"bm25(catalog_fts, {_BM25_ARGS}) AS rank "
            "FROM catalog_fts "
            "JOIN catalog_items AS c ON c.id = catalog_fts.rowid "
            "WHERE catalog_fts MATCH :match_expr"
        ]
        params: dict[str, Any] = {"match_expr": match_expression, "limit": top_k}
        for column, value in (
            ("brand", brand),
            ("category", category),
            ("style", style),
            ("subcategory", subcategory),
        ):
            if value and str(value).strip():
                clauses.append(f"AND lower(c.{column}) = :{column}")
                params[column] = str(value).strip().lower()
        clauses.append("ORDER BY rank ASC, c.id ASC LIMIT :limit")
        try:
            rows = self._db.execute(text(" ".join(clauses)), params).fetchall()
        except Exception as exc:  # noqa: BLE001 - fall back to LIKE search
            logger.warning("FTS5 query failed (%s); using LIKE fallback", exc)
            return None
        return [(int(row[0]), -float(row[1])) for row in rows]

    def _fallback_search(
        self,
        query: str,
        *,
        brand: str | None,
        category: str | None,
        style: str | None,
        subcategory: str | None,
        top_k: int,
    ) -> list[CatalogSearchResult]:
        items = self.catalog_repo.filter_items(
            brand=brand, category=category, style=style, subcategory=subcategory
        )
        if not items:
            return []
        tokens = self._tokens(query)

        def lexical_score(item) -> int:
            haystack = " ".join(
                str(part or "")
                for part in (
                    item.name,
                    item.brand,
                    item.category,
                    item.style,
                    item.subcategory,
                    item.description,
                    item.search_text,
                )
            ).lower()
            return sum(1 for token in tokens if token in haystack)

        ranked = sorted(
            items,
            key=lambda item: (-lexical_score(item), item.id),
        )
        return [
            CatalogSearchResult(
                item=item,
                title=f"{item.brand} {item.name}",
                text=item.search_text or item.description,
                score=float(lexical_score(item)),
                source="catalog_fallback",
            )
            for item in ranked[:top_k]
        ]

    async def search(
        self,
        query: str,
        *,
        brand: str | None = None,
        category: str | None = None,
        style: str | None = None,
        subcategory: str | None = None,
        top_k: int = 3,
    ) -> list[CatalogSearchResult]:
        top_k = max(1, int(top_k))
        self._ensure_ready()
        normalized_subcategory = (
            normalize_subcategory(subcategory) if subcategory else None
        )
        tokens = self._tokens(query)

        results: list[CatalogSearchResult] = []
        seen_ids: set[int] = set()
        if self._fts_available and tokens:
            for operator in ("AND", "OR"):
                hits = self._fts_search(
                    self._match_expression(tokens, operator),
                    brand=brand,
                    category=category,
                    style=style,
                    subcategory=normalized_subcategory,
                    top_k=top_k,
                )
                if hits is None:
                    self._fts_available = False
                    break
                for item_id, score in hits:
                    if item_id in seen_ids:
                        continue
                    item = self.catalog_repo.get_by_id(item_id)
                    if item is None:
                        continue
                    seen_ids.add(item_id)
                    results.append(
                        CatalogSearchResult(
                            item=item,
                            title=f"{item.brand} {item.name}",
                            text=item.search_text or item.description,
                            score=score,
                            source="catalog_fts",
                        )
                    )
                    if len(results) >= top_k:
                        break
                if results:
                    break
        if not results:
            results = self._fallback_search(
                query,
                brand=brand,
                category=category,
                style=style,
                subcategory=normalized_subcategory,
                top_k=top_k,
            )
        return results[:top_k]
