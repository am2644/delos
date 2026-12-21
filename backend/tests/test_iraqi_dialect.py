from pathlib import Path

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.agent.graph import concierge_agent
from app.agent.prompts import build_system_prompt
from app.agent.skills import (
    FORBIDDEN_ARABIC_CHARS,
    load_dialect_skill,
    sanitize_iraqi_arabic_output,
    should_activate_iraqi_dialect,
)
from app.config import get_settings

SKILL_PATH = Path(__file__).resolve().parents[1] / "app" / "agent" / "skills" / "iraqi_dialect.md"

IRAQI_MESSAGE = "شلونكم اريد استفسر"
ENGLISH_MESSAGE = "Show me modern kitchens"
KURDISH_MESSAGE = "سڵاو، چێشتخانەی مۆدێرنم دەوێت"


class _RecordingChatModel(BaseChatModel):
    seen_messages: list = Field(default_factory=list)
    reply: str = "هلا بيك"

    @property
    def _llm_type(self) -> str:
        return "recording-delos-chat"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
        self.seen_messages = list(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])


async def _run_concierge(
    message: str, locale: str, reply: str = "هلا بيك"
) -> tuple[dict, _RecordingChatModel]:
    model = _RecordingChatModel(reply=reply)
    state = {
        "messages": [HumanMessage(content=message)],
        "user_message": message,
        "locale": locale,
        "channel": "web",
        "tool_iterations": 1,
        "max_tool_iterations": 1,
        "lead_profile": None,
    }
    config = {"configurable": {"settings": get_settings(), "chat_model": model}}
    update = await concierge_agent(state, config)
    return update, model


# ---------------------------------------------------------------------------
# Activation logic
# ---------------------------------------------------------------------------


def test_iraqi_arabic_message_activates():
    assert should_activate_iraqi_dialect(IRAQI_MESSAGE)
    assert should_activate_iraqi_dialect(IRAQI_MESSAGE, "en")
    assert should_activate_iraqi_dialect(IRAQI_MESSAGE, "ar")


def test_short_numeric_and_brand_replies_activate_with_arabic_locale():
    assert should_activate_iraqi_dialect("24", "ar")
    assert should_activate_iraqi_dialect("LUBE", "ar")
    assert should_activate_iraqi_dialect("CREO", "ar")
    assert should_activate_iraqi_dialect("07701234567", "ar")


def test_short_replies_do_not_activate_without_arabic_locale():
    assert not should_activate_iraqi_dialect("24", "en")
    assert not should_activate_iraqi_dialect("LUBE")
    assert not should_activate_iraqi_dialect("24")


def test_english_message_never_activates():
    assert not should_activate_iraqi_dialect(ENGLISH_MESSAGE)
    assert not should_activate_iraqi_dialect(ENGLISH_MESSAGE, "ar")


def test_sorani_kurdish_message_never_activates():
    assert not should_activate_iraqi_dialect(KURDISH_MESSAGE)
    assert not should_activate_iraqi_dialect(KURDISH_MESSAGE, "ar")
    assert not should_activate_iraqi_dialect("سڵاو", "ar")


def test_colloquial_iraqi_with_ch_and_g_still_activates():
    assert FORBIDDEN_ARABIC_CHARS == set("چپگژڤۆێڵڕ")
    assert should_activate_iraqi_dialect("شگد السعر باچر اگدر اجي؟")
    assert should_activate_iraqi_dialect("شگد السعر باچر اگدر اجي؟", "en")
    assert should_activate_iraqi_dialect("گلي السعر باچر")


# ---------------------------------------------------------------------------
# Skill file hygiene
# ---------------------------------------------------------------------------


def test_skill_file_is_clean_standard_arabic_and_domain_free():
    content = SKILL_PATH.read_text(encoding="utf-8")
    assert content.strip()
    assert not (set(content) & FORBIDDEN_ARABIC_CHARS)
    for term in ("LUBE", "CREO", "Delos", "ديلوس", "مطبخ", "كاونتر"):
        assert term not in content


