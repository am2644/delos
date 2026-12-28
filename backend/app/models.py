from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CatalogItem(Base):
    __tablename__ = "catalog_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    brand: Mapped[str] = mapped_column(String(60), index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)  # Kitchen | Wardrobe | Living | Bedroom | Flooring | Outdoor
    style: Mapped[str] = mapped_column(String(40), index=True)  # Modern | Classic | Minimal
    subcategory: Mapped[str] = mapped_column(String(80), default="", index=True)
    pricing_mode: Mapped[str] = mapped_column(String(20), default="per_sqm", index=True)
    description: Mapped[str] = mapped_column(Text)
    search_text: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(String(300), default="")
    image_url: Mapped[str] = mapped_column(String(300))
    gallery_images_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True, default=list)

    @property
    def gallery_images(self) -> list[str]:
        images = [str(path) for path in (self.gallery_images_json or []) if path]
        if images:
            return images
        return [self.image_url] if self.image_url else []


class Showroom(Base):
    __tablename__ = "showrooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    city: Mapped[str] = mapped_column(String(60), index=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(40))
    whatsapp_number: Mapped[str] = mapped_column(String(30))
    working_hours: Mapped[str] = mapped_column(String(80))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)


class FAQ(Base):
    __tablename__ = "faqs"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    answer_en: Mapped[str] = mapped_column(Text)
    answer_ar_msa: Mapped[str] = mapped_column(Text)
    answer_ar_iraqi: Mapped[str] = mapped_column(Text)
    answer_ku: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    city: Mapped[str | None] = mapped_column(String(60), nullable=True)
    space_type: Mapped[str | None] = mapped_column(String(40), nullable=True)  # Kitchen | Wardrobe | Living | Bedroom | Flooring | Outdoor
    area_sqm: Mapped[float | None] = mapped_column(Float, nullable=True)
    preferred_style: Mapped[str | None] = mapped_column(String(40), nullable=True)  # Modern | Classic | Minimal
    estimated_budget: Mapped[int | None] = mapped_column(Integer, nullable=True)  # USD midpoint
    nearest_showroom_id: Mapped[int | None] = mapped_column(ForeignKey("showrooms.id"), nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new | qualified | hot | vip
    pipeline_status: Mapped[str] = mapped_column(
        String(20), default="new", server_default="new"
    )  # new | contacted | booked | won | lost
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    intent_score: Mapped[int] = mapped_column(Integer, default=0)
    budget_tier: Mapped[str] = mapped_column(String(20), default="unknown")  # unknown | standard | premium | luxury
    labels_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    cities_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True, default=list)
    interests_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True, default=list)
    admin_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    channel: Mapped[str] = mapped_column(String(20), default="web")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    nearest_showroom: Mapped["Showroom | None"] = relationship("Showroom", lazy="joined")

    @property
    def labels(self) -> list[str]:
        return list(self.labels_json or [])

    @property
    def cities(self) -> list[str]:
        return [str(city) for city in (self.cities_json or []) if city]

    @property
    def interests(self) -> list[str]:
        return [str(interest) for interest in (self.interests_json or []) if interest]

    @property
    def temperature(self) -> str:
        status = (self.status or "").lower()
        score = int(self.intent_score or 0)
        if status in ("hot", "vip") or score >= 75:
            return "hot"
        if status == "qualified" or score >= 40:
            return "warm"
        return "cold"


class AdminNotification(Base):
    __tablename__ = "admin_notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), nullable=True, index=True)
    severity: Mapped[str] = mapped_column(String(20), default="high")
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SessionUsage(Base):
    __tablename__ = "session_usage"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    turn_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
