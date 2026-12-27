"""LangGraph workflow for the Delos International AI Design Concierge.

Channel-agnostic (zero FastAPI imports). Repositories, models and services are
injected through ``RunnableConfig["configurable"]`` by ``LangGraphAgentService``.

Nodes:
  load_context -> concierge_agent <-> tool_executor -> collect_turn_cards
      -> analyze_and_score_lead -> notify_admin (conditional) -> END
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from ..config import Settings
from ..repositories import (
    ReadOnlyShowroomRepo,
    ScopedConversationRepo,
    ScopedLeadRepo,
)
from ..schemas import LeadOut
from ..services.notification_service import NotificationEvent, NotificationService
from .lead_capture import build_contact_capture_directive
from .llm import build_chat_model
from .prompts import ANALYZER_SYSTEM_PROMPT, build_system_prompt
from .skills import sanitize_iraqi_arabic_output, should_activate_iraqi_dialect
from .state import AgentState, LeadAnalysisSchema
from .tools import MAX_CATALOG_CARDS_PER_TURN, TOOL_REGISTRY, TOOLS
from .usage import tokens_from_llm_result

logger = logging.getLogger(__name__)


def _cfg(config: RunnableConfig | None) -> dict:
    if not config:
        return {}
    configurable = config.get("configurable") if isinstance(config, dict) else None
    return configurable if isinstance(configurable, dict) else {}


def _record_session_tokens(cfg: dict, tokens: int) -> None:
    if not tokens or tokens <= 0:
        return
    session_repo = cfg.get("session_repo")
    if session_repo is None:
        return
    try:
        session_repo.add_tokens(tokens)
    except Exception as exc:  # noqa: BLE001 - usage tracking must never break chat
        logger.warning("Failed to record session tokens: %s", exc)


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def _format_transcript(messages: list[Any], limit: int = 18) -> str:
    lines: list[str] = []
    for message in messages[-limit:]:
        if isinstance(message, HumanMessage):
            text = _content_text(message.content).strip()
            if text:
                lines.append(f"Customer: {text}")
        elif isinstance(message, AIMessage) and not getattr(message, "tool_calls", None):
            text = _content_text(message.content).strip()
            if text:
                lines.append(f"Concierge: {text}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


async def load_context(state: AgentState, config: RunnableConfig) -> dict:
    cfg = _cfg(config)
    settings: Settings = cfg["settings"]
    conversation_repo: ScopedConversationRepo = cfg["conversation_repo"]
    lead_repo: ScopedLeadRepo = cfg["lead_repo"]

    history = conversation_repo.recent_messages(
        limit=settings.history_messages_limit,
        exclude_trailing_user_message=state.get("user_message"),
    )
    messages: list[Any] = []
    for record in history:
        if record.role == "user":
            messages.append(HumanMessage(content=record.content))
        elif record.role == "assistant" and record.content:
            messages.append(AIMessage(content=record.content))
    messages.append(HumanMessage(content=state["user_message"]))

    lead = lead_repo.get_current_lead()
    lead_profile = LeadOut.model_validate(lead).model_dump(mode="json") if lead else None

    # Per-turn reset: never re-emit cards or carry tool iterations across turns.
    return {
        "messages": messages,
        "cards": [],
        "catalog_cards": [],
        "showroom_cards": [],
        "estimate_card": None,
        "tool_iterations": 0,
        "max_tool_iterations": settings.max_tool_iterations,
        "should_notify_admin": False,
        "lead_profile": lead_profile,
        "reply": "",
    }


async def concierge_agent(state: AgentState, config: RunnableConfig) -> dict:
    cfg = _cfg(config)
    settings: Settings = cfg["settings"]
    chat_model: BaseChatModel = cfg["chat_model"]

    locale = state.get("locale") or "en"
    latest_user_message = state.get("user_message") or ""
    if not latest_user_message:
        for message in reversed(state.get("messages") or []):
            if isinstance(message, HumanMessage):
                latest_user_message = _content_text(message.content)
                break
    iraqi_dialect_active = should_activate_iraqi_dialect(latest_user_message, locale)
    arabic_style = cfg.get("arabic_style") or "dialect"
    if arabic_style not in ("dialect", "formal"):
        arabic_style = "dialect"

    recent_assistant_messages = [
        _content_text(message.content).strip()
        for message in (state.get("messages") or [])
        if isinstance(message, AIMessage)
        and not getattr(message, "tool_calls", None)
        and _content_text(message.content).strip()
    ][-3:]
    contact_directive = build_contact_capture_directive(
        state.get("lead_profile"),
        latest_user_message,
        recent_assistant_messages,
    )
    system_prompt = build_system_prompt(
        locale=locale,
        channel=state.get("channel") or "web",
        lead_profile=state.get("lead_profile"),
        user_message=latest_user_message,
        arabic_style=arabic_style,
        contact_directive=contact_directive,
    )
    llm_messages = [SystemMessage(content=system_prompt), *(state.get("messages") or [])]

    iterations = int(state.get("tool_iterations") or 0)
    max_iterations = int(state.get("max_tool_iterations") or settings.max_tool_iterations)
    if iterations >= max_iterations:
        model = chat_model
    else:
        model = chat_model.bind_tools(TOOLS)

    try:
        response = await model.ainvoke(llm_messages)
    except Exception as exc:  # noqa: BLE001 - graceful chat fallback
        logger.exception("Concierge LLM call failed: %s", exc)
        response = AIMessage(
            content=(
                "I'm sorry — I could not complete that request just now. "
                "Please try again in a moment."
            )
        )
    else:
        if not isinstance(response, AIMessage):
            response = AIMessage(content=_content_text(getattr(response, "content", response)))
        _record_session_tokens(
            cfg,
            tokens_from_llm_result(response, fallback_text=_content_text(response.content)),
        )

    if iterations >= max_iterations:
        text = _content_text(response.content).strip()
        if not text:
            text = "Let me summarize what I found for you — how else may I assist?"
        response = AIMessage(content=text)

    if iraqi_dialect_active:
        original_text = _content_text(response.content)
        sanitized_text = sanitize_iraqi_arabic_output(original_text)
        if sanitized_text != original_text:
            response = response.model_copy(update={"content": sanitized_text})

    update: dict = {"messages": [response]}
    if not getattr(response, "tool_calls", None):
        text = _content_text(response.content).strip()
        if text:
            update["reply"] = text
    return update


def route_after_concierge(state: AgentState) -> str:
    messages = state.get("messages") or []
    last = messages[-1] if messages else None
    tool_calls = getattr(last, "tool_calls", None) or []
    iterations = int(state.get("tool_iterations") or 0)
    max_iterations = int(state.get("max_tool_iterations") or 4)
    if isinstance(last, AIMessage) and tool_calls and iterations < max_iterations:
        return "tool_executor"
    return "collect_turn_cards"


async def tool_executor(state: AgentState, config: RunnableConfig) -> dict:
    cfg = _cfg(config)
    messages = state.get("messages") or []
    last = messages[-1] if messages else None
    tool_calls = getattr(last, "tool_calls", None) or []

    tool_messages: list[ToolMessage] = []
    for call in tool_calls:
        name = str(call.get("name") or "")
        args = call.get("args") or {}
        call_id = str(call.get("id") or "")
        # Fresh sink per tool call: cards produced this turn ride on the ToolMessage
        # artifact and are extracted later, strictly after the latest HumanMessage.
        call_cards: list[dict] = []
        run_config: RunnableConfig = {
            **config,
            "configurable": {**cfg, "cards_sink": call_cards},
        }
        tool_obj = TOOL_REGISTRY.get(name)
        if tool_obj is None:
            tool_messages.append(
                ToolMessage(
                    content=f"Unknown tool: {name}",
                    tool_call_id=call_id,
                    name=name or None,
                    artifact={"cards": call_cards},
                )
            )
            continue
        try:
            result = await tool_obj.ainvoke(
                {"type": "tool_call", "name": name, "args": args, "id": call_id},
                config=run_config,
            )
            content = (
                result.content if isinstance(result, ToolMessage) else _content_text(result)
            )
        except Exception as exc:  # noqa: BLE001 - report failure to the LLM
            logger.warning("Tool %s failed: %s", name, exc)
            content = f"Tool {name} failed: {exc}"
        tool_messages.append(
            ToolMessage(
                content=str(content),
                tool_call_id=call_id,
                name=name,
                artifact={"cards": call_cards},
            )
        )

    return {
        "messages": tool_messages,
        "tool_iterations": int(state.get("tool_iterations") or 0) + 1,
    }


def _card_identity(card: dict) -> tuple[str, Any]:
    card_type = str(card.get("type") or "")
    if card_type == "catalog_card":
        card_id = (card.get("item") or {}).get("id")
    elif card_type == "showroom_card":
        card_id = (card.get("data") or {}).get("id")
    elif card_type == "estimate_card":
        card_id = (card.get("data") or {}).get("id")
    else:
        card_id = None
    if card_id is None:
        card_id = json.dumps(card, sort_keys=True, ensure_ascii=False, default=str)
    return card_type, card_id


def _tool_message_cards(message: ToolMessage) -> list[dict]:
    artifact = getattr(message, "artifact", None)
    payload = artifact.get("cards") if isinstance(artifact, dict) else artifact
    if not isinstance(payload, list):
        return []
    return [dict(card) for card in payload if isinstance(card, dict)]


def extract_current_turn_cards(messages: list[Any]) -> dict[str, Any]:
    """Extract rich cards strictly from ToolMessages after the latest HumanMessage.

    Earlier turns are ignored, duplicates within the turn are dropped by card
    type + item/showroom id while preserving first-seen order, and a turn with
    no tool calls yields empty card buckets.
    """
    last_human_index = -1
    for index in range(len(messages) - 1, -1, -1):
        if isinstance(messages[index], HumanMessage):
            last_human_index = index
            break
    if last_human_index < 0:
        return {"cards": [], "catalog_cards": [], "showroom_cards": [], "estimate_card": None}

    seen: set[tuple[str, Any]] = set()
    cards: list[dict] = []
    catalog_count = 0
    for message in messages[last_human_index + 1:]:
        if not isinstance(message, ToolMessage):
            continue
        for card in _tool_message_cards(message):
            identity = _card_identity(card)
            if identity in seen:
                continue
            if (
                identity[0] == "catalog_card"
                and catalog_count >= MAX_CATALOG_CARDS_PER_TURN
            ):
                continue
            seen.add(identity)
            if identity[0] == "catalog_card":
                catalog_count += 1
            cards.append(card)

    catalog_cards = [card for card in cards if card.get("type") == "catalog_card"]
    showroom_cards = [card for card in cards if card.get("type") == "showroom_card"]
    estimate_card = next(
        (card for card in cards if card.get("type") == "estimate_card"), None
    )
    visible_cards = [
        card for card in cards if card.get("type") in ("catalog_card", "showroom_card")
    ]
    return {
        "cards": visible_cards,
        "catalog_cards": catalog_cards,
        "showroom_cards": showroom_cards,
        "estimate_card": estimate_card,
    }


async def collect_turn_cards(state: AgentState, config: RunnableConfig) -> dict:
    return extract_current_turn_cards(state.get("messages") or [])


def _lead_analysis_from_message(message: Any) -> LeadAnalysisSchema | None:
    if message is None:
        return None
    content_text = _content_text(getattr(message, "content", message))
    if content_text.strip():
        try:
            return LeadAnalysisSchema.parse_llm_json(content_text)
        except Exception:  # noqa: BLE001 - try other response fields below
            pass
    for call in getattr(message, "tool_calls", None) or []:
        args = call.get("args") if isinstance(call, dict) else None
        try:
            if isinstance(args, dict) and args:
                return LeadAnalysisSchema.model_validate(args)
            if isinstance(args, str) and args.strip():
                return LeadAnalysisSchema.parse_llm_json(args)
        except Exception:  # noqa: BLE001
            continue
    raw_calls = (getattr(message, "additional_kwargs", None) or {}).get("tool_calls") or []
    for raw_call in raw_calls:
        function = raw_call.get("function") if isinstance(raw_call, dict) else None
        arguments = function.get("arguments") if isinstance(function, dict) else None
        if isinstance(arguments, str) and arguments.strip():
            try:
                return LeadAnalysisSchema.parse_llm_json(arguments)
            except Exception:  # noqa: BLE001
                continue
    return None


def _coerce_lead_analysis(raw_result: Any) -> LeadAnalysisSchema | None:
    if raw_result is None:
        return None
    if isinstance(raw_result, LeadAnalysisSchema):
        return raw_result
    if isinstance(raw_result, str):
        return LeadAnalysisSchema.parse_llm_json(raw_result)
    if isinstance(raw_result, dict):
        if {"parsed", "raw", "parsing_error"} & set(raw_result):
            if raw_result.get("parsed") is not None:
                return _coerce_lead_analysis(raw_result["parsed"])
            return _lead_analysis_from_message(raw_result.get("raw"))
        return LeadAnalysisSchema.model_validate(raw_result)
    return LeadAnalysisSchema.model_validate(raw_result)


async def analyze_and_score_lead(state: AgentState, config: RunnableConfig) -> dict:
    cfg = _cfg(config)
    settings: Settings = cfg["settings"]
    analyzer_model: BaseChatModel = cfg.get("analyzer_model") or cfg["chat_model"]
    lead_repo: ScopedLeadRepo = cfg["lead_repo"]
    showroom_repo: ReadOnlyShowroomRepo = cfg["showroom_repo"]

    existing = lead_repo.get_current_lead()
    existing_profile = LeadOut.model_validate(existing).model_dump(mode="json") if existing else None

    transcript = _format_transcript(state.get("messages") or [])
    existing_json = json.dumps(existing_profile or {}, ensure_ascii=False, default=str)

    analysis: LeadAnalysisSchema | None = None
    try:
        # function_calling avoids the OpenAI SDK's json_schema auto-parser, which
        # chokes on DeepSeek's occasional Markdown-fenced JSON; include_raw lets
        # us recover and parse the raw content ourselves as a fallback.
        structured = analyzer_model.with_structured_output(
            LeadAnalysisSchema,
            method="function_calling",
            include_raw=True,
        )
        raw_analysis = await structured.ainvoke(
            [
                SystemMessage(content=ANALYZER_SYSTEM_PROMPT),
                HumanMessage(
                    content=(
                        f"Existing lead profile (JSON):\n{existing_json}\n\n"
                        f"Conversation transcript:\n{transcript}"
                    )
                ),
            ]
        )
        fallback_text = ""
        if isinstance(raw_analysis, LeadAnalysisSchema):
            fallback_text = raw_analysis.model_dump_json()
        elif isinstance(raw_analysis, str):
            fallback_text = raw_analysis
        elif isinstance(raw_analysis, dict):
            if raw_analysis.get("raw") is not None:
                raw_message = raw_analysis.get("raw")
                fallback_text = _content_text(getattr(raw_message, "content", raw_message))
            else:
                fallback_text = json.dumps(raw_analysis, ensure_ascii=False, default=str)
        else:
            fallback_text = _content_text(getattr(raw_analysis, "content", raw_analysis))
        _record_session_tokens(
            cfg, tokens_from_llm_result(raw_analysis, fallback_text=fallback_text)
        )
        analysis = _coerce_lead_analysis(raw_analysis)
    except Exception as exc:  # noqa: BLE001 - analysis failure must not break chat
        logger.warning("Lead analysis failed: %s", exc)

    updates: dict[str, Any] = {}
    if analysis is not None:
        if analysis.customer_name:
            updates["customer_name"] = analysis.customer_name
        if analysis.phone:
            updates["phone"] = analysis.phone
        if analysis.city:
            branch = showroom_repo.find_by_city(analysis.city)
            updates["city"] = branch.city if branch else analysis.city
        elif analysis.cities:
            latest_city = analysis.cities[-1]
            branch = showroom_repo.find_by_city(latest_city)
            updates["city"] = branch.city if branch else latest_city
        if analysis.cities:
            updates["cities_json"] = analysis.cities
        elif existing is not None:
            existing_cities = list(getattr(existing, "cities", []) or [])
            if not existing_cities and existing.city:
                updates["cities_json"] = [existing.city]
        if analysis.interests:
            updates["interests_json"] = analysis.interests
        if analysis.space_type:
            updates["space_type"] = analysis.space_type
        if analysis.area_sqm:
            updates["area_sqm"] = analysis.area_sqm
        if analysis.preferred_style:
            updates["preferred_style"] = analysis.preferred_style
        if analysis.estimated_budget:
            updates["estimated_budget"] = analysis.estimated_budget
        if analysis.budget_tier != "unknown" or existing is None:
            updates["budget_tier"] = analysis.budget_tier
        if analysis.intent_score > 0 or existing is None:
            updates["intent_score"] = analysis.intent_score
        if analysis.labels:
            updates["labels_json"] = analysis.labels
        if analysis.status != "new" or existing is None:
            updates["status"] = analysis.status
        if analysis.ai_summary:
            updates["ai_summary"] = analysis.ai_summary

    effective_city = updates.get("city") or (existing.city if existing else None)
    if effective_city:
        branch = showroom_repo.find_by_city(effective_city)
        if branch:
            updates["nearest_showroom_id"] = branch.id
    updates["channel"] = state.get("channel") or "web"

    meaningful_keys = set(updates) - {"channel"}
    lead = None
    lead_profile = None
    should_notify = False
    if existing is not None or meaningful_keys:
        lead = lead_repo.upsert_current_lead(updates)
        lead_profile = LeadOut.model_validate(lead).model_dump(mode="json")
        should_notify = lead.status in ("hot", "vip") or int(lead.intent_score or 0) >= int(
            settings.admin_notify_intent_threshold
        )

    reply = state.get("reply") or ""
    if not reply:
        messages = state.get("messages") or []
        last = messages[-1] if messages else None
        reply = _content_text(getattr(last, "content", "")).strip()
    if not reply:
        reply = "Thank you — I have noted your details. How else may I assist you today?"

    return {
        "lead_profile": lead_profile,
        "should_notify_admin": bool(should_notify),
        "reply": reply,
    }


def route_after_analysis(state: AgentState) -> str:
    return "notify_admin" if state.get("should_notify_admin") else END


async def notify_admin(state: AgentState, config: RunnableConfig) -> dict:
    cfg = _cfg(config)
    lead_repo: ScopedLeadRepo = cfg["lead_repo"]
    notifier: NotificationService = cfg["notifier"]
    profile = state.get("lead_profile") or {}
    if not profile.get("id"):
        return {}
    # Atomic claim: only the caller that wins the UPDATE dispatches a notification.
    if not lead_repo.claim_admin_notification():
        return {}

    name = profile.get("customer_name") or "Unknown customer"
    status = profile.get("status") or "hot"
    intent_score = int(profile.get("intent_score") or 0)
    severity = "critical" if status == "vip" else "high"
    title = f"{'VIP' if status == 'vip' else 'Hot'} lead — {name}"

    lines = [profile.get("ai_summary") or f"{name} shows strong buying intent."]
    if profile.get("phone"):
        lines.append(f"Phone: {profile['phone']}")
    if profile.get("city"):
        lines.append(f"City: {profile['city']}")
    if profile.get("estimated_budget"):
        lines.append(f"Estimated budget: ${int(profile['estimated_budget']):,}")
    lines.append(
        f"Intent score: {intent_score}/100 · Tier: {profile.get('budget_tier', 'unknown')}"
    )
    if profile.get("labels"):
        lines.append(f"Labels: {', '.join(profile['labels'])}")
    if profile.get("session_id"):
        lines.append(f"Session: {profile['session_id']}")

    event = NotificationEvent(
        lead_id=profile.get("id"),
        severity=severity,
        title=title,
        message="\n".join(lines),
        metadata={
            "status": status,
            "intent_score": intent_score,
            "budget_tier": profile.get("budget_tier"),
            "labels": profile.get("labels") or [],
        },
    )
    await notifier.dispatch(event)
    return {}


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("load_context", load_context)
    graph.add_node("concierge_agent", concierge_agent)
    graph.add_node("tool_executor", tool_executor)
    graph.add_node("collect_turn_cards", collect_turn_cards)
    graph.add_node("analyze_and_score_lead", analyze_and_score_lead)
    graph.add_node("notify_admin", notify_admin)

    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "concierge_agent")
    graph.add_conditional_edges(
        "concierge_agent",
        route_after_concierge,
        ["tool_executor", "collect_turn_cards"],
    )
    graph.add_edge("tool_executor", "concierge_agent")
    graph.add_edge("collect_turn_cards", "analyze_and_score_lead")
    graph.add_conditional_edges(
        "analyze_and_score_lead",
        route_after_analysis,
        ["notify_admin", END],
    )
    graph.add_edge("notify_admin", END)
    return graph.compile()


@lru_cache(maxsize=1)
def get_agent_graph():
    return build_agent_graph()


def make_analyzer_model(settings: Settings, chat_model: BaseChatModel) -> BaseChatModel:
    """Use a separate faster/cheaper analyzer model if configured, else reuse."""
    if settings.llm_analyzer_model and settings.llm_analyzer_model != settings.llm_model:
        return build_chat_model(settings, settings.llm_analyzer_model)
    return chat_model