def test_load_dialect_skill_returns_cached_file_content():
    content = load_dialect_skill("iraqi_dialect")
    assert content == load_dialect_skill()
    assert content.startswith("## Iraqi Arabic Dialect & Tone Skill")


# ---------------------------------------------------------------------------
# Prompt assembly
# ---------------------------------------------------------------------------


def test_prompt_includes_dialect_skill_only_when_activated():
    skill = load_dialect_skill("iraqi_dialect")

    iraqi_prompt = build_system_prompt("ar", "web", None, IRAQI_MESSAGE)
    assert skill in iraqi_prompt

    short_prompt = build_system_prompt("ar", "web", None, "24")
    assert skill in short_prompt

    english_prompt = build_system_prompt("en", "web", None, ENGLISH_MESSAGE)
    assert skill not in english_prompt

    kurdish_prompt = build_system_prompt("ar", "web", None, KURDISH_MESSAGE)
    assert skill not in kurdish_prompt


async def test_concierge_node_uses_latest_user_message_for_activation():
    skill = load_dialect_skill("iraqi_dialect")

    _, iraqi_model = await _run_concierge(IRAQI_MESSAGE, "ar")
    assert skill in iraqi_model.seen_messages[0].content

    _, english_model = await _run_concierge(ENGLISH_MESSAGE, "ar")
    assert skill not in english_model.seen_messages[0].content

    _, kurdish_model = await _run_concierge(KURDISH_MESSAGE, "ar")
    assert skill not in kurdish_model.seen_messages[0].content


# ---------------------------------------------------------------------------
# Output sanitizer
# ---------------------------------------------------------------------------


def test_sanitize_iraqi_arabic_output_maps_stray_letters():
    assert sanitize_iraqi_arabic_output("تحچي") == "تحجي"
    assert sanitize_iraqi_arabic_output("گولان") == "كولان"
    assert sanitize_iraqi_arabic_output("باچر") == "باجر"
    assert sanitize_iraqi_arabic_output("پروفايل") == "بروفايل"
    assert sanitize_iraqi_arabic_output("هلا بيك، شكد السعر؟") == "هلا بيك، شكد السعر؟"
    assert sanitize_iraqi_arabic_output("") == ""


def test_sanitize_iraqi_arabic_output_preserves_urls_latin_numbers_markdown():
    url = "https://example.com/گولان/plan?n=24"
    text = f"شوف **گولان** بـ 24 متر مع LUBE: {url}"
    sanitized = sanitize_iraqi_arabic_output(text)
    assert sanitized == f"شوف **كولان** بـ 24 متر مع LUBE: {url}"
    assert url in sanitized
    assert "**كولان**" in sanitized
    assert "24" in sanitized
    assert "LUBE" in sanitized


async def test_concierge_sanitizes_iraqi_replies_only():
    iraqi_reply = "هلا بيك، عدنا فرع على شارع گولان وتگدر تحچي ويانا."
    update, _ = await _run_concierge(IRAQI_MESSAGE, "ar", iraqi_reply)
    assert update["reply"] == "هلا بيك، عدنا فرع على شارع كولان وتكدر تحجي ويانا."
    assert not (set(update["reply"]) & FORBIDDEN_ARABIC_CHARS)
    assert update["messages"][0].content == update["reply"]

    kurdish_reply = "سڵاو، چێشتخانەی مۆدێرنمان لە گولان هەیە."
    update_ku, _ = await _run_concierge(KURDISH_MESSAGE, "ku", kurdish_reply)
    assert update_ku["reply"] == kurdish_reply
    assert "چێشتخانەی" in update_ku["reply"]
    assert "گولان" in update_ku["reply"]

    english_reply = "We have modern LUBE kitchens on Gulan Street."
    update_en, _ = await _run_concierge(ENGLISH_MESSAGE, "en", english_reply)
    assert update_en["reply"] == english_reply
