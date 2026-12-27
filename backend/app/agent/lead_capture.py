"""Deterministic buyer-intent detection and contact-capture directives.

Shared by the LangGraph concierge (per-turn prompt directive) and the offline
mock agent so both engines recognise serious buyers — real prospective
customers likely to spend money — and proactively ask for their name and
phone/WhatsApp number.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

_PHONE_RE = re.compile(r"(?<!\d)(?:(?:\+|00)?964|0)?[\s-]?7(?:[\s-]?\d){9}(?!\d)")

_AREA_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:m\s*2|m²|sqm|sq\.?\s*m|square\s*met(?:er|re)s?|met(?:er|re)s?"
    r"|متر|مترا|امتار|أمتار|م²|م2|مەتر)",
    re.IGNORECASE,
)

_CURRENCY_RE = re.compile(
    r"(?:[$€]\s*\d|\b\d[\d,]*\s*(?:usd|dollars?|iqd|dinars?)\b|دولار|دينار|دۆلار|دینار)",
    re.IGNORECASE,
)

_SIGNAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "price/quote",
        re.compile(
            r"\b(?:price[sd]?|pricing|cost[s]?|how\s+much|quote[sd]?|quotation|estimates?|budget)\b"
            r"|\binstall?ments?\b"
            r"|سعر|أسعار|اسعار|شكد|شگد|بشكد|كم\s+يكلف|تكلفة|ميزانية|عرض\s+سعر|تقدير|تقسيط|أقساط|اقساط"
            r"|نرخ|نرخی|چەند|بودجە|تێچوو|خەمڵێن|قەست",
            re.IGNORECASE,
        ),
    ),
    (
        "delivery/installation",
        re.compile(
            r"\b(?:delivery|deliver|installation|install|shipping)\b"
            r"|توصيل|تركيب|تنصيب|گەیاندن|دانان|دامەزراندن",
            re.IGNORECASE,
        ),
    ),
    (
        "showroom-visit",
        re.compile(
            r"\b(?:showroom|showrooms|branch|branches|visit|appointment|consultation|consult|book|booking|reserve|nearest)\b"
            r"|معرض|المعرض|معارض|زيارة|أزور|ازور|استشارة|استشاره|موعد|احجز|حجز|أحجز|أقرب"
            r"|پێشانگا|سەردان|ڕاوێژ|چاوپێکەوتن|نزیکترین",
            re.IGNORECASE,
        ),
    ),
    (
        "timeline",
        re.compile(
            r"\b(?:this\s+month|next\s+month|soon|asap|handover|renovat\w*|moving\s+in"
            r"|ready\s+to\s+(?:buy|order|start))\b"
            r"|هذا\s+الشهر|الشهر\s+القادم|قريبا|قريباً|قريب|بعد\s+التسليم|تسليم|تجديد"
            r"|ئەم\s+مانگە|مانگی\s+داهاتوو|بەم\s+زووانە|نۆژەنکردنەوە",
            re.IGNORECASE,
        ),
    ),
    (
        "project/property",
        re.compile(
            r"\b(?:villa|house|apartment|flat|duplex|project|property|properties|renovation"
            r"|full[\s-]home|whole\s+(?:home|house)|new\s+home)\b"
            r"|\bhome\b(?!\s+decoration)"
            r"|فيلا|بيت|دار|شقة|منزل|عقار|مشروع|بيت\s+كامل|البيت\s+كله"
            r"|ڤێلا|ماڵ|ئەپارتمان|پڕۆژە",
            re.IGNORECASE,
        ),
    ),
    (
        "buy-intent",
        re.compile(
            r"\b(?:want\s+to\s+buy|ready\s+to\s+buy|looking\s+to\s+buy|planning\s+to\s+buy"
            r"|place\s+an\s+order|purchase)\b"
            r"|أريد\s+أشتري|اريد\s+اشتري|ناوي\s+أشتري|ناوي\s+اشتري|شراء|أطلب|اطلب"
            r"|بکڕم|کڕین|داواکاری",
            re.IGNORECASE,
        ),
    ),
]

_DECLINE_RE = re.compile(
    r"\b(?:no\s+thanks?|no\s+thank\s+you|not\s+now|maybe\s+later|no\s+need|not\s+interested"
    r"|don'?t\s+(?:call|contact|message|text)\s+me|i'?ll\s+contact\s+you|skip\s+it)\b"
    r"|لا\s*شكرا|لا\s*شكرًا|مو\s*هسه|مو\s*الآن|مو\s*الان|ما\s*اريد|ما\s*أريد|لا\s*داعي|ما\s*محتاج|ما\s*احتاج"
    r"|نەخێر|ئێستا\s*نا|پێویست\s*ناکات",
    re.IGNORECASE,
)

_ASK_MARKER_RE = re.compile(
    r"\byour\s+(?:full\s+)?(?:name|phone|number|whats\s*app|whatsapp|contact|mobile)\b"
    r"|\b(?:share|send|give|leave|provide|tell)\s+(?:me\s+|us\s+)?your\b"
    r"|what(?:'s|\s+is)\s+your\s+(?:name|number|phone)"
    r"|اسمك|اسم\s+حضرتك|رقمك|رقم\s+هاتفك|رقم\s+الواتساب|واتسابك|هاتفك|موبايلك"
    r"|ناوت|ژمارەکەت|تەلەفۆنەکەت|واتساپەکەت",
    re.IGNORECASE,
)

_NAME_HINT_PATTERNS = (
    re.compile(
        r"\b(?:my\s+name\s+is|name\s+is|i\s+am|i['’]m|call\s+me|this\s+is)\s+([A-Za-z][A-Za-z' -]{1,32})",
        re.IGNORECASE,
    ),
    re.compile(r"(?:اسمي|انا|اني|أنا|أني)\s+([؀-ۿ]+(?:\s+[؀-ۿ]+){0,3})"),
    re.compile(r"(?:ناومم|ناوم)\s+([؀-ۿ]+(?:\s+[؀-ۿ]+){0,3})"),
)

_NAME_HINT_STOP = {
    "looking", "interested", "searching", "planning", "trying", "here", "from", "a", "an", "the",
    "not", "just", "ready", "wondering", "want", "need", "would", "have", "can", "will", "am",
    "is", "are", "my", "your", "sorry", "still", "in", "and", "with", "for", "who", "at",
    "on", "to", "by", "via", "please", "number", "phone", "mobile", "whatsapp",
}

_STRONG_LABELS = {
    "serious-buyer",
    "high-budget",
    "vip",
    "ready-to-visit",
    "consultation-requested",
}


def detect_buying_signals(text: str) -> list[str]:
    """Return human-readable buying-intent signals found in a customer message."""
    raw = (text or "").strip()
    if not raw:
        return []
    signals: list[str] = []
    for label, pattern in _SIGNAL_PATTERNS:
        if pattern.search(raw):
            signals.append(label)
    if _AREA_RE.search(raw):
        signals.append("area/dimensions")
    if _CURRENCY_RE.search(raw):
        signals.append("budget/currency")
    if _PHONE_RE.search(raw):
        signals.append("phone-shared")
    return signals


def lead_buyer_signals(lead_profile: Optional[dict[str, Any]]) -> list[str]:
    """Return buying-intent signals already persisted on the lead profile."""
    profile = lead_profile or {}
    if not profile:
        return []
    signals: list[str] = []
    status = str(profile.get("status") or "").lower()
    if status in {"qualified", "hot", "vip"}:
        signals.append(f"lead-status:{status}")
    try:
        score = int(profile.get("intent_score") or 0)
    except (TypeError, ValueError):
        score = 0
    if score >= 60:
        signals.append(f"intent-score:{score}")
    if str(profile.get("temperature") or "").lower() == "hot":
        signals.append("lead-temperature:hot")
    tier = str(profile.get("budget_tier") or "").lower()
    if tier in {"premium", "luxury"}:
        signals.append(f"budget-tier:{tier}")
    if profile.get("estimated_budget"):
        signals.append("budget-stated")
    if profile.get("area_sqm"):
        signals.append("area-known")
    labels = {str(label).lower() for label in (profile.get("labels") or [])}
    for label in sorted(labels & _STRONG_LABELS):
        signals.append(f"label:{label}")
    interests = {str(interest).lower() for interest in (profile.get("interests") or [])}
    if "full_home" in interests:
        signals.append("full-home")
    if len(profile.get("cities") or []) >= 2:
        signals.append("multiple-properties")
    return signals


def has_contact_decline(text: str) -> bool:
    return bool(_DECLINE_RE.search(text or ""))


def _message_has_name(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    for pattern in _NAME_HINT_PATTERNS:
        match = pattern.search(raw)
        if not match:
            continue
        candidate = match.group(1).strip()
        first = candidate.split()[0].lower() if candidate.split() else ""
        if first and first not in _NAME_HINT_STOP:
            return True
    return False


def missing_contact_fields(
    lead_profile: Optional[dict[str, Any]], user_message: str = ""
) -> list[str]:
    """Contact details still unknown, taking the latest message into account."""
    profile = lead_profile or {}
    has_name = bool(str(profile.get("customer_name") or "").strip()) or _message_has_name(
        user_message
    )
    has_phone = bool(str(profile.get("phone") or "").strip()) or bool(
        _PHONE_RE.search(user_message or "")
    )
    missing: list[str] = []
    if not has_name:
        missing.append("name")
    if not has_phone:
        missing.append("phone/WhatsApp number")
    return missing


def contact_declined(lead_profile: Optional[dict[str, Any]], user_message: str = "") -> bool:
    labels = {str(label).lower() for label in ((lead_profile or {}).get("labels") or [])}
    return "contact-declined" in labels or has_contact_decline(user_message)


def last_assistant_asked_for_contact(recent_assistant_messages: Optional[Iterable[str]]) -> bool:
    if not recent_assistant_messages:
        return False
    messages = [text for text in recent_assistant_messages if text]
    if not messages:
        return False
    return bool(_ASK_MARKER_RE.search(messages[-1]))


def build_contact_capture_directive(
    lead_profile: Optional[dict[str, Any]],
    user_message: str,
    recent_assistant_messages: Optional[Iterable[str]] = None,
) -> str:
    """Per-turn prompt directive telling the concierge whether/how to ask for contact info."""
    message = user_message or ""
    profile = lead_profile or {}

    if contact_declined(profile, message):
        return (
            "CONTACT CAPTURE DIRECTIVE (this turn): The customer declined sharing contact "
            "details. Do NOT ask for their name, phone or WhatsApp in this reply — keep "
            "helping with their Delos request normally."
        )

    missing = missing_contact_fields(profile, message)
    if not missing:
        return (
            "CONTACT CAPTURE DIRECTIVE (this turn): The customer's name and phone/WhatsApp "
            "are already captured. Never ask for contact details again — just assist them."
        )

    signals = list(
        dict.fromkeys(detect_buying_signals(message) + lead_buyer_signals(profile))
    )
    if not signals:
        return ""

    missing_label = " and ".join(missing)
    lines = [
        "CONTACT CAPTURE DIRECTIVE (this turn — apply the SERIOUS BUYER rules above):",
        f"- Genuine buying intent detected: {', '.join(signals[:6])}.",
        f"- Contact info still missing: {missing_label}.",
    ]
    if last_assistant_asked_for_contact(recent_assistant_messages):
        lines.append(
            "- You already asked for contact details in your previous reply. Do NOT repeat "
            "the request in this turn unless the customer just supplied part of the missing "
            "info (then ask only for the remaining part) or explicitly asks to book/visit."
        )
    else:
        lines.append(
            "- This is a real prospective buyer, not casual browsing. Answer their request in "
            "1-2 short sentences, then ask for the missing info in ONE short, warm closing "
            "sentence in the customer's language (WhatsApp number preferred). That contact "
            "request is your single question for this reply — do not ask anything else."
        )
    lines.append(
        "- If the customer already provided that detail in their latest message, acknowledge "
        "it instead of asking again. Never invent contact details yourself."
    )
    return "\n".join(lines)
