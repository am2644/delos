"""``LangGraphAgentService`` — the real Phase 2 agent behind ``BaseAgentService``."""

from __future__ import annotations

import logging
from typing import Optional

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import TypeAdapter
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..repositories import (
    ReadOnlyCatalogRepo,
    ReadOnlyShowroomRepo,
    ScopedConversationRepo,
    ScopedLeadRepo,
    ScopedSessionRepo,
)
from ..schemas import AgentCard, AgentResponse, LeadOut
from ..services.agent_service import BaseAgentService, Lang
from ..services.notification_service import NotificationService, create_notification_service
from ..services.reply_style import get_arabic_reply_style
from .graph import get_agent_graph, make_analyzer_model
from .guardrails import check_message_guardrail, session_limit_reached_message
from .llm import build_chat_model
from .rag.base import BaseCatalogRetriever
from .rag.retriever import SQLiteFTSCatalogRetriever

logger = logging.getLogger(__name__)

_CARD_ADAPTER = TypeAdapter(list[AgentCard])


class LangGraphAgentService(BaseAgentService):
    def __init__(
        self,
        db: Session,
        language: Lang = "en",
        *,
        chat_model: Optional[BaseChatModel] = None,
        analyzer_model: Optional[BaseChatModel] = None,
        settings: Optional[Settings] = None,
        retriever: Optional[BaseCatalogRetriever] = None,
        notifier: Optional[NotificationService] = None,
    ):
        self.db = db
        self.language = language if language in ("en", "ar", "ku") else "en"
        self.settings = settings or get_settings()

        if chat_model is not None:
            self.chat_model = chat_model
            self.analyzer_model = analyzer_model or make_analyzer_model(self.settings, chat_model)
        else:
            self.chat_model = build_chat_model(self.settings, self.settings.llm_model)
            self.analyzer_model = analyzer_model or make_analyzer_model(
                self.settings, self.chat_model
            )

        self.catalog_repo = ReadOnlyCatalogRepo(db)
        self.showroom_repo = ReadOnlyShowroomRepo(db)
        self.retriever = retriever or SQLiteFTSCatalogRetriever(self.catalog_repo)
        self.notifier = notifier or create_notification_service(db, self.settings)
        self.graph = get_agent_graph()

    async def process_message(
        self,
        session_id: str,
        message: str,
        locale: str | None = None,
        channel: str = "web",
    ) -> AgentResponse:
        effective_locale = locale if locale in ("en", "ar", "ku") else self.language
        arabic_style = get_arabic_reply_style(self.db)
        lead_repo = ScopedLeadRepo(self.db, session_id)
        conversation_repo = ScopedConversationRepo(self.db, session_id)
        session_repo = ScopedSessionRepo(self.db, session_id)

        tokens_used, turn_count = session_repo.get_usage()
        if (
            tokens_used >= int(self.settings.max_tokens_per_session)
            or turn_count >= int(self.settings.max_turns_per_session)
        ):
            existing_lead = lead_repo.get_current_lead()
            return AgentResponse(
                reply=session_limit_reached_message(effective_locale, arabic_style),
                cards=[],
                lead=LeadOut.model_validate(existing_lead) if existing_lead else None,
                session_limit_reached=True,
            )

        guardrail = check_message_guardrail(message or "", effective_locale, arabic_style)
        if guardrail.blocked:
            session_repo.increment_turn()
            existing_lead = lead_repo.get_current_lead()
            return AgentResponse(
                reply=guardrail.reply,
                cards=[],
                lead=LeadOut.model_validate(existing_lead) if existing_lead else None,
            )

        session_repo.increment_turn()

        config = {
            "configurable": {
                "settings": self.settings,
                "db": self.db,
                "session_id": session_id,
                "arabic_style": arabic_style,
                "lead_repo": lead_repo,
                "conversation_repo": conversation_repo,
                "session_repo": session_repo,
                "catalog_repo": self.catalog_repo,
                "showroom_repo": self.showroom_repo,
                "retriever": self.retriever,
                "notifier": self.notifier,
                "chat_model": self.chat_model,
                "analyzer_model": self.analyzer_model,
                "rag_top_k": self.settings.rag_top_k,
                "cards_sink": [],
            }
        }

        initial_state = {
            "messages": [],
            "user_message": message,
            "session_id": session_id,
            "channel": channel or "web",
            "locale": effective_locale,
            "cards": [],
            "catalog_cards": [],
            "showroom_cards": [],
            "estimate_card": None,
            "tool_iterations": 0,
            "max_tool_iterations": self.settings.max_tool_iterations,
            "should_notify_admin": False,
            "lead_profile": None,
            "reply": "",
        }

        result = await self.graph.ainvoke(initial_state, config=config)

        cards = _CARD_ADAPTER.validate_python(result.get("cards") or [])
        lead = lead_repo.get_current_lead()
        return AgentResponse(
            reply=result.get("reply") or "",
            cards=cards,
            lead=LeadOut.model_validate(lead) if lead else None,
        )
