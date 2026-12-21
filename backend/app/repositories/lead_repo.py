"""Session-scoped lead repository.

A ``ScopedLeadRepo`` instance is bound to exactly one ``session_id`` at
construction. It cannot read, modify, or delete any other session's lead.
"""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import Lead

ALLOWED_LEAD_FIELDS: frozenset[str] = frozenset(
    {
        "customer_name",
        "phone",
        "city",
        "space_type",
        "area_sqm",
        "preferred_style",
        "estimated_budget",
        "nearest_showroom_id",
        "ai_summary",
        "status",
        "intent_score",
        "budget_tier",
        "labels_json",
        "cities_json",
        "interests_json",
        "channel",
    }
)

_LIST_MERGE_FIELDS = ("labels_json", "cities_json", "interests_json")


def _dedupe_preserve_order(values) -> list[str]:
    """Case-insensitive dedupe preserving first-seen order and spelling."""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


class ScopedLeadRepo:
    def __init__(self, db: Session, session_id: str):
        if not session_id or not isinstance(session_id, str):
            raise ValueError("ScopedLeadRepo requires a non-empty session_id")
        self._db = db
        self._session_id = session_id

    def get_current_lead(self) -> Lead | None:
        return self._db.scalar(
            select(Lead)
            .where(Lead.session_id == self._session_id)
            .order_by(Lead.id.desc())
            .limit(1)
        )

    def upsert_current_lead(self, allowed_fields: dict) -> Lead:
        """Create or update this session's lead with a non-destructive merge.

        ``None``, blank strings, and empty lists are ignored so a later turn can
        never wipe previously captured fields (name, phone, city, area, ...).
        Labels, cities and interests are accumulated (union, case-insensitive)
        rather than replaced.
        """
        if not isinstance(allowed_fields, dict):
            raise ValueError("allowed_fields must be a dict")
        disallowed = set(allowed_fields) - ALLOWED_LEAD_FIELDS
        if disallowed:
            raise ValueError(f"Disallowed lead fields: {sorted(disallowed)}")

        updates: dict = {}
        for key, value in allowed_fields.items():
            if value is None:
                continue
            if isinstance(value, str):
                cleaned = value.strip()
                if not cleaned:
                    continue
                updates[key] = cleaned
                continue
            if isinstance(value, (list, tuple, set)):
                cleaned_values = _dedupe_preserve_order(value)
                if not cleaned_values:
                    continue
                updates[key] = cleaned_values
                continue
            updates[key] = value

        lead = self.get_current_lead()
        if lead is None:
            lead = Lead(session_id=self._session_id)
            lead.status = updates.get("status", "new")
            lead.intent_score = updates.get("intent_score", 0)
            lead.budget_tier = updates.get("budget_tier", "unknown")
            lead.labels_json = []
            lead.cities_json = []
            lead.interests_json = []
            lead.channel = updates.get("channel", "web")
            lead.admin_notified = False
            self._db.add(lead)
            updates = {
                k: v for k, v in updates.items()
                if k not in {"status", "intent_score", "budget_tier", "channel"}
            }

        for key in _LIST_MERGE_FIELDS:
            if key in updates:
                existing = list(getattr(lead, key) or [])
                merged = _dedupe_preserve_order([*existing, *updates.pop(key)])
                setattr(lead, key, merged)

        for key, value in updates.items():
            setattr(lead, key, value)

        self._db.flush()
        self._db.commit()
        self._db.refresh(lead)
        return lead

    def claim_admin_notification(self) -> bool:
        """Atomically claim the right to notify admins about this session's lead.

        ``UPDATE leads SET admin_notified = 1 WHERE session_id = :sid AND
        admin_notified = 0`` — returns ``True`` only for the single caller that
        wins the claim, guaranteeing notifications fire at most once.
        """
        result = self._db.execute(
            update(Lead)
            .where(Lead.session_id == self._session_id, Lead.admin_notified.is_(False))
            .values(admin_notified=True)
        )
        self._db.commit()
        return (result.rowcount or 0) > 0
