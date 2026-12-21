import uuid

from app.models import AdminNotification
from app.repositories import ScopedLeadRepo


def test_invalid_session_id_and_oversized_message_are_rejected(client):
    for bad_session in ("not-a-uuid", str(uuid.uuid1()), "1234567890"):
        resp = client.post(
            "/api/chat",
            json={"session_id": bad_session, "message": "hello", "language": "en"},
        )
        assert resp.status_code == 422

    too_long = client.post(
        "/api/chat",
        json={"session_id": str(uuid.uuid4()), "message": "x" * 1501, "language": "en"},
    )
    assert too_long.status_code == 400
    assert "1500" in too_long.json()["detail"]

    max_ok = client.post(
        "/api/chat",
        json={"session_id": str(uuid.uuid4()), "message": "x" * 1500, "language": "en"},
    )
    assert max_ok.status_code == 200

    assert client.get("/api/chat/not-a-uuid").status_code == 422
    assert client.get(f"/api/chat/{uuid.uuid1()}").status_code == 422


def test_admin_api_key_protects_leads_and_notifications(client, db, settings_env):
    sid = str(uuid.uuid4())
    lead = ScopedLeadRepo(db, sid).upsert_current_lead(
        {
            "customer_name": "Key Test",
            "intent_score": 77,
            "status": "hot",
            "budget_tier": "premium",
            "labels_json": ["kitchen"],
        }
    )
    notification = AdminNotification(
        lead_id=lead.id,
        severity="high",
        title="Hot lead — Key Test",
        message="Test message",
        is_read=False,
    )
    db.add(notification)
    db.commit()
    db.refresh(notification)
    nid = notification.id

    settings_env(ADMIN_API_KEY="s3cret-key")

    # Missing / wrong key is rejected.
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/leads", headers={"X-Admin-Key": "wrong"}).status_code == 401
    assert client.get("/api/notifications").status_code == 401
    assert client.post(f"/api/notifications/{nid}/read").status_code == 401

    # Correct key works and exposes the new Phase 2 fields.
    headers = {"X-Admin-Key": "s3cret-key"}
    leads_resp = client.get("/api/leads", headers=headers)
    assert leads_resp.status_code == 200
    leads = leads_resp.json()
    match = [item for item in leads if item["id"] == lead.id]
    assert len(match) == 1
    assert match[0]["intent_score"] == 77
    assert match[0]["budget_tier"] == "premium"
    assert match[0]["labels"] == ["kitchen"]

    notif_resp = client.get("/api/notifications", headers=headers)
    assert notif_resp.status_code == 200
    assert any(
        item["id"] == nid and item["is_read"] is False for item in notif_resp.json()
    )

    read_resp = client.post(f"/api/notifications/{nid}/read", headers=headers)
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True

    # Unknown notification id -> 404 (authenticated).
    assert client.post("/api/notifications/999999/read", headers=headers).status_code == 404


def test_rate_limiter_blocks_excess_requests(client, settings_env):
    settings_env(RATE_LIMIT_PER_MINUTE="2")

    estimate_payload = {"area_sqm": 24, "catalog_item_id": 1}
    assert client.post("/api/estimate", json=estimate_payload).status_code == 200
    assert client.post("/api/estimate", json=estimate_payload).status_code == 200
    assert client.post("/api/estimate", json=estimate_payload).status_code == 429

    for _ in range(2):
        resp = client.post(
            "/api/chat",
            json={"session_id": str(uuid.uuid4()), "message": "hello", "language": "en"},
        )
        assert resp.status_code == 200
    blocked = client.post(
        "/api/chat",
        json={"session_id": str(uuid.uuid4()), "message": "hello", "language": "en"},
    )
    assert blocked.status_code == 429
