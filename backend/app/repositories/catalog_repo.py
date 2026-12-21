"""Read-only catalog access. Deliberately exposes no write/delete methods."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CatalogItem


class ReadOnlyCatalogRepo:
    def __init__(self, db: Session):
        self._db = db

    @property
    def session(self) -> Session:
        return self._db

    def get_all(self) -> list[CatalogItem]:
        return list(self._db.scalars(select(CatalogItem).order_by(CatalogItem.id)).all())

    def get_by_id(self, item_id: int) -> CatalogItem | None:
        try:
            return self._db.get(CatalogItem, int(item_id))
        except (TypeError, ValueError):
            return None

    def filter_items(
        self,
        brand: str | None = None,
        category: str | None = None,
        style: str | None = None,
        subcategory: str | None = None,
    ) -> list[CatalogItem]:
        stmt = select(CatalogItem).order_by(CatalogItem.id)
        if brand and brand.strip():
            stmt = stmt.where(func.lower(CatalogItem.brand) == brand.strip().lower())
        if category and category.strip():
            stmt = stmt.where(func.lower(CatalogItem.category) == category.strip().lower())
        if style and style.strip():
            stmt = stmt.where(func.lower(CatalogItem.style) == style.strip().lower())
        if subcategory and subcategory.strip():
            stmt = stmt.where(
                func.lower(CatalogItem.subcategory) == subcategory.strip().lower()
            )
        return list(self._db.scalars(stmt).all())
