"""Offline multi-turn rich-card state regression tests.

Exercises the real LangGraph agent service/graph with a scripted fake chat model
and zero live API calls.
"""

import uuid

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agent.graph import collect_turn_cards, extract_current_turn_cards
from app.agent.llm import set_chat_model_factory
from app.agent.tools import find_nearest_showroom
from app.repositories import ReadOnlyShowroomRepo
from app.schemas import AgentResponse
from tests.fake_llm import FakeChatModel


def _post_turn(client, session_id: str, message: str, language: str = "en"):
    response = client.post(
        "/api/chat",
        json={"session_id": session_id, "message": message, "language": language},
    )
    assert response.status_code == 200
    return AgentResponse.model_validate(response.json()), response.json()


def _showroom_cards(response: AgentResponse):
    return [card for card in response.cards if card.type == "showroom_card"]


def _catalog_cards(response: AgentResponse):
    return [card for card in response.cards if card.type == "catalog_card"]


def _tool_card_dict(card_type: str, entity_id: int) -> dict:
    if card_type == "showroom_card":
        return {"type": "showroom_card", "data": {"id": entity_id}}
    return {"type": "catalog_card", "item": {"id": entity_id}}


async def _call_tool(tool_obj, args: dict, config: dict) -> str:
    result = await tool_obj.ainvoke(
        {"type": "tool_call", "name": tool_obj.name, "args": args, "id": "call_test"},
        config=config,
    )
    return result.content if hasattr(result, "content") else str(result)


# ---------------------------------------------------------------------------
# Multi-turn end-to-end (real service + graph + scripted fake model)
# ---------------------------------------------------------------------------


def test_multiturn_showroom_cards_are_scoped_to_the_current_turn(client, settings_env):
    settings_env(AGENT_MODE="llm", LLM_API_KEY="test-key")
    fake = FakeChatModel(
        tool_plan={
            "erbil": [{"name": "find_nearest_showroom", "args": {"city": "Erbil"}}],
            "najaf": [{"name": "find_nearest_showroom", "args": {"city": "Najaf"}}],
        },
        final_reply="Here is your nearest Delos showroom.",
        plain_reply="You are welcome — happy to help any time.",
    )
    set_chat_model_factory(lambda model_name, temperature=None: fake)
    try:
        sid = str(uuid.uuid4())

        turn1, _ = _post_turn(client, sid, "What is the nearest showroom to Erbil?")
        assert [card.data.city for card in _showroom_cards(turn1)] == ["Erbil"]
        assert _catalog_cards(turn1) == []
        assert len(turn1.cards) == 1

        turn2, raw2 = _post_turn(
            client,
            sid,
            "I also have a house in Najaf, what is the nearest showroom to Najaf?",
        )
        showrooms2 = _showroom_cards(turn2)
        assert [card.data.city for card in showrooms2] == ["Baghdad"]
        assert _catalog_cards(turn2) == []
        assert len(turn2.cards) == 1
        assert not any(card.get("type") == "estimate_card" for card in raw2["cards"])

        # No-tool follow-up in the same session: never re-emit earlier cards.
        turn3, raw3 = _post_turn(client, sid, "شكراً", language="ar")
        assert turn3.reply == "You are welcome — happy to help any time."
        assert turn3.cards == []
        assert _showroom_cards(turn3) == []
        assert _catalog_cards(turn3) == []
        assert not any(card.get("type") == "estimate_card" for card in raw3["cards"])
    finally:
        set_chat_model_factory(None)


