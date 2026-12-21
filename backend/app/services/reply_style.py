"""Runtime app settings persisted in the ``app_settings`` table (admin-controlled)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import AppSetting

ARABIC_REPLY_STYLE_KEY = "arabic_reply_style"
ARABIC_STYLES = ("dialect", "formal")
DEFAULT_ARABIC_STYLE = "dialect"


def normalize_arabic_style(value: str | None) -> str:
    return value if value in ARABIC_STYLES else DEFAULT_ARABIC_STYLE


def get_arabic_reply_style(db: Session) -> str:
    row = db.get(AppSetting, ARABIC_REPLY_STYLE_KEY)
    return normalize_arabic_style(row.value if row else None)


def set_arabic_reply_style(db: Session, value: str) -> str:
    style = normalize_arabic_style(value)
    row = db.get(AppSetting, ARABIC_REPLY_STYLE_KEY)
    if row is None:
        db.add(AppSetting(key=ARABIC_REPLY_STYLE_KEY, value=style))
    else:
        row.value = style
    db.commit()
    return style
