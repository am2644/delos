import uuid

from sqlalchemy import func, select

from app.agent.service import LangGraphAgentService
from app.agent.state import LeadAnalysisSchema
from app.config import get_settings
from app.models import AdminNotification
from app.repositories import ScopedLeadRepo
from app.services.notification_service import (
    BaseNotifier,
    DatabaseNotifier,
    NotificationEvent,
    NotificationService,
    WebhookNotifier,
)
from tests.fake_llm import FakeChatModel


async def test_high_intent_lead_triggers_admin_notification_exactly_once(db):
    fake = FakeChatModel(
        structured_result=LeadAnalysisSchema(
            customer_name="Sara",
            phone="07501234567",
            city="Erbil",
            space_type="Kitchen",
            area_sqm=30,
            preferred_style="Modern",
            budget_tier="luxury",
            estimated_budget=40000,
            intent_score=92,
            labels=["high-budget", "kitchen", "erbil", "ready-to-visit"],
            status="vip",
            ai_summary="Sara from Erbil wants a luxury kitchen and is ready to visit.",
        ),
        plain_reply="It would be my pleasure to arrange a private consultation with a Delos designer.",
    )
    service = LangGraphAgentService(
        db=db,
        language="en",
        chat_model=fake,
        settings=get_settings(),
    )
    sid = str(uuid.uuid4())

    first = await service.process_message(
        sid,
        "I want a luxury kitchen in Erbil, budget around $40,000 — ready to visit",
        locale="en",
    )
    assert first.lead is not None
    lead_id = first.lead.id

    rows = db.scalars(select(AdminNotification).where(AdminNotification.lead_id == lead_id)).all()
    assert len(rows) == 1
    assert rows[0].severity == "critical"
    assert "VIP" in rows[0].title
    assert rows[0].is_read is False

    lead = ScopedLeadRepo(db, sid).get_current_lead()
    assert lead is not None
    assert lead.admin_notified is True
    assert lead.status == "vip"
    assert lead.intent_score == 92
    assert lead.budget_tier == "luxury"
    assert lead.labels_json == ["high-budget", "kitchen", "erbil", "ready-to-visit"]

    # Second turn: the atomic claim is already spent, so no duplicate alert fires.
    await service.process_message(sid, "thank you", locale="en")
    db.expire_all()
    count = db.scalar(
        select(func.count())
        .select_from(AdminNotification)
        .where(AdminNotification.lead_id == lead_id)
    )
    assert count == 1
    assert ScopedLeadRepo(db, sid).claim_admin_notification() is False


async def test_low_intent_lead_does_not_notify(db):
    fake = FakeChatModel(
        structured_result=LeadAnalysisSchema(
            space_type="Kitchen",
            status="qualified",
            intent_score=35,
            labels=["kitchen"],
            ai_summary="Customer is browsing kitchens.",
        ),
        plain_reply="Our Italian kitchens are a beautiful place to start.",
    )
    service = LangGraphAgentService(
        db=db,
        language="en",
        chat_model=fake,
        settings=get_settings(),
    )
    sid = str(uuid.uuid4())
    response = await service.process_message(sid, "I am just browsing kitchens", locale="en")
    assert response.lead is not None
    assert response.lead.intent_score == 35
    assert db.scalar(select(func.count()).select_from(AdminNotification)) == 0
    lead = ScopedLeadRepo(db, sid).get_current_lead()
    assert lead is not None and lead.admin_notified is False


class _FailingNotifier(BaseNotifier):
    name = "failing"

    async def send(self, event: NotificationEvent) -> None:
        raise RuntimeError("webhook exploded")


async def test_notification_service_isolates_notifier_failures(db):
    service = NotificationService(
        [DatabaseNotifier(db), _FailingNotifier()],
        timeout_seconds=0.5,
    )
    event = NotificationEvent(
        lead_id=None,
        severity="high",
        title="Test alert",
        message="Body text",
    )
    await service.dispatch(event)  # must not raise
    rows = db.scalars(select(AdminNotification)).all()
    assert len(rows) == 1
    assert rows[0].title == "Test alert"


def test_webhook_payload_is_provider_compatible():
    event = NotificationEvent(lead_id=7, severity="high", title="Hot lead", message="Body")

    slack = WebhookNotifier._build_payload("https://hooks.slack.com/services/T/B/X", event)
    assert slack["text"].endswith("Body")

    discord = WebhookNotifier._build_payload(
        "https://discord.com/api/webhooks/123/abc", event
    )
    assert discord["content"].startswith("[HIGH] Hot lead")

    telegram = WebhookNotifier._build_payload(
        "https://api.telegram.org/botTOKEN/sendMessage?chat_id=555", event
    )
    assert telegram["chat_id"] == "555"
    assert "text" in telegram

    n8n = WebhookNotifier._build_payload("https://n8n.example.com/webhook/abc", event)
    assert n8n["title"] == "Hot lead"
    assert n8n["lead_id"] == 7
    assert n8n["severity"] == "high"
