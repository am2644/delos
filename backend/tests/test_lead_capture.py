"""Offline tests for serious-buyer detection and proactive contact capture."""

import uuid

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.agent.graph import concierge_agent
from app.agent.lead_capture import (
    build_contact_capture_directive,
    detect_buying_signals,
    missing_contact_fields,
)
from app.agent.prompts import ANALYZER_SYSTEM_PROMPT, build_system_prompt
from app.agent.skills import FORBIDDEN_ARABIC_CHARS
from app.config import get_settings


class _RecordingChatModel(BaseChatModel):
    seen_messages: list = Field(default_factory=list)
    reply: str = "Noted."

    @property
    def _llm_type(self) -> str:
        return "recording-delos-chat"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
        self.seen_messages = list(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])


def _post(client, sid: str, message: str, language: str = "en"):
    response = client.post(
        "/api/chat",
        json={"session_id": sid, "message": message, "language": language},
    )
    assert response.status_code == 200
    return response.json()


# ---------------------------------------------------------------------------
# Buying-signal detection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("How much is a modern LUBE kitchen?", "price/quote"),
        ("I need a kitchen for 24 m2", "area/dimensions"),
        ("I have a villa in Erbil and want a kitchen", "project/property"),
        ("I want to buy a Frigerio wardrobe", "buy-intent"),
        ("What is the nearest showroom to Erbil?", "showroom-visit"),
        ("When can you deliver and install?", "delivery/installation"),
        ("My budget is $20,000", "budget/currency"),
        ("شكد سعر مطبخ LUBE؟", "price/quote"),
        ("عندي بيت جديد واريد مطبخ", "project/property"),
        ("چەند نرخی چێشتخانەکە؟", "price/quote"),
    ],
)
def test_detect_buying_signals(message, expected):
    assert expected in detect_buying_signals(message)


@pytest.mark.parametrize(
    "message",
    ["hello", "Show me modern kitchens", "شكراً", "سڵاو", ""],
)
def test_casual_messages_have_no_buying_signals(message):
    assert detect_buying_signals(message) == []


def test_missing_contact_fields_account_for_latest_message():
    assert missing_contact_fields(None, "my name is Ali and 07701234567") == []
    assert missing_contact_fields(None, "07701234567") == ["name"]
    assert missing_contact_fields(None, "Call me on 07701234567") == ["name"]
    assert missing_contact_fields({"customer_name": "Ali"}, "") == ["phone/WhatsApp number"]
    assert missing_contact_fields({"phone": "07701234567"}, "") == ["name"]
    assert (
        missing_contact_fields({"customer_name": "Ali", "phone": "07701234567"}, "hi") == []
    )


# ---------------------------------------------------------------------------
# Prompt directive
# ---------------------------------------------------------------------------


def test_prompt_directive_targets_serious_buyer_with_missing_contact():
    prompt = build_system_prompt("en", "web", None, "How much is a modern LUBE kitchen?")
    assert "SERIOUS BUYER DETECTION & CONTACT CAPTURE" in prompt
    assert "CONTACT CAPTURE DIRECTIVE (this turn" in prompt
    assert "Contact info still missing: name and phone/WhatsApp number." in prompt
    assert "ask for the missing info" in prompt


def test_prompt_directive_skipped_for_casual_browsing():
    prompt = build_system_prompt("en", "web", None, "Hello")
    assert "CONTACT CAPTURE DIRECTIVE (this turn" not in prompt


def test_prompt_directive_when_contact_already_captured():
    prompt = build_system_prompt(
        "en",
        "web",
        {"customer_name": "Ali", "phone": "07701234567"},
        "How much is a modern LUBE kitchen?",
    )
    assert "already captured" in prompt
    assert "Never ask for contact details again" in prompt
    assert "ask for the missing info" not in prompt


def test_prompt_directive_respects_decline():
    prompt = build_system_prompt("en", "web", None, "No thanks")
    assert "declined sharing contact" in prompt
    assert "Do NOT ask for their name" in prompt


def test_prompt_directive_asks_only_for_missing_field():
    prompt = build_system_prompt(
        "en", "web", None, "How much is a modern kitchen? Call me on 07701234567"
    )
    assert "Contact info still missing: name." in prompt


def test_analyzer_prompt_mentions_contact_labels():
    for label in ("serious-buyer", "contact-captured", "contact-declined"):
        assert label in ANALYZER_SYSTEM_PROMPT


