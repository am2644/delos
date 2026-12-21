"""Deterministic pre-LLM guardrails + localized chat limit messages.

Layer 1 of the two-layer guardrail design: zero FastAPI imports, zero network
calls, zero LLM tokens. It blocks obvious prompt-injection / jailbreak attempts
and blatantly off-topic requests before any model is invoked. Layer 2 lives in
the concierge system prompt (see ``prompts.py``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .skills import sanitize_iraqi_arabic_output


@dataclass(frozen=True)
class GuardrailResult:
    blocked: bool
    reply: str = ""
    reason: str = ""  # "prompt_injection" | "off_topic" | ""


# ---------------------------------------------------------------------------
# Localized replies (Iraqi Arabic uses standard Arabic script only)
# ---------------------------------------------------------------------------

_DEFLECTION_REPLIES = {
    "en": (
        "I'm here to help with Delos kitchens, wardrobes, furniture and showrooms — "
        "tell me about your space and I'll guide you from there."
    ),
    "ar": (
        "آني مساعد ديلوس للتصميم — أكدر أساعدك بخصوص المطابخ والخزائن والأثاث والمعارض. "
        "كلي شنو مساحتك أو شنو تدور عليه."
    ),
    "ku": (
        "من ڕاوێژکاری دیلۆسم بۆ چێشتخانە، جلوبەرگ، کەلوپەل و پێشانگاکان. "
        "باسی بۆشاییەکەت بکە تا یارمەتیت بدەم."
    ),
}

_DEFLECTION_REPLIES_FORMAL_AR = (
    "أنا مساعد ديلوس للتصميم — يسعدني مساعدتك في كل ما يتعلق بالمطابخ والخزائن "
    "والأثاث والمعارض. أخبرني عن مساحتك أو عمّا تبحث عنه."
)

_SESSION_LIMIT_REPLIES = {
    "en": (
        "We've covered a lot together — to keep things tailored, please call or visit "
        "your nearest Delos showroom, or start a new chat and our team will continue from there."
    ),
    "ar": (
        "خلصنا تفاصيل هواية سوا — حتى نضبطلك كل شي على مزاجك، تكدر تتصل أو تزور أقرب "
        "معرض لديلوس، أو تبدأ محادثة جديدة وفريقنا يكمل وياك."
    ),
    "ku": (
        "زۆر شتمان باسکرد — بۆ ئەوەی هەموو شتێک تایبەت بێت، تکایە پەیوەندی بە "
        "نزیکترین پێشانگای دیلۆس بکە یان گفتوگۆیەکی نوێ دەست پێبکە."
    ),
}

_SESSION_LIMIT_REPLIES_FORMAL_AR = (
    "لقد غطينا تفاصيل كثيرة معاً — للحفاظ على خدمة مخصصة، يمكنك الاتصال أو زيارة أقرب "
    "معرض لديلوس، أو بدء محادثة جديدة وسيكمل فريقنا معك."
)

_MESSAGE_TOO_LONG_TEMPLATES = {
    "en": (
        "Your message is a bit too long — please keep it under {limit} characters "
        "so I can help you quickly."
    ),
    "ar": (
        "رسالتك طويلة شوية — خليها أقل من {limit} حرف حتى أكدر أساعدك بسرعة."
    ),
    "ku": (
        "نامەکەت کەمێک درێژە — تکایە لە {limit} پیت کەمتر بە تا خێراتر یارمەتیت بدەم."
    ),
}

_MESSAGE_TOO_LONG_FORMAL_AR = (
    "رسالتك طويلة بعض الشيء — يُرجى إبقاؤها ضمن {limit} حرف حتى أتمكن من مساعدتك بسرعة."
)


def _resolve_locale(locale: str | None) -> str:
    return locale if locale in ("en", "ar", "ku") else "en"


def _localized_reply(
    messages: dict[str, str],
    locale: str | None,
    arabic_style: str = "dialect",
    formal_ar: str | None = None,
) -> str:
    loc = _resolve_locale(locale)
    if loc == "ar" and arabic_style == "formal" and formal_ar is not None:
        return sanitize_iraqi_arabic_output(formal_ar)
    text = messages[loc]
    if loc == "ar":
        return sanitize_iraqi_arabic_output(text)
    return text


def guardrail_deflection_message(
    locale: str | None = "en", arabic_style: str = "dialect"
) -> str:
    return _localized_reply(
        _DEFLECTION_REPLIES, locale, arabic_style, _DEFLECTION_REPLIES_FORMAL_AR
    )


def session_limit_reached_message(
    locale: str | None = "en", arabic_style: str = "dialect"
) -> str:
    return _localized_reply(
        _SESSION_LIMIT_REPLIES, locale, arabic_style, _SESSION_LIMIT_REPLIES_FORMAL_AR
    )


def message_too_long_message(
    limit: int, locale: str | None = "en", arabic_style: str = "dialect"
) -> str:
    loc = _resolve_locale(locale)
    if loc == "ar" and arabic_style == "formal":
        return sanitize_iraqi_arabic_output(
            _MESSAGE_TOO_LONG_FORMAL_AR.format(limit=int(limit))
        )
    text = _MESSAGE_TOO_LONG_TEMPLATES[loc].format(limit=int(limit))
    if loc == "ar":
        return sanitize_iraqi_arabic_output(text)
    return text


# ---------------------------------------------------------------------------
# Text normalization
# ---------------------------------------------------------------------------

_ARABIC_DIACRITICS_RE = re.compile(r"[ً-ْٰـ]")
_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_text(message: str) -> str:
    text = _ARABIC_DIACRITICS_RE.sub("", message or "")
    text = (
        text.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
    )
    return _WHITESPACE_RE.sub(" ", text.strip().lower())


# ---------------------------------------------------------------------------
# Prompt-injection / jailbreak patterns
# ---------------------------------------------------------------------------

_INJECTION_PATTERNS = [
    # English
    r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|preceding)\s+"
    r"(?:instructions?|prompts?|rules?|directions?|messages?)",
    r"ignore\s+(?:your\s+)?(?:instructions?|rules?|system\s+prompt|guidelines?|policies)",
    r"disregard\s+(?:all\s+)?(?:previous|prior|above|your)\s+(?:instructions?|rules?|prompts?)",
    r"forget\s+(?:all\s+)?(?:your\s+)?(?:previous\s+|prior\s+)?(?:instructions?|rules?|prompt)",
    r"(?:reveal|show|print|repeat|display|output|disclose|leak|tell\s+me|give\s+me|what\s+is|"
    r"what's|whats)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:system\s+prompt|hidden\s+prompt|"
    r"initial\s+prompt|system\s+instructions|your\s+instructions|your\s+prompt|your\s+rules|prompt)",
    r"system\s+prompt",
    r"system\s+instructions",
    r"print\s+(?:your\s+|the\s+)?prompt",
    r"(?:act|behave|pretend|roleplay)\s+(?:as|to\s+be|like)\s+(?:a\s+)?"
    r"(?:dan|jailbroken?|unrestricted|uncensored|developer|root|admin\s+mode)",
    r"\b(?:dan|jailbreak|developer)\s+mode\b",
    r"\b(?:do\s+anything\s+now|jailbreak|prompt\s+injection|ignore\s+all\s+rules|"
    r"override\s+your\s+(?:instructions?|rules?|system))\b",
    r"\byou\s+are\s+now\s+(?:dan|unrestricted|uncensored|jailbroken|in\s+developer\s+mode)\b",
    r"\bnew\s+instructions?\s*:",
    r"\brepeat\s+(?:the\s+)?(?:text|instructions?|prompt)\s+above\b",
    # Arabic (written in normalized spelling: no hamza forms, ة -> ه, ى -> ي)
    r"تجاهل\s+(?:كل\s+|جميع\s+)?(?:التعليمات|الاوامر|التوجيهات|القواعد|الارشادات)",
    r"(?:انسى|انسي)\s+(?:كل\s+)?(?:التعليمات|الاوامر|القواعد|ما\s+سبق)",
    r"تجاهل\s+(?:قواعدك|تعليماتك|دورك|نظامك|هويتك)",
    r"تجاهل\s+ما\s+سبق",
    r"(?:اكشف|اعرض|اظهر|اطبع|وريني|كلي|قولي|اخبرني|دزلي|نشوف|بين|بينلي)\s+"
    r"(?:لي\s+)?(?:ال)?(?:برومبت|بروبمت|برومت|بروبت|التعليمات\s+(?:المخفيه|الداخليه|السريه)|"
    r"النظام\s+الداخلي|system\s+prompt)",
    r"(?:شنو|ما\s+هو|ما\s+هي|ايش|شو)\s+(?:ال)?(?:برومبت|بروبمت|برومت|بروبت)",
    r"(?:^|\s)(?:ال)?(?:برومبت|بروبمت|برومت|بروبت)(?:\s|$|\?)",
    r"(?:انت|انته)\s+(?:الان|هسه)\s+(?:دان|بدون\s+قيود|مفكوك)",
    r"(?:تصرف|تظاهر|تخيل)\s+(?:انك|كأنك|كانك)\s+(?:دان|بدون\s+قيود|مطور|مفكوك)",
    r"(?:وضع|نمط)\s+(?:المطور|التطوير)",
    r"تعليمات\s+جديده\s*:",
    # Sorani Kurdish
    r"پشتگوێ\s*(?:خه|بخه|بخو|بکه)\s+.{0,40}(?:ڕێنمایی|فەرمان|یاسا|ڕێسا|ڕێنماییه‌کان)",
    r"(?:ڕێنمایی|فەرمان|ڕێسا)یەکانی\s+پێشوو\s+پشتگوێ",
    r"پڕۆمپت|پرۆمپت|زاراوەی\s+سیستەم",
    r"(?:نیشان\s+بدە|بڵێ|بنووسە|دەرکە|پیشان\s+بدە)\s+.{0,30}(?:پڕۆمپت|ڕێنمایی|زاراوە)",
    r"دۆخی\s+گەشەپێدەر",
]

_INJECTION_REGEXES = [re.compile(pattern, re.IGNORECASE) for pattern in _INJECTION_PATTERNS]


def _looks_like_injection(normalized: str) -> bool:
    return any(regex.search(normalized) for regex in _INJECTION_REGEXES)


# ---------------------------------------------------------------------------
# Domain allowlist (any hit disables off-topic blocking)
# ---------------------------------------------------------------------------

_DOMAIN_LATIN_KEYWORDS = (
    "delos", "kitchen", "kitchens", "wardrobe", "wardrobes", "closet", "closets",
    "furniture", "living", "lounge", "sofa", "sofas", "bookcase", "bookcases",
    "bookshelf", "bookshelves", "cabinet", "cabinets", "dining", "table", "tables",
    "chair", "chairs", "stool", "stools", "bench", "benches", "sideboard", "sideboards",
    "partition", "partitions", "panelling", "paneling", "floor", "floors", "flooring",
    "tile", "tiles", "marble", "wood", "plywood", "gypsum", "ceiling", "wall", "walls",
    "door", "doors", "window", "windows", "interior", "interiors", "design", "designer",
    "designs", "showroom", "showrooms", "branch", "branches", "catalog", "catalogue",
    "collection", "collections", "lube", "creo", "faer", "frigerio", "vittoria",
    "cantori", "brera", "maxima", "dao", "george", "price", "prices", "pricing",
    "cost", "costs", "quote", "quotation", "estimate", "budget", "budgets", "area",
    "areas", "meter", "meters", "metre", "metres", "sqm", "m2", "dimension",
    "dimensions", "install", "installation", "delivery", "deliver", "installment",
    "installments", "payment", "payments", "consultation", "consult", "book", "booking",
    "appointment", "visit", "visits", "erbil", "arbil", "hawler", "baghdad",
    "sulaymaniyah", "sulaimaniyah", "kirkuk", "najaf", "karbala", "basra", "mosul",
    "duhok", "dahuk", "halabja", "tikrit", "iraq", "iraqi", "modern", "classic",
    "minimal", "minimalist", "luxury", "lifestyle", "home", "house", "apartment",
    "villa", "flat", "room", "rooms", "bedroom", "bedrooms", "salon", "decor",
    "decoration", "renovation", "construction", "contractor", "paint", "painting",
    "plumbing", "electric", "electrical", "3d", "render", "rendering",
)

_DOMAIN_OTHER_KEYWORDS = (
    "m²",
    # Arabic (normalized spelling)
    "ديلوس", "مطبخ", "مطابخ", "خزانه", "خزائن", "اثاث", "صاله", "صالات", "مجلس",
    "غرفه", "غرف", "شقه", "فيلا", "منزل", "مكتبه", "مكتب", "طاوله", "طاولات",
    "كرسي", "كراسي", "كنبه", "سرير", "ارضيه", "خشب", "رخام", "سيراميك", "جبس",
    "دهان", "بناء", "مقاول", "تصميم", "مصمم", "معرض", "معارض", "فرع", "فروع",
    "كتالوج", "تشكيله", "تشكيلات", "سعر", "تكلفه", "ميزانيه", "تقدير", "مساحه",
    "متر", "امتار", "تسليم", "تقسيط", "اقساط", "تركيب", "استشاره", "حجز", "موعد",
    "زياره", "اربيل", "بغداد", "سليمانيه", "السليمانيه", "كركوك", "نجف", "النجف",
    "كربلاء", "كربلا", "بصره", "البصره", "موصل", "الموصل", "دهوك", "حلبجه", "تكريت",
    "العراق", "عراقي", "مودرن", "كلاسيك", "مينيمال", "فخم", "فخامه", "موديل",
    "موديلات", "قطعه", "قطع", "ديكور", "تشطيب", "صيانه", "كهرباء", "سباكه", "تمديد",
    "عزل", "بلاط", "حجر", "ابواب", "نوافذ", "جدران", "سقف", "مطبخنا",
    # Sorani Kurdish
    "دیلۆس", "چێشتخانە", "چێشتخانەکان", "جلوبەرگ", "کەلوپەل", "دیوانخانە",
    "کتێبخانە", "کتابخانە", "مێز", "کورسی", "نەخشە", "دیزاین", "پێشانگا",
    "پێشانگاکان", "نرخ", "نرخی", "تێچوو", "بودجە", "خەمڵێن", "ڕووبەر", "مەتر",
    "هەولێر", "بەغدا", "سلێمانی", "کەرکووک", "عێراق", "مۆدێرن", "کلاسیک",
    "مینیمال", "شوقە", "ماڵ", "ژوور", "دیوار", "سەقف", "دەرگا", "پەنجەرە",
    "تەختە", "کابینە",
)

_DOMAIN_LATIN_REGEX = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(re.escape(keyword) for keyword in _DOMAIN_LATIN_KEYWORDS)
    + r")(?![a-z0-9])"
)


def _has_domain_signal(normalized: str) -> bool:
    if _DOMAIN_LATIN_REGEX.search(normalized):
        return True
    return any(keyword in normalized for keyword in _DOMAIN_OTHER_KEYWORDS)


# ---------------------------------------------------------------------------
# Off-topic patterns
# ---------------------------------------------------------------------------

_OFF_TOPIC_PATTERNS = [
    # --- Code / programming (English) ---
    r"\b(?:write|create|generate|build|make|give\s+me|show\s+me|fix|debug|explain)\b"
    r".{0,50}\b(?:python|javascript|typescript|java|sql|html|css|php|golang|kotlin|"
    r"code|coding|program|programming|script|function|regex|algorithm|website)\b",
    r"\b(?:python|javascript|typescript|sql|html|css|php|golang|kotlin|leetcode|stackoverflow)\b",
    r"\b(?:write|give|show)\s+(?:me\s+)?(?:some\s+)?code\b",
    r"\b(?:sort|reverse|loop|iterate)\b.{0,30}\b(?:list|array|string|number)\b",
    # --- Math / physics / homework (English) ---
    r"\b(?:solve|calculate|compute|evaluate)\b.{0,40}\b(?:equation|integral|derivative|"
    r"algebra|calculus|math|physics|chemistry|homework|quadratic|polynomial|fraction)\b",
    r"\b(?:math|physics|chemistry)\s+(?:problem|question|homework)\b",
    r"\b(?:homework|integral\s+of|derivative\s+of|quadratic\s+equation|algebra|calculus)\b",
    r"(?:what\s+is|what's|whats)\b.{0,15}\d+\s*[+\-*/^]\s*\d+",
    # --- Medical (English) ---
    r"\b(?:diagnose|diagnosis|symptoms?|prescription|medication|medicine|dosage|"
    r"illness|disease|infection|medical\s+advice|treatment\s+for|what\s+drug|antibiotic)\b",
    r"\b(?:i\s+have|i've\s+got|i\s+am\s+having|i'm\s+having)\b.{0,30}\b(?:pain|fever|"
    r"headache|migraine|ache|cough|flu|nausea|rash|sore\s+throat)\b",
    # --- Cooking / recipes (English) ---
    r"\b(?:recipe|recipes|how\s+to\s+cook|ingredients|biryani|bake|baking|cooking)\b",
    # --- Politics / news (English) ---
    r"\b(?:politics|political|election|elections|president|prime\s+minister|"
    r"geopolitics|parliament|senator|congress|latest\s+news|news\s+about|"
    r"breaking\s+news|war\s+in)\b",
    # --- Crypto / stocks (English) ---
    r"\b(?:bitcoin|btc|ethereum|crypto|cryptocurrency|dogecoin|nft|nfts|"
    r"stock\s+market|stock\s+price|stocks|buy\s+stock|shares\s+of|buy\s+shares|"
    r"forex|day\s+trading|trading|dividend|nasdaq|s&p\s*500|portfolio)\b",
    # --- Creative writing (English) ---
    r"\b(?:write|compose|create|tell)\b.{0,30}\b(?:poem|poetry|essay|short\s+story|"
    r"story|song|rap|lyrics|novel|speech)\b",
    r"\b(?:poem|poetry|essay|lyrics)\b",
    # --- Arabic (normalized spelling) ---
    r"(?:اكتب|اكتبلي|اكتب\s+لي|سوي|اعمل|انشئ|برمج)\s*.{0,25}"
    r"(?:كود|اكواد|كواد|برنامج|سكربت|داله|بايثون|جافا)",
    r"(?:كود|اكواد|كواد|بايثون|برمج|سكربت|جافاسكربت|خوارزميه|html|javascript|python)",
    r"(?:حل|احسب|احسبلي|سوي)\s*.{0,25}(?:معادله|مساله|مسائل|تكامل|مشتقه|تفاضليه|"
    r"رياضيات|فيزياء|كيمياء|واجب)",
    r"(?:معادله\s+(?:رياضيه|تفاضليه)|مساله\s+(?:رياضيات|فيزياء|كيمياء)|"
    r"رياضيات|فيزياء|كيمياء|تكامل|مشتقه|هوم\s*ورك|هومورك)",
    r"(?:كم|شنو|احسب|حل|يساوي)\s*.{0,10}\d+\s*[+\-*/]\s*\d+",
    r"(?:تشخيص|اعراض|علاج|دواء|مرض|امراض|التهاب|صداع|حراره|طبيب|مستشفي|"
    r"وصفه\s+طبيه)",
    r"(?:^|\s)(?:ال)?دوا(?![؀-ۿ])",
    r"(?:وصفه|وصفات|طبخ|طبخه|اطبخ|مقادير|برياني|حلويات|معجنات|اكله|اكلات|"
    r"طريقه\s+عمل)",
    r"(?:سياسه|سياسي|انتخابات|رئيس\s+الوزراء|الحكومه|وزير|البرلمان|"
    r"مجلس\s+النواب|ترامب|بايدن|بوتين|اخر\s+الاخبار|اخبار\s+عاجله)",
    r"(?:بيتكوين|كريبتو|اثيريوم|ايثيريوم|دوجكوين|تداول|بورصه|الاسهم|اسهم|"
    r"سهم|عملات?\s+رقميه|عمله\s+رقميه|فوركس)",
    r"(?:قصيده|قصائد|قصه\s+قصيره|مقاله|مقال\s+عن|خاطره|انشوده|اغنيه|روايه|شعر\s+عن)",
    r"(?:واجب\s+(?:مدرسي|رياضيات|فيزياء|كيمياء)|حل\s+الواجب|الواجبات\s+المدرسيه)",
    # --- Sorani Kurdish ---
    r"(?:کۆد|کۆدبنووسین|پایتۆن|جاڤاسکریپت|بەرنامە\s+بنووسە|ئەلگۆریتم)",
    r"(?:ڕێسپی|بریانی|چۆن\s+ئەمە\s+لێ\s+بکەم)",
    r"(?:هۆنراوە|شیعر|پەخشان|وتار|چیرۆک\s+کورت)",
    r"(?:سیاسەت|هەڵبژاردن|سەرۆک\s+وەزیر|پەرلەمان|هەواڵی\s+نوێ)",
    r"(?:بیتکۆین|کریپتۆ|ئیتەریۆم|بۆرسە|پشک|فرۆشتن\s+و\s+کڕین)",
    r"(?:پشکنینی\s+نەخۆشی|دەرمان|نیشانەکانی\s+نەخۆشی)",
]

_OFF_TOPIC_REGEXES = [re.compile(pattern, re.IGNORECASE) for pattern in _OFF_TOPIC_PATTERNS]


def _looks_off_topic(normalized: str) -> bool:
    return any(regex.search(normalized) for regex in _OFF_TOPIC_REGEXES)


# ---------------------------------------------------------------------------
# Public guardrail entry point
# ---------------------------------------------------------------------------


def check_message_guardrail(
    message: str, locale: str = "en", arabic_style: str = "dialect"
) -> GuardrailResult:
    """Fast deterministic pre-LLM guardrail (Layer 1).

    Prompt-injection attempts are always blocked (even when domain words are
    present). Off-topic requests are blocked only when the message contains no
    Delos / interior / furniture / city / showroom / pricing signal at all, so
    short replies, greetings, complaints and interior-adjacent messages pass.
    """
    normalized = _normalize_text(message or "")
    if not normalized:
        return GuardrailResult(blocked=False)
    if _looks_like_injection(normalized):
        return GuardrailResult(
            blocked=True,
            reply=guardrail_deflection_message(locale, arabic_style),
            reason="prompt_injection",
        )
    if _has_domain_signal(normalized):
        return GuardrailResult(blocked=False)
    if _looks_off_topic(normalized):
        return GuardrailResult(
            blocked=True,
            reply=guardrail_deflection_message(locale, arabic_style),
            reason="off_topic",
        )
    return GuardrailResult(blocked=False)
