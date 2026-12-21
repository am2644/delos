"""Offline tests for admin session auth, lead filtering, stats, PATCH and CSV export."""

import csv
import io
import uuid

from app.auth import create_session_token, verify_session_token
from app.config import Settings
from app.models import Lead
from app.repositories import ScopedLeadRepo

ADMIN_CREDENTIALS = {"username": "admin", "password": "delos2026"}


def _auth_env(settings_env):
    settings_env(
        ADMIN_USERNAME="admin",
        ADMIN_PASSWORD="delos2026",
        ADMIN_SESSION_SECRET="",
        ADMIN_API_KEY="",
        RATE_LIMIT_PER_MINUTE="200",
    )


def _login(client):
    response = client.post("/api/admin/login", json=ADMIN_CREDENTIALS)
    assert response.status_code == 200
    return response


def _seed_leads(db) -> dict[str, int]:
    specs = {
        "ahmed": {
            "customer_name": "Ahmed Hot",
            "phone": "07701112233",
            "city": "Baghdad",
            "space_type": "Kitchen",
            "area_sqm": 24.0,
            "preferred_style": "Modern",
            "estimated_budget": 40000,
            "budget_tier": "luxury",
            "intent_score": 90,
            "status": "hot",
            "labels_json": ["kitchen", "baghdad"],
            "ai_summary": "Ahmed wants a luxury modern kitchen in Baghdad.",
        },
        "layla": {
            "customer_name": "ليلى",
            "phone": "07505556677",
            "city": "Erbil",
            "space_type": "Wardrobe",
            "area_sqm": 12.0,
            "preferred_style": "Classic",
            "estimated_budget": 15000,
            "budget_tier": "premium",
            "intent_score": 55,
            "status": "qualified",
            "labels_json": ["wardrobe", "erbil"],
            "ai_summary": "Warm wardrobe lead from Erbil.",
        },
        "karim": {
            "customer_name": "Karim Cold",
            "phone": "07709998877",
            "city": "Sulaymaniyah",
            "space_type": "Living",
            "preferred_style": "Minimal",
            "budget_tier": "unknown",
            "intent_score": 10,
            "status": "new",
            "labels_json": ["living"],
            "ai_summary": "Karim is just browsing living furniture.",
        },
        "zaid": {
            "customer_name": "Zaid Hot",
            "phone": "07801234567",
            "city": "Baghdad",
            "space_type": "Kitchen",
            "area_sqm": 18.0,
            "preferred_style": "Modern",
            "estimated_budget": 25000,
            "budget_tier": "premium",
            "intent_score": 80,
            "status": "new",
            "labels_json": ["kitchen", "baghdad"],
            "ai_summary": "Zaid has a high-intent kitchen request in Baghdad.",
        },
    }
    ids: dict[str, int] = {}
    for key, fields in specs.items():
        lead = ScopedLeadRepo(db, str(uuid.uuid4())).upsert_current_lead(fields)
        ids[key] = lead.id
    return ids


def _set_pipeline_status(db, lead_id: int, status: str, notes: str | None = None) -> None:
    lead = db.get(Lead, lead_id)
    assert lead is not None
    lead.pipeline_status = status
    if notes is not None:
        lead.notes = notes
    db.commit()


def _ids(payload) -> set[int]:
    return {item["id"] for item in payload}


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


def test_admin_endpoints_reject_unauthenticated_requests(client, db, settings_env):
    _auth_env(settings_env)
    ids = _seed_leads(db)

    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/leads/stats").status_code == 401
    assert client.get("/api/leads/export").status_code == 401
    assert client.get(f"/api/leads/{ids['ahmed']}").status_code == 401
    assert (
        client.patch(
            f"/api/leads/{ids['ahmed']}", json={"status": "contacted"}
        ).status_code
        == 401
    )
    assert client.get("/api/admin/me").status_code == 401
    assert client.get("/api/notifications").status_code == 401


