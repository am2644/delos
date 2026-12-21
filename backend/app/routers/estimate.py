from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CatalogItem
from ..schemas import EstimateRequest, QuoteGuidanceResponse
from ..security import estimate_rate_limit
from ..services.estimate_service import quote_guidance

router = APIRouter(prefix="/estimate", tags=["estimate"])


@router.post("", response_model=QuoteGuidanceResponse, dependencies=[Depends(estimate_rate_limit)])
def create_estimate(payload: EstimateRequest, db: Session = Depends(get_db)):
    item = db.get(CatalogItem, payload.catalog_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Catalog item not found")
    return QuoteGuidanceResponse(**quote_guidance(item))
