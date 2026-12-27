import json
import uuid

from sqlalchemy import select

from app.agent.llm import set_chat_model_factory
from app.agent.state import LeadAnalysisSchema
from app.database import SessionLocal
from app.models import AdminNotification
from app.schemas import AgentResponse
from tests.fake_llm import FakeChatModel


def test_mock_chat_roundtrip_returns_cards_and_clean_history(client):
    sid = str(uuid.uuid4())

    resp = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Show me LUBE kitchens", "language": "en"},
    )
    assert resp.status_code == 200
    parsed = AgentResponse.model_validate(resp.json())
    assert parsed.reply
    # The bot asks for the preferred style first instead of assuming Modern.
    assert parsed.cards == []
    assert parsed.lead is not None
    assert parsed.lead.space_type == "Kitchen"

    resp_style = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Modern", "language": "en"},
    )
    assert resp_style.status_code == 200
    parsed_style = AgentResponse.model_validate(resp_style.json())
    assert any(card.type == "catalog_card" for card in parsed_style.cards)

    resp2 = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Estimate my kitchen 24 m2 modern", "language": "en"},
    )
    assert resp2.status_code == 200
    parsed2 = AgentResponse.model_validate(resp2.json())
    assert all(card.type != "estimate_card" for card in parsed2.cards)
    assert any(card.type == "catalog_card" for card in parsed2.cards)
    assert "$" not in parsed2.reply

    history = client.get(f"/api/chat/{sid}")
    assert history.status_code == 200
    payload = history.json()
    assert len(payload["messages"]) == 6
    assistant_cards = [m["cards"] for m in payload["messages"] if m["role"] == "assistant"]
    assert any(assistant_cards)
    # Internal state (awaiting / metadata_json) must never leak through history.
    serialized = json.dumps(payload)
    assert "awaiting" not in serialized
    assert "metadata_json" not in serialized
    assert "estimated_budget" not in serialized


def test_llm_chat_roundtrip_with_fake_model_emits_per_turn_cards(client, settings_env):
    settings_env(AGENT_MODE="llm", LLM_API_KEY="test-key")
    fake = FakeChatModel(
        tool_plan={
            "lube": [
                {
                    "name": "search_catalog_rag",
                    "args": {"query": "modern LUBE kitchen", "brand": "LUBE", "category": "Kitchen"},
                },
                {
                    "name": "calculate_price_estimate",
                    "args": {"area_sqm": 24, "catalog_item_id": 1},
                },
                {"name": "find_nearest_showroom", "args": {"city": "Erbil"}},
            ]
        },
        final_reply="Here is Brera from LUBE with an indicative estimate and our Erbil showroom.",
        plain_reply="Welcome back to Delos International.",
        structured_result=LeadAnalysisSchema(
            customer_name="Omar",
            phone="07501112233",
            city="Erbil",
            space_type="Kitchen",
            area_sqm=24,
            preferred_style="Modern",
            budget_tier="premium",
            estimated_budget=15000,
            intent_score=80,
            labels=["kitchen", "erbil", "high-budget"],
            status="hot",
            ai_summary="Omar from Erbil wants a modern kitchen, 24 m2, ready to visit.",
        ),
    )
    set_chat_model_factory(lambda model_name, temperature=None: fake)
    try:
        sid = str(uuid.uuid4())
        resp = client.post(
            "/api/chat",
            json={
                "session_id": sid,
                "message": "Show me LUBE kitchens and estimate 24 m2 in Erbil",
                "language": "en",
            },
        )
        assert resp.status_code == 200
        parsed = AgentResponse.model_validate(resp.json())
        card_types = [card.type for card in parsed.cards]
        assert "catalog_card" in card_types
        assert "estimate_card" not in card_types
        assert "showroom_card" in card_types
        assert parsed.lead is not None
        assert parsed.lead.intent_score == 80
        assert parsed.lead.budget_tier == "premium"
        assert parsed.lead.labels == ["kitchen", "erbil", "high-budget"]
        assert parsed.lead.status == "hot"
        assert parsed.lead.nearest_showroom is not None
        assert parsed.lead.nearest_showroom.city == "Erbil"
        assert fake.calls > 0
        assert fake.bind_tools_calls > 0

        with SessionLocal() as check:
            notes = check.scalars(select(AdminNotification)).all()
            assert len(notes) == 1

        # Second turn with no tool calls: cards are reset per turn (never re-emitted).
        resp2 = client.post(
            "/api/chat",
            json={"session_id": sid, "message": "hello", "language": "en"},
        )
        assert resp2.status_code == 200
        parsed2 = AgentResponse.model_validate(resp2.json())
        assert parsed2.reply == "Welcome back to Delos International."
        assert parsed2.cards == []

        with SessionLocal() as check:
            notes = check.scalars(select(AdminNotification)).all()
            assert len(notes) == 1
    finally:
        set_chat_model_factory(None)
