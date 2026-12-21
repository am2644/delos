from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..database import get_db
from ..models import AdminNotification
from ..schemas import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "",
    response_model=list[NotificationOut],
    dependencies=[Depends(require_admin)],
)
def list_notifications(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(AdminNotification)
        .order_by(AdminNotification.created_at.desc(), AdminNotification.id.desc())
        .limit(limit)
    ).all()
    return [NotificationOut.model_validate(row) for row in rows]


@router.post(
    "/{notification_id}/read",
    response_model=NotificationOut,
    dependencies=[Depends(require_admin)],
)
def mark_notification_read(notification_id: int, db: Session = Depends(get_db)):
    row = db.get(AdminNotification, notification_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if not row.is_read:
        row.is_read = True
        db.add(row)
        db.commit()
        db.refresh(row)
    return NotificationOut.model_validate(row)
