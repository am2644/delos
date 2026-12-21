from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CatalogItem
from ..schemas import CatalogItemOut

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("", response_model=list[CatalogItemOut])
def list_catalog(
    style: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(CatalogItem).order_by(CatalogItem.id)
    if style:
        stmt = stmt.where(func.lower(CatalogItem.style) == style.lower())
    if category:
        stmt = stmt.where(func.lower(CatalogItem.category) == category.lower())
    return db.scalars(stmt).all()