async def test_concierge_agent_injects_directive_with_history_awareness():
    model = _RecordingChatModel()
    state = {
        "messages": [HumanMessage(content="How much is a modern LUBE kitchen? 24 m2")],
        "user_message": "How much is a modern LUBE kitchen? 24 m2",
        "locale": "en",
        "channel": "web",
        "tool_iterations": 1,
        "max_tool_iterations": 1,
        "lead_profile": None,
    }
    await concierge_agent(
        state, {"configurable": {"settings": get_settings(), "chat_model": model}}
    )
    system_prompt = model.seen_messages[0].content
    assert "CONTACT CAPTURE DIRECTIVE (this turn" in system_prompt
    assert "ask for the missing info" in system_prompt

    model2 = _RecordingChatModel()
    state2 = {
        "messages": [
            HumanMessage(content="How much is a modern LUBE kitchen?"),
            AIMessage(
                content=(
                    "Every piece is quoted after a survey. Could you share your name and "
                    "WhatsApp number so our team can follow up?"
                )
            ),
            HumanMessage(content="Show me classic kitchens"),
        ],
        "user_message": "Show me classic kitchens",
        "locale": "en",
        "channel": "web",
        "tool_iterations": 1,
        "max_tool_iterations": 1,
        "lead_profile": {"intent_score": 65, "status": "qualified", "labels": []},
    }
    await concierge_agent(
        state2, {"configurable": {"settings": get_settings(), "chat_model": model2}}
    )
    prompt2 = model2.seen_messages[0].content
    assert "already asked for contact details" in prompt2
    assert "Do NOT repeat" in prompt2


def test_directive_reports_already_asked_only_for_latest_reply():
    directive = build_contact_capture_directive(
        {"intent_score": 70},
        "What is the price?",
        ["Can I help with anything else?", "Could you share your phone/WhatsApp number?"],
    )
    assert "already asked" in directive
    directive_after_other_reply = build_contact_capture_directive(
        {"intent_score": 70},
        "What is the price?",
        ["Could you share your phone/WhatsApp number?", "Here are some kitchens."],
    )
    assert "already asked" not in directive_after_other_reply
    assert "ask for the missing info" in directive_after_other_reply


# ---------------------------------------------------------------------------
# Mock agent end-to-end
# ---------------------------------------------------------------------------


def test_mock_mode_captures_contact_from_serious_buyer(client):
    sid = str(uuid.uuid4())
    first = _post(client, sid, "I want a modern LUBE kitchen, 24 m2, how much?")
    assert "WhatsApp" in first["reply"]
    assert first["lead"] is not None

    second = _post(client, sid, "Ali")
    assert "Ali" in second["reply"]
    assert "WhatsApp" in second["reply"]

    third = _post(client, sid, "07701234567")
    lead = third["lead"]
    assert lead is not None
    assert lead["customer_name"] == "Ali"
    assert lead["phone"] == "07701234567"
    assert "registered" in third["reply"]


def test_mock_mode_accepts_name_and_phone_in_one_reply(client):
    sid = str(uuid.uuid4())
    first = _post(client, sid, "I want a modern kitchen, 24 m2, how much?")
    assert "WhatsApp" in first["reply"]

    second = _post(client, sid, "Ali 07701234567")
    lead = second["lead"]
    assert lead is not None
    assert lead["customer_name"] == "Ali"
    assert lead["phone"] == "07701234567"


def test_mock_mode_respects_contact_decline(client):
    sid = str(uuid.uuid4())
    first = _post(client, sid, "I want a modern LUBE kitchen, 24 m2, how much?")
    assert "WhatsApp" in first["reply"]

    second = _post(client, sid, "No thanks")
    assert "WhatsApp" not in second["reply"]

    third = _post(client, sid, "What is the price of a classic LUBE wardrobe?")
    assert "WhatsApp" not in third["reply"]


def test_mock_mode_does_not_store_acknowledgement_as_name(client):
    sid = str(uuid.uuid4())
    first = _post(client, sid, "I want a modern kitchen, 24 m2, how much?")
    assert "WhatsApp" in first["reply"]

    second = _post(client, sid, "ok")
    lead = second["lead"]
    assert lead is None or lead["customer_name"] is None


def test_mock_mode_contact_ask_is_clean_arabic(client):
    sid = str(uuid.uuid4())
    response = _post(client, sid, "اريد مطبخ مودرن 24 متر شكد السعر؟", language="ar")
    assert not (set(response["reply"]) & FORBIDDEN_ARABIC_CHARS)
    assert "الواتساب" in response["reply"]
