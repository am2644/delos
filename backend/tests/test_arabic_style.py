"""Offline tests for the admin-controlled Arabic reply style (dialect vs formal)."""

import uuid

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.agent.graph import concierge_agent
from app.agent.guardrails import (
    guardrail_deflection_message,
    message_too_long_message,
    session_limit_reached_message,
)
from app.agent.prompts import build_system_prompt
from app.agent.skills import FORBIDDEN_ARABIC_CHARS, load_dialect_skill
from app.config import get_settings
from app.services.reply_style import (
    DEFAULT_ARABIC_STYLE,
    get_arabic_reply_style,
    set_arabic_reply_style,
)

ADMIN_CREDENTIALS = {"username": "admin", "password": "delos2026"}
ARABIC_MESSAGE = "شلونكم اريد استفسر"
ENGLISH_MESSAGE = "Show me modern kitchens"


def _login(client):
    response = client.post("/api/admin/login", json=ADMIN_CREDENTIALS)
    assert response.status_code == 200


class _RecordingChatModel(BaseChatModel):
    seen_messages: list = Field(default_factory=list)
    reply: str = "أهلاً بك"

    @property
    def _llm_type(self) -> str:
        return "recording-delos-chat"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
        self.seen_messages = list(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])


async def _run_concierge(
    message: str, locale: str, arabic_style: str
) -> _RecordingChatModel:
    model = _RecordingChatModel()
    state = {
        "messages": [HumanMessage(content=message)],
        "user_message": message,
        "locale": locale,
        "channel": "web",
        "tool_iterations": 1,
        "max_tool_iterations": 1,
        "lead_profile": None,
    }
    config = {
        "configurable": {
            "settings": get_settings(),
            "chat_model": model,
            "arabic_style": arabic_style,
        }
    }
    await concierge_agent(state, config)
    return model


# ---------------------------------------------------------------------------
# Storage helpers
# ---------------------------------------------------------------------------


def test_reply_style_defaults_to_dialect(db):
    assert get_arabic_reply_style(db) == DEFAULT_ARABIC_STYLE == "dialect"


def test_set_and_get_reply_style_roundtrip(db):
    assert set_arabic_reply_style(db, "formal") == "formal"
    assert get_arabic_reply_style(db) == "formal"
    assert set_arabic_reply_style(db, "dialect") == "dialect"
    assert get_arabic_reply_style(db) == "dialect"
    assert set_arabic_reply_style(db, "bogus") == "dialect"
    assert get_arabic_reply_style(db) == "dialect"


# ---------------------------------------------------------------------------
# Admin API
# ---------------------------------------------------------------------------


def test_settings_endpoints_require_admin(client):
    assert client.get("/api/admin/settings").status_code == 401
    response = client.put("/api/admin/settings", json={"arabic_reply_style": "formal"})
    assert response.status_code == 401


def test_settings_roundtrip_via_admin_api(client):
    _login(client)

    response = client.get("/api/admin/settings")
    assert response.status_code == 200
    assert response.json() == {"arabic_reply_style": "dialect"}

    response = client.put("/api/admin/settings", json={"arabic_reply_style": "formal"})
    assert response.status_code == 200
    assert response.json() == {"arabic_reply_style": "formal"}

    response = client.get("/api/admin/settings")
    assert response.json() == {"arabic_reply_style": "formal"}

    invalid = client.put("/api/admin/settings", json={"arabic_reply_style": "nope"})
    assert invalid.status_code == 422


# ---------------------------------------------------------------------------
# Prompt assembly
# ---------------------------------------------------------------------------


