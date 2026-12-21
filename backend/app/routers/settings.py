from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..database import get_db
from ..schemas import SettingsOut, SettingsUpdateRequest
from ..services.reply_style import get_arabic_reply_style, set_arabic_reply_style

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/settings", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return SettingsOut(arabic_reply_style=get_arabic_reply_style(db))


@router.put("/settings", response_model=SettingsOut)
def update_settings(payload: SettingsUpdateRequest, db: Session = Depends(get_db)):
    style = set_arabic_reply_style(db, payload.arabic_reply_style)
    return SettingsOut(arabic_reply_style=style)