def test_multiturn_catalog_cards_do_not_leak_across_turns(client, settings_env):
    settings_env(AGENT_MODE="llm", LLM_API_KEY="test-key")
    fake = FakeChatModel(
        tool_plan={
            "modern kitchens": [
                {
                    "name": "search_catalog_rag",
                    "args": {
                        "query": "modern kitchen",
                        "category": "Kitchen",
                        "style": "Modern",
                    },
                }
            ],
            "classic kitchens": [
                {
                    "name": "search_catalog_rag",
                    "args": {
                        "query": "classic kitchen",
                        "category": "Kitchen",
                        "style": "Classic",
                    },
                }
            ],
        },
        final_reply="Here are matching kitchens.",
    )
    set_chat_model_factory(lambda model_name, temperature=None: fake)
    try:
        sid = str(uuid.uuid4())

        turn1, _ = _post_turn(client, sid, "Show me modern kitchens")
        catalog1 = _catalog_cards(turn1)
        ids1 = [card.item.id for card in catalog1]
        assert ids1
        assert all(card.item.style == "Modern" for card in catalog1)
        assert _showroom_cards(turn1) == []

        turn2, _ = _post_turn(client, sid, "Show me classic kitchens")
        catalog2 = _catalog_cards(turn2)
        ids2 = [card.item.id for card in catalog2]
        assert ids2
        assert all(card.item.style == "Classic" for card in catalog2)
        assert len(ids2) == len(set(ids2))
        assert set(ids2).isdisjoint(ids1)
        assert _showroom_cards(turn2) == []
        assert len(turn2.cards) == len(catalog2)
    finally:
        set_chat_model_factory(None)


def test_mock_mode_multiturn_najaf_returns_only_baghdad(client):
    sid = str(uuid.uuid4())

    turn1, _ = _post_turn(client, sid, "What is the nearest showroom to Erbil?")
    assert [card.data.city for card in _showroom_cards(turn1)] == ["Erbil"]

    turn2, _ = _post_turn(
        client, sid, "I also have a house in Najaf, what is the nearest showroom to Najaf?"
    )
    assert [card.data.city for card in _showroom_cards(turn2)] == ["Baghdad"]

    turn3, _ = _post_turn(client, sid, "شكراً", language="ar")
    assert turn3.cards == []


# ---------------------------------------------------------------------------
# Current-turn card extraction (state / message scoping)
# ---------------------------------------------------------------------------


def test_extraction_ignores_tool_messages_before_the_latest_human_message():
    messages = [
        HumanMessage(content="What is the nearest showroom to Erbil?"),
        AIMessage(content=""),
        ToolMessage(
            content="Erbil showroom",
            tool_call_id="old",
            name="find_nearest_showroom",
            artifact={"cards": [_tool_card_dict("showroom_card", 1)]},
        ),
        AIMessage(content="Our Erbil showroom is open."),
        HumanMessage(content="What is the nearest showroom to Najaf?"),
        AIMessage(content=""),
        ToolMessage(
            content="Baghdad showroom",
            tool_call_id="new",
            name="find_nearest_showroom",
            artifact={"cards": [_tool_card_dict("showroom_card", 4)]},
        ),
    ]

    result = extract_current_turn_cards(messages)

    assert [card["data"]["id"] for card in result["showroom_cards"]] == [4]
    assert [card["data"]["id"] for card in result["cards"]] == [4]
    assert result["catalog_cards"] == []
    assert result["estimate_card"] is None


def test_extraction_returns_empty_buckets_when_turn_makes_no_tool_calls():
    messages = [
        HumanMessage(content="What is the nearest showroom to Erbil?"),
        ToolMessage(
            content="Erbil showroom",
            tool_call_id="old",
            name="find_nearest_showroom",
            artifact={"cards": [_tool_card_dict("showroom_card", 1)]},
        ),
        AIMessage(content="Our Erbil showroom is open."),
        HumanMessage(content="شكراً"),
        AIMessage(content="You are welcome."),
    ]

    assert extract_current_turn_cards(messages) == {
        "cards": [],
        "catalog_cards": [],
        "showroom_cards": [],
        "estimate_card": None,
    }


def test_extraction_deduplicates_by_id_and_preserves_order():
    messages = [
        HumanMessage(content="Show me showrooms and catalog pieces"),
        ToolMessage(
            content="first",
            tool_call_id="1",
            artifact={
                "cards": [
                    _tool_card_dict("showroom_card", 4),
                    _tool_card_dict("catalog_card", 2),
                ]
            },
        ),
        ToolMessage(
            content="second",
            tool_call_id="2",
            artifact={
                "cards": [
                    _tool_card_dict("showroom_card", 4),
                    _tool_card_dict("showroom_card", 1),
                    _tool_card_dict("catalog_card", 2),
                ]
            },
        ),
    ]

    result = extract_current_turn_cards(messages)

    assert [card["data"]["id"] for card in result["showroom_cards"]] == [4, 1]
    assert [card["item"]["id"] for card in result["catalog_cards"]] == [2]
    assert [card["type"] for card in result["cards"]] == [
        "showroom_card",
        "catalog_card",
        "showroom_card",
    ]