def test_login_rejects_wrong_credentials(client, settings_env):
    _auth_env(settings_env)

    wrong_password = client.post(
        "/api/admin/login", json={"username": "admin", "password": "wrong"}
    )
    assert wrong_password.status_code == 401
    wrong_user = client.post(
        "/api/admin/login", json={"username": "root", "password": "delos2026"}
    )
    assert wrong_user.status_code == 401
    assert "delos_admin_session" not in client.cookies
    assert client.get("/api/admin/me").status_code == 401


def test_login_sets_httponly_cookie_and_logout_clears_it(client, db, settings_env):
    _auth_env(settings_env)
    _seed_leads(db)

    login = _login(client)
    body = login.json()
    assert body == {"authenticated": True, "username": "admin"}
    set_cookie = login.headers.get("set-cookie", "")
    assert "delos_admin_session=" in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()

    me = client.get("/api/admin/me")
    assert me.status_code == 200
    assert me.json() == {"authenticated": True, "username": "admin"}

    leads = client.get("/api/leads")
    assert leads.status_code == 200
    assert len(leads.json()) == 4

    logout = client.post("/api/admin/logout")
    assert logout.status_code == 200
    assert logout.json()["authenticated"] is False
    assert "delos_admin_session" not in client.cookies

    assert client.get("/api/admin/me").status_code == 401
    assert client.get("/api/leads").status_code == 401


def test_session_token_rejects_tampering_and_expiry():
    settings = Settings(
        admin_username="admin",
        admin_password="pw",
        admin_session_secret="unit-test-secret",
        admin_session_ttl_hours=1,
    )
    token = create_session_token("admin", settings, now=1_000_000)
    payload = verify_session_token(token, settings, now=1_000_001)
    assert payload is not None and payload["sub"] == "admin"

    # Expired token.
    assert verify_session_token(token, settings, now=1_000_000 + 3700) is None
    # Tampered signature / payload.
    assert verify_session_token(token + "x", settings, now=1_000_001) is None
    assert verify_session_token("garbage", settings, now=1_000_001) is None
    # Different secret.
    other = Settings(
        admin_username="admin",
        admin_password="pw",
        admin_session_secret="other-secret",
        admin_session_ttl_hours=1,
    )
    assert verify_session_token(token, other, now=1_000_001) is None


# ---------------------------------------------------------------------------
# Filtering, search, sort, stats, status updates
# ---------------------------------------------------------------------------