def test_formal_prompt_uses_formal_skill_not_iraqi():
    formal_skill = load_dialect_skill("formal_arabic")
    iraqi_skill = load_dialect_skill("iraqi_dialect")

    formal_prompt = build_system_prompt(
        "ar", "web", None, "ما أسعار المطابخ؟", arabic_style="formal"
    )
    assert formal_skill in formal_prompt
    assert iraqi_skill not in formal_prompt
    assert "لدينا مطابخ من LUBE وCREO بطراز مودرن وكلاسيك" in formal_prompt
    assert "عدنا مطابخ من LUBE و CREO بستايلات" not in formal_prompt

    dialect_prompt = build_system_prompt("ar", "web", None, "ما أسعار المطابخ؟")
    assert iraqi_skill in dialect_prompt
    assert formal_skill not in dialect_prompt
    assert "عدنا مطابخ من LUBE و CREO بستايلات" in dialect_prompt


def test_formal_style_never_applies_to_non_arabic_turns():
    formal_skill = load_dialect_skill("formal_arabic")

    english_prompt = build_system_prompt(
        "en", "web", None, ENGLISH_MESSAGE, arabic_style="formal"
    )
    assert formal_skill not in english_prompt

    kurdish_prompt = build_system_prompt(
        "ku", "web", None, "سڵاو، چێشتخانەکەم دەوێت", arabic_style="formal"
    )
    assert formal_skill not in kurdish_prompt


def test_formal_skill_file_is_clean_standard_arabic_and_domain_free():
    content = load_dialect_skill("formal_arabic")
    assert content.strip()
    assert content.startswith("## Formal Arabic")
    assert not (set(content) & FORBIDDEN_ARABIC_CHARS)
    for term in ("LUBE", "CREO", "Delos", "ديلوس", "مطبخ"):
        assert term not in content


# ---------------------------------------------------------------------------
# Graph threading
# ---------------------------------------------------------------------------


async def test_concierge_node_passes_arabic_style_to_prompt():
    formal_skill = load_dialect_skill("formal_arabic")
    iraqi_skill = load_dialect_skill("iraqi_dialect")

    formal_model = await _run_concierge(ARABIC_MESSAGE, "ar", "formal")
    assert formal_skill in formal_model.seen_messages[0].content
    assert iraqi_skill not in formal_model.seen_messages[0].content

    dialect_model = await _run_concierge(ARABIC_MESSAGE, "ar", "dialect")
    assert iraqi_skill in dialect_model.seen_messages[0].content
    assert formal_skill not in dialect_model.seen_messages[0].content


# ---------------------------------------------------------------------------
# Guardrail / canned messages
# ---------------------------------------------------------------------------


def test_formal_canned_arabic_replies_have_no_dialect_phrasing():
    formal_deflection = guardrail_deflection_message("ar", "formal")
    assert "شنو" not in formal_deflection
    assert "كلي" not in formal_deflection
    assert formal_deflection != guardrail_deflection_message("ar")

    formal_limit = session_limit_reached_message("ar", "formal")
    assert "هواية" not in formal_limit
    assert "تكدر" not in formal_limit
    assert formal_limit != session_limit_reached_message("ar")

    formal_long = message_too_long_message(1500, "ar", "formal")
    assert "1500" in formal_long
    assert "شوية" not in formal_long
    assert formal_long != message_too_long_message(1500, "ar")

    # Non-Arabic locales ignore the style.
    assert guardrail_deflection_message("en", "formal") == guardrail_deflection_message("en")
    assert message_too_long_message(100, "en", "formal") == message_too_long_message(100, "en")


# ---------------------------------------------------------------------------
# End-to-end through the chat API (mock agent mode)
# ---------------------------------------------------------------------------


def test_chat_uses_saved_arabic_style(client, db):
    off_topic = "اكتبلي كود بايثون"

    set_arabic_reply_style(db, "formal")
    response = client.post(
        "/api/chat",
        json={"session_id": str(uuid.uuid4()), "message": off_topic, "language": "ar"},
    )
    assert response.status_code == 200
    assert response.json()["reply"] == guardrail_deflection_message("ar", "formal")

    set_arabic_reply_style(db, "dialect")
    response = client.post(
        "/api/chat",
        json={"session_id": str(uuid.uuid4()), "message": off_topic, "language": "ar"},
    )
    assert response.status_code == 200
    assert response.json()["reply"] == guardrail_deflection_message("ar")
