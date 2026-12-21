"""Retriever contract shared by local and future hosted RAG implementations."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from ...models import CatalogItem


@dataclass
class CatalogSearchResult:
    item: Optional[CatalogItem]
    title: str
    text: str
    score: float
    source: str  # catalog_fts | catalog_fallback | doc | catalog


class BaseCatalogRetriever(ABC):
    """Swappable retrieval interface used by agent tools."""

    @abstractmethod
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
        """Return the most relevant catalog items for a query."""
