from datetime import datetime, timezone
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .validation import validate_session_id


def _assume_utc(value: datetime) -> datetime:
    # SQLite returns naive datetimes; they are always stored in UTC.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# ---------- Catalog / Showrooms ----------

class CatalogItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    brand: str
    category: str
    style: str
    subcategory: str = ""
    pricing_mode: str = "per_sqm"
    description: str
    source_url: str = ""
    image_url: str
    gallery_images: list[str] = Field(default_factory=list)


class ShowroomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    city: str
    name: str
    address: str
    phone: str
    whatsapp_number: str
    working_hours: str
    lat: float
    lng: float


class ShowroomBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    city: str
    name: str
    address: str
    phone: str
    working_hours: str


# ---------- Admin auth ----------

class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class AdminSessionOut(BaseModel):
    authenticated: bool
    username: Optional[str] = None


# ---------- Admin settings ----------

ArabicReplyStyle = Literal["dialect", "formal"]


class SettingsOut(BaseModel):
    arabic_reply_style: ArabicReplyStyle = "dialect"


class SettingsUpdateRequest(BaseModel):
    arabic_reply_style: ArabicReplyStyle


# ---------- Leads ----------

PIPELINE_STATUSES = ("new", "contacted", "booked", "won", "lost")


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: str
    customer_name: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    space_type: Optional[str] = None
    area_sqm: Optional[float] = None
    preferred_style: Optional[str] = None
    estimated_budget: Optional[int] = None
    nearest_showroom_id: Optional[int] = None
    nearest_showroom: Optional[ShowroomBrief] = None
    ai_summary: Optional[str] = None
    status: str = "new"
    temperature: str = "cold"
    pipeline_status: str = "new"
    notes: Optional[str] = None
    intent_score: int = 0
    budget_tier: str = "unknown"
    labels: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    channel: str = "web"
    created_at: datetime

    @field_validator("created_at", mode="after")
    @classmethod
    def _utc_created_at(cls, value: datetime) -> datetime:
        return _assume_utc(value)


class LeadUpdateRequest(BaseModel):
    status: Optional[str] = None
    pipeline_status: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("status", "pipeline_status", mode="before")
    @classmethod
    def _normalize_status(cls, value):
        if value is None:
            return None
        text = str(value).strip().lower()
        if text not in PIPELINE_STATUSES:
            raise ValueError(
                f"status must be one of: {', '.join(PIPELINE_STATUSES)}"
            )
        return text


class LeadStats(BaseModel):
    total: int = 0
    hot: int = 0
    warm: int = 0
    cold: int = 0
    new: int = 0
    contacted: int = 0
    booked: int = 0
    won: int = 0
    lost: int = 0


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lead_id: Optional[int] = None
    severity: str
    title: str
    message: str
    is_read: bool
    created_at: datetime

    @field_validator("created_at", mode="after")
    @classmethod
    def _utc_created_at(cls, value: datetime) -> datetime:
        return _assume_utc(value)


# ---------- Rich chat cards ----------

class CatalogCard(BaseModel):
    type: Literal["catalog_card"] = "catalog_card"
    item: CatalogItemOut


class ShowroomCard(BaseModel):
    type: Literal["showroom_card"] = "showroom_card"
    data: ShowroomOut


AgentCard = Annotated[
    Union[CatalogCard, ShowroomCard],
    Field(discriminator="type"),
]


# ---------- Agent contract ----------

class AgentResponse(BaseModel):
    reply: str
    cards: list[AgentCard] = Field(default_factory=list)
    lead: Optional[LeadOut] = None
    session_limit_reached: bool = False
    # Internal UI-state hint persisted by the chat router (never returned to clients):
    # lets the next mock turn know it is waiting for a name / area / city.
    awaiting: Optional[str] = None


# ---------- Chat API ----------

class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1)
    language: Literal["en", "ar", "ku"] = "en"

    @field_validator("session_id")
    @classmethod
    def _uuid4_session_id(cls, value: str) -> str:
        return validate_session_id(value)

    @field_validator("message")
    @classmethod
    def _non_blank_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    cards: list[AgentCard] = Field(default_factory=list)
    lead: Optional[LeadOut] = None
    session_limit_reached: bool = False
    created_at: datetime

    @field_validator("created_at", mode="after")
    @classmethod
    def _utc_created_at(cls, value: datetime) -> datetime:
        return _assume_utc(value)


class ChatMessageOut(BaseModel):
    id: int
    role: str
    content: str
    cards: list[AgentCard] = Field(default_factory=list)
    created_at: datetime

    @field_validator("created_at", mode="after")
    @classmethod
    def _utc_created_at(cls, value: datetime) -> datetime:
        return _assume_utc(value)


class ChatHistoryOut(BaseModel):
    session_id: str
    messages: list[ChatMessageOut]


# ---------- Voice / speech-to-text API ----------

class TranscribeResponse(BaseModel):
    text: str


# ---------- Estimate / quote API ----------

class EstimateRequest(BaseModel):
    area_sqm: float = Field(gt=0, le=5000)
    catalog_item_id: int


class QuoteGuidanceResponse(BaseModel):
    status: Literal["quote_required"] = "quote_required"
    pricing_mode: str
    catalog_item_id: int
    item_name: str
    brand: str
    category: str
    subcategory: str = ""
    style: str
    message: str
    next_steps: list[str] = Field(default_factory=list)
