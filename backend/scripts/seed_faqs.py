"""Idempotently seed FAQs using DATABASE_URL (or the configured backend database)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select
from app.database import engine, SessionLocal
from app.models import FAQ, Showroom


def seed_faqs(db):
    branches = db.scalars(select(Showroom).order_by(Showroom.id)).all()
    records = {
        "factory_location": ("The factory is in Italy.", "المصنع يقع في إيطاليا.",
                             "المصنع موجود في إيطاليا.", "کارگەکە لە ئیتاڵیایە.", True),
    }
    for key, field in (("showroom_address", "address"), ("working_hours", "working_hours")):
        text = "; ".join(f"{b.city}: {getattr(b, field)}" for b in branches if getattr(b, field))
        records[key] = (text, text, text, text, bool(branches) and all(getattr(b, field) for b in branches))
    for key, values in records.items():
        faq = db.get(FAQ, key) or FAQ(key=key)
        faq.answer_en, faq.answer_ar_msa, faq.answer_ar_iraqi, faq.answer_ku, faq.is_active = values
        db.add(faq)
    db.commit()


if __name__ == "__main__":
    FAQ.__table__.create(engine, checkfirst=True)
    with SessionLocal() as session:
        seed_faqs(session)
