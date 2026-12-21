import uuid

import pytest

from app.repositories import (
    ReadOnlyCatalogRepo,
    ReadOnlyShowroomRepo,
    ScopedLeadRepo,
)


def _sid() -> str:
    return str(uuid.uuid4())


def test_scoped_lead_repo_isolation(db):
    sid_a = _sid()
    sid_b = _sid()
    repo_a = ScopedLeadRepo(db, sid_a)
    repo_b = ScopedLeadRepo(db, sid_b)

    lead_a = repo_a.upsert_current_lead(
        {"customer_name": "Ali", "phone": "07501234567", "city": "Erbil", "area_sqm": 24}
    )
    assert repo_b.get_current_lead() is None

    lead_b = repo_b.upsert_current_lead({"customer_name": "Noor", "city": "Baghdad"})
    assert lead_a.id != lead_b.id
    assert repo_a.get_current_lead().customer_name == "Ali"
    assert repo_a.get_current_lead().city == "Erbil"
    assert repo_b.get_current_lead().customer_name == "Noor"

    # Claiming a notification for B must not touch A's lead.
    assert repo_b.claim_admin_notification() is True
    assert repo_a.get_current_lead().admin_notified is False
    assert repo_b.get_current_lead().admin_notified is True

    # Neither repo can address the other session.
    assert ScopedLeadRepo(db, sid_a).get_current_lead().session_id == sid_a
    assert ScopedLeadRepo(db, sid_b).get_current_lead().session_id == sid_b


def test_upsert_non_destructive_merge(db):
    repo = ScopedLeadRepo(db, _sid())
    lead = repo.upsert_current_lead(
        {
            "customer_name": "Hassan",
            "phone": "07701234567",
            "city": "Erbil",
            "area_sqm": 30.0,
            "labels_json": ["kitchen"],
        }
    )

    # Later None / blank values must NOT wipe previously captured fields.
    lead = repo.upsert_current_lead(
        {
            "customer_name": None,
            "phone": "",
            "city": None,
            "area_sqm": None,
            "preferred_style": "Modern",
            "labels_json": [],
        }
    )
    assert lead.customer_name == "Hassan"
    assert lead.phone == "07701234567"
    assert lead.city == "Erbil"
    assert lead.area_sqm == 30.0
    assert lead.preferred_style == "Modern"
    assert lead.labels_json == ["kitchen"]

    # Labels accumulate (union, no duplicates) and scoring fields update.
    lead = repo.upsert_current_lead(
        {
            "labels_json": ["erbil", "kitchen"],
            "status": "qualified",
            "intent_score": 55,
            "budget_tier": "premium",
        }
    )
    assert lead.labels_json == ["kitchen", "erbil"]
    assert lead.status == "qualified"
    assert lead.intent_score == 55
    assert lead.budget_tier == "premium"

    # Disallowed fields are rejected outright.
    with pytest.raises(ValueError):
        repo.upsert_current_lead({"session_id": "someone-else"})
    with pytest.raises(ValueError):
        repo.upsert_current_lead({"admin_notified": True})
    with pytest.raises(ValueError):
        repo.upsert_current_lead({"id": 999})


def test_claim_admin_notification_is_atomic_and_idempotent(db):
    repo = ScopedLeadRepo(db, _sid())
    assert repo.claim_admin_notification() is False  # no lead yet

    repo.upsert_current_lead({"customer_name": "Lina", "intent_score": 90, "status": "hot"})
    assert repo.claim_admin_notification() is True
    assert repo.claim_admin_notification() is False
    assert repo.get_current_lead().admin_notified is True


def test_read_only_repositories_expose_only_reads(db):
    catalog = ReadOnlyCatalogRepo(db)
    assert len(catalog.get_all()) == 13
    brera = catalog.get_by_id(1)
    assert brera is not None and brera.name == "Brera"
    lube_modern = catalog.filter_items(brand="lube", category="Kitchen", style="modern")
    assert [item.name for item in lube_modern] == ["Brera"]
    for forbidden in ("add", "update", "delete", "save", "create", "remove"):
        assert not hasattr(catalog, forbidden)

    showrooms = ReadOnlyShowroomRepo(db)
    assert len(showrooms.get_all()) == 4
    assert showrooms.find_by_city("Erbil").name.endswith("Erbil")
    assert showrooms.find_by_city("هەولێر").city == "Erbil"
    assert showrooms.find_by_city("Atlantis") is None
    for forbidden in ("add", "update", "delete", "save", "create", "remove"):
        assert not hasattr(showrooms, forbidden)
