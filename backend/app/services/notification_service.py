"""Pluggable admin notification dispatch.

``DatabaseNotifier`` is always enabled and writes rows to ``AdminNotification``
(powering the CRM alert bell). ``WebhookNotifier`` is optional and speaks a
payload shape compatible with Telegram Bot API, Slack, Discord, and n8n. Every
notifier is isolated so a failing webhook can never break a chat turn.
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import AdminNotification

logger = logging.getLogger(__name__)


@dataclass
class NotificationEvent:
    lead_id: Optional[int]
    severity: str
    title: str
    message: str
    metadata: dict = field(default_factory=dict)


class BaseNotifier(ABC):
    name = "base"

    @abstractmethod
    async def send(self, event: NotificationEvent) -> None:
        """Deliver one notification event."""


class DatabaseNotifier(BaseNotifier):
    name = "database"

    def __init__(self, db: Session):
        self._db = db

    async def send(self, event: NotificationEvent) -> None:
        row = AdminNotification(
            lead_id=event.lead_id,
            severity=event.severity,
            title=event.title,
            message=event.message,
            is_read=False,
        )
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)


class WebhookNotifier(BaseNotifier):
    name = "webhook"

    def __init__(self, url: str, timeout_seconds: float = 3.0):
        self.url = url
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _build_payload(url: str, event: NotificationEvent) -> dict:
        text = f"[{event.severity.upper()}] {event.title}\n{event.message}"
        lowered = url.lower()
        if "api.telegram.org" in lowered:
            payload: dict = {"text": text}
            chat_id = parse_qs(urlparse(url).query).get("chat_id", [None])[0]
            if chat_id:
                payload["chat_id"] = chat_id
            return payload
        if "discord.com/api/webhooks" in lowered or "discordapp.com/api/webhooks" in lowered:
            return {"content": text}
        if "hooks.slack.com" in lowered:
            return {"text": text}
        # Generic (n8n / custom endpoints) — include both text and content keys.
        return {
            "title": event.title,
            "message": event.message,
            "severity": event.severity,
            "lead_id": event.lead_id,
            "metadata": event.metadata,
            "text": text,
            "content": text,
        }

    async def send(self, event: NotificationEvent) -> None:
        payload = self._build_payload(self.url, event)
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(self.url, json=payload)
            response.raise_for_status()


class NotificationService:
    def __init__(self, notifiers: list[BaseNotifier], timeout_seconds: float = 3.0):
        self._notifiers = notifiers
        self._timeout_seconds = timeout_seconds

    @property
    def notifiers(self) -> list[BaseNotifier]:
        return list(self._notifiers)

    async def _safe_send(self, notifier: BaseNotifier, event: NotificationEvent) -> None:
        try:
            await asyncio.wait_for(
                notifier.send(event),
                timeout=self._timeout_seconds + 0.5,
            )
        except Exception as exc:  # noqa: BLE001 - never let a notifier break chat
            logger.warning("Notifier %s failed: %s", notifier.name, exc)

    async def dispatch(self, event: NotificationEvent) -> None:
        if not self._notifiers:
            return
        await asyncio.gather(
            *(self._safe_send(notifier, event) for notifier in self._notifiers),
            return_exceptions=True,
        )


def create_notification_service(db: Session, settings: Settings | None = None) -> NotificationService:
    settings = settings or get_settings()
    notifiers: list[BaseNotifier] = [DatabaseNotifier(db)]
    webhook_url = (settings.admin_webhook_url or "").strip()
    if webhook_url:
        notifiers.append(WebhookNotifier(webhook_url, settings.webhook_timeout_seconds))
    return NotificationService(notifiers, timeout_seconds=settings.webhook_timeout_seconds)