async def test_collect_turn_cards_node_discards_stale_card_state():
    state = {
        "messages": [HumanMessage(content="شكراً"), AIMessage(content="You are welcome.")],
        "cards": [{"type": "showroom_card", "data": {"id": 1}}],
        "showroom_cards": [{"type": "showroom_card", "data": {"id": 1}}],
        "catalog_cards": [{"type": "catalog_card", "item": {"id": 1}}],
        "estimate_card": {"type": "estimate_card", "data": {"id": 1}},
    }

    update = await collect_turn_cards(state, {})

    assert update == {
        "cards": [],
        "catalog_cards": [],
        "showroom_cards": [],
        "estimate_card": None,
    }


# ---------------------------------------------------------------------------
# Iraqi city / governorate resolution in find_nearest_showroom
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("city", "expected_city"),
    [
        ("Erbil", "Erbil"),
        ("Duhok", "Erbil"),
        ("Nineveh", "Erbil"),
        ("Mosul", "Erbil"),
        ("Najaf", "Baghdad"),
        ("النجف", "Baghdad"),
        ("Karbala", "Baghdad"),
        ("Basra", "Baghdad"),
        ("Babil", "Baghdad"),
        ("Wasit", "Baghdad"),
        ("Diwaniyah", "Baghdad"),
        ("Dhi Qar", "Baghdad"),
        ("Maysan", "Baghdad"),
        ("Muthanna", "Baghdad"),
        ("Anbar", "Baghdad"),
        ("Diyala", "Baghdad"),
        ("بغداد", "Baghdad"),
        ("Halabja", "Sulaymaniyah"),
        ("Sulaymaniyah", "Sulaymaniyah"),
        ("Saladin", "Kirkuk"),
        ("Tikrit", "Kirkuk"),
        ("Kirkuk", "Kirkuk"),
        ("Najaf, Iraq", "Baghdad"),
    ],
)
async def test_find_nearest_showroom_attaches_only_the_single_nearest_branch(
    db, city, expected_city
):
    sink: list[dict] = []
    config = {
        "configurable": {
            "showroom_repo": ReadOnlyShowroomRepo(db),
            "cards_sink": sink,
        }
    }

    content = await _call_tool(find_nearest_showroom, {"city": city}, config)

    showroom_cards = [card for card in sink if card["type"] == "showroom_card"]
    assert len(showroom_cards) == 1
    assert showroom_cards[0]["data"]["city"] == expected_city
    assert expected_city in content


async def test_find_nearest_showroom_all_branches_returns_every_showroom(db):
    sink: list[dict] = []
    config = {
        "configurable": {
            "showroom_repo": ReadOnlyShowroomRepo(db),
            "cards_sink": sink,
        }
    }

    content = await _call_tool(find_nearest_showroom, {"all_branches": True}, config)

    showroom_cards = [card for card in sink if card["type"] == "showroom_card"]
    assert len(showroom_cards) == 4
    assert {card["data"]["city"] for card in showroom_cards} == {
        "Erbil",
        "Baghdad",
        "Sulaymaniyah",
        "Kirkuk",
    }
    for city in ("Erbil", "Baghdad", "Sulaymaniyah", "Kirkuk"):
        assert city in content


def test_showroom_repo_resolves_iraqi_governorates_to_nearest_branch(db):
    repo = ReadOnlyShowroomRepo(db)
    assert repo.find_by_city("Najaf").city == "Baghdad"
    assert repo.find_by_city("النجف الأشرف").city == "Baghdad"
    assert repo.find_by_city("نينوى").city == "Erbil"
    assert repo.find_by_city("هەڵەبجە").city == "Sulaymaniyah"
    assert repo.find_by_city("تكريت").city == "Kirkuk"
    assert repo.find_by_city("Atlantis") is None
