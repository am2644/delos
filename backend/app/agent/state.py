"""Graph state and structured lead-analysis schema."""

from __future__ import annotations

import re
from typing import Annotated, Any, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, field_validator, model_validator

from .normalizers import (
    canonical_category_or_none,
    canonical_style_or_none,
    normalize_budget_tier,
    normalize_cities,
    normalize_interests,
    normalize_labels,
    normalize_status,
)


_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*(?P<body>.*?)\s*```", re.IGNORECASE | re.DOTALL)


def extract_json_payload(text: str) -> str:
    """Strip Markdown code fences / surrounding prose from an LLM JSON reply."""
    cleaned = (text or "").strip()
    fenced = _FENCED_JSON_RE.search(cleaned)
    if fenced:
        cleaned = fenced.group("body").strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return cleaned


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    user_message: str
    session_id: str
    channel: str
    locale: str
    # Rich-card buckets are strictly per-turn: reset at the start of every user turn
    # and extracted only from ToolMessages produced after the latest HumanMessage.
    cards: list[dict]
    catalog_cards: list[dict]
    showroom_cards: list[dict]
    estimate_card: dict | None
    lead_profile: dict | None
    tool_iterations: int
    max_tool_iterations: int
    should_notify_admin: bool
    reply: str


class LeadAnalysisSchema(BaseModel):
    """Structured qualification output produced by ``with_structured_output``.

    Every validator is tolerant/coercive so a slightly noisy LLM response never
    breaks a chat turn; unknown values degrade to ``None`` / defaults.
    """

    customer_name: Optional[str] = Field(
        default=None,
        description="Customer's name if they shared it in the conversation.",
    )
    phone: Optional[str] = Field(
        default=None,
        description="Phone / WhatsApp number, normalized to Iraqi format 07XXXXXXXXX when possible.",
    )
    city: Optional[str] = Field(
        default=None,
        description="Iraqi city: Erbil, Baghdad, Sulaymaniyah or Kirkuk.",
    )
    cities: list[str] = Field(
        default_factory=list,
        description=(
            "Every Iraqi city/governorate mentioned anywhere in the conversation, "
            "e.g. ['Erbil', 'Najaf']."
        ),
    )
    interests: list[str] = Field(
        default_factory=list,
        description=(
            "Every product interest mentioned, normalized lowercase snake_case, e.g. "
            "['kitchen', 'bookcase', 'wardrobe', 'living_room', 'dining_table', "
            "'chairs', 'flooring', 'bedroom', 'sofa', 'bed', 'outdoor', 'full_home']."
        ),
    )
    space_type: Optional[str] = Field(
        default=None,
        description="One of: Kitchen, Wardrobe, Living, Bedroom, Flooring, Outdoor.",
    )
    area_sqm: Optional[float] = Field(
        default=None,
        description="Approximate area of the space in square meters, if mentioned or implied.",
    )
    preferred_style: Optional[str] = Field(
        default=None,
        description="One of: Modern, Classic, Minimal.",
    )
    budget_tier: str = Field(
        default="unknown",
        description="One of: unknown, standard, premium, luxury.",
    )
    estimated_budget: Optional[int] = Field(
        default=None,
        description="Estimated budget in USD when stated or clearly implied.",
    )
    intent_score: int = Field(
        default=0,
        description="Purchase intent score from 0 (just browsing) to 100 (ready to buy now).",
    )
    labels: list[str] = Field(
        default_factory=list,
        description=(
            "Short lowercase kebab-case labels, e.g. "
            "['high-budget', 'kitchen', 'erbil', 'ready-to-visit']."
        ),
    )
    status: str = Field(
        default="new",
        description="Lead status: new, qualified, hot, or vip.",
    )
    ai_summary: str = Field(
        default="",
        description="Concise 1-2 sentence English summary of the lead for the sales team.",
    )

    @field_validator("customer_name", "city", mode="before")
    @classmethod
    def _clean_short_text(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        text = str(value).strip()
        return text[:120] or None

    @field_validator("cities", mode="before")
    @classmethod
    def _clean_cities(cls, value: Any) -> list[str]:
        return normalize_cities(value)

    @field_validator("interests", mode="before")
    @classmethod
    def _clean_interests(cls, value: Any) -> list[str]:
        return normalize_interests(value)

    @model_validator(mode="after")
    def _backfill_cities_from_city(self) -> "LeadAnalysisSchema":
        if not self.cities and self.city:
            self.cities = normalize_cities([self.city])
        return self

    @field_validator("phone", mode="before")
    @classmethod
    def _clean_phone(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        raw = str(value).strip()
        if not raw:
            return None
        digits = re.sub(r"\D", "", raw)
        if len(digits) < 7:
            return None
        if digits.startswith("00964"):
            digits = digits[5:]
        elif digits.startswith("964"):
            digits = digits[3:]
        if digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10 and digits.startswith("7"):
            return "0" + digits
        return raw[:40]

    @field_validator("space_type", mode="before")
    @classmethod
    def _clean_space(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        return canonical_category_or_none(str(value))

    @field_validator("preferred_style", mode="before")
    @classmethod
    def _clean_style(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        return canonical_style_or_none(str(value))

    @field_validator("area_sqm", mode="before")
    @classmethod
    def _clean_area(cls, value: Any) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number <= 0 or number > 5000:
            return None
        return round(number, 1)

    @field_validator("budget_tier", mode="before")
    @classmethod
    def _clean_tier(cls, value: Any) -> str:
        return normalize_budget_tier(None if value is None else str(value))

    @field_validator("estimated_budget", mode="before")
    @classmethod
    def _clean_budget(cls, value: Any) -> Optional[int]:
        if value is None or value == "":
            return None
        try:
            number = int(float(value))
        except (TypeError, ValueError):
            return None
        if number <= 0 or number > 10_000_000:
            return None
        return number

    @field_validator("intent_score", mode="before")
    @classmethod
    def _clean_intent(cls, value: Any) -> int:
        try:
            number = int(float(value))
        except (TypeError, ValueError):
            return 0
        return max(0, min(100, number))

    @field_validator("labels", mode="before")
    @classmethod
    def _clean_labels(cls, value: Any) -> list[str]:
        return normalize_labels(value)

    @field_validator("status", mode="before")
    @classmethod
    def _clean_status(cls, value: Any) -> str:
        return normalize_status(None if value is None else str(value))

    @field_validator("ai_summary", mode="before")
    @classmethod
    def _clean_summary(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()[:800]

    @classmethod
    def parse_llm_json(cls, text: str) -> "LeadAnalysisSchema":
        """Parse raw or Markdown-fenced JSON text returned by an LLM."""
        return cls.model_validate_json(extract_json_payload(text))
