from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Showroom
from ..schemas import ShowroomOut

router = APIRouter(prefix="/showrooms", tags=["showrooms"])


@router.get("", response_model=list[ShowroomOut])
def list_showrooms(db: Session = Depends(get_db)):
    return db.scalars(select(Showroom).order_by(Showroom.id)).all()