def test_leads_filtering_search_sort_and_stats(client, db, settings_env):
    _auth_env(settings_env)
    ids = _seed_leads(db)
    _set_pipeline_status(db, ids["ahmed"], "contacted", notes="Called, wants catalogue.")
    _login(client)

    # Temperature filters.
    assert _ids(client.get("/api/leads?temperature=hot").json()) == {
        ids["ahmed"],
        ids["zaid"],
    }
    assert _ids(client.get("/api/leads?temperature=warm").json()) == {ids["layla"]}
    assert _ids(client.get("/api/leads?temperature=cold").json()) == {ids["karim"]}
    assert _ids(client.get("/api/leads?temperature=all").json()) == set(ids.values())
    # Case-insensitive.
    assert _ids(client.get("/api/leads?temperature=HOT").json()) == {
        ids["ahmed"],
        ids["zaid"],
    }

    # City filter (case-insensitive).
    assert _ids(client.get("/api/leads?city=Baghdad").json()) == {
        ids["ahmed"],
        ids["zaid"],
    }
    assert _ids(client.get("/api/leads?city=erbil").json()) == {ids["layla"]}

    # Pipeline status filter.
    assert _ids(client.get("/api/leads?status=contacted").json()) == {ids["ahmed"]}
    assert _ids(client.get("/api/leads?status=new").json()) == {
        ids["layla"],
        ids["karim"],
        ids["zaid"],
    }

    # Search by phone, name, summary/notes, city.
    assert _ids(client.get("/api/leads?q=0770111").json()) == {ids["ahmed"]}
    assert _ids(client.get("/api/leads?q=AHMED").json()) == {ids["ahmed"]}
    assert _ids(client.get("/api/leads?q=browsing living").json()) == {ids["karim"]}
    assert _ids(client.get("/api/leads?q=catalogue").json()) == {ids["ahmed"]}
    assert _ids(client.get("/api/leads?q=leyla-does-not-exist").json()) == set()

    # Combined filters.
    assert _ids(
        client.get("/api/leads?city=Baghdad&temperature=hot&status=new").json()
    ) == {ids["zaid"]}

    # Sorting.
    score_sorted = [
        item["id"] for item in client.get("/api/leads?sort=score_desc").json()
    ]
    assert score_sorted == [ids["ahmed"], ids["zaid"], ids["layla"], ids["karim"]]
    newest = [item["id"] for item in client.get("/api/leads").json()]
    oldest = [item["id"] for item in client.get("/api/leads?sort=oldest").json()]
    assert oldest == list(reversed(newest))

    # Invalid filter values are rejected.
    assert client.get("/api/leads?temperature=boiling").status_code == 422
    assert client.get("/api/leads?status=unknown").status_code == 422
    assert client.get("/api/leads?sort=random").status_code == 422

    # KPI stats.
    stats = client.get("/api/leads/stats").json()
    assert stats["total"] == 4
    assert stats["hot"] == 2
    assert stats["warm"] == 1
    assert stats["cold"] == 1
    assert stats["new"] == 3
    assert stats["contacted"] == 1
    assert stats["booked"] == 0

    # PATCH status + notes persists and updates stats/filters.
    patch = client.patch(
        f"/api/leads/{ids['ahmed']}",
        json={"status": "booked", "notes": "Showroom visit booked for Saturday."},
    )
    assert patch.status_code == 200
    patched = patch.json()
    assert patched["pipeline_status"] == "booked"
    assert patched["notes"] == "Showroom visit booked for Saturday."
    assert patched["temperature"] == "hot"

    assert _ids(client.get("/api/leads?status=booked").json()) == {ids["ahmed"]}
    assert _ids(client.get("/api/leads?status=contacted").json()) == set()
    stats_after = client.get("/api/leads/stats").json()
    assert stats_after["booked"] == 1
    assert stats_after["contacted"] == 0

    assert (
        client.patch(
            f"/api/leads/{ids['ahmed']}", json={"status": "not-a-status"}
        ).status_code
        == 422
    )
    assert (
        client.patch("/api/leads/999999", json={"status": "won"}).status_code == 404
    )


def test_leads_csv_export_applies_filters_and_has_utf8_bom(client, db, settings_env):
    _auth_env(settings_env)
    ids = _seed_leads(db)
    _set_pipeline_status(db, ids["ahmed"], "contacted")
    _login(client)

    response = client.get("/api/leads/export?temperature=hot")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert response.content.startswith(b"\xef\xbb\xbf")

    text = response.content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    names = {row["customer_name"] for row in rows}
    assert names == {"Ahmed Hot", "Zaid Hot"}
    assert "id" in rows[0] and rows[0]["temperature"] == "hot"

    # City + status filters compose.
    by_city = client.get("/api/leads/export?city=Baghdad&status=contacted")
    city_rows = list(csv.DictReader(io.StringIO(by_city.content.decode("utf-8-sig"))))
    assert [row["customer_name"] for row in city_rows] == ["Ahmed Hot"]

    # Arabic names survive the CSV round-trip with BOM.
    all_rows = list(
        csv.DictReader(
            io.StringIO(client.get("/api/leads/export").content.decode("utf-8-sig"))
        )
    )
    assert "ليلى" in {row["customer_name"] for row in all_rows}


# ---------------------------------------------------------------------------
# Public surface
# ---------------------------------------------------------------------------


def test_public_endpoints_remain_accessible_without_authentication(
    client, settings_env
):
    settings_env(
        AGENT_MODE="mock",
        ADMIN_USERNAME="admin",
        ADMIN_PASSWORD="delos2026",
        ADMIN_API_KEY="s3cret-key",
    )

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/catalog").status_code == 200
    assert client.get("/api/showrooms").status_code == 200

    chat = client.post(
        "/api/chat",
        json={
            "session_id": str(uuid.uuid4()),
            "message": "Show me LUBE kitchens",
            "language": "en",
        },
    )
    assert chat.status_code == 200

    # Admin stays locked even though customer routes are open.
    assert client.get("/api/leads").status_code == 401
