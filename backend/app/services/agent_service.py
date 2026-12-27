"""Pluggable agent layer for the Delos AI Design Concierge.

Two backends implement ``BaseAgentService``:

* ``LangGraphAgentService`` (Phase 2, ``backend/app/agent/``) — the real
  LangGraph/LLM agent with tool calling, English-canonical RAG, lead
  scoring/labeling and admin notifications. Selected when ``AGENT_MODE=llm``.
* ``MockAgentService`` — a deterministic, multilingual (EN / AR-Iraqi /
  KU-Sorani) keyword/intent engine used when ``AGENT_MODE=mock`` or when no
  LLM credentials are configured, keeping the demo fully offline-capable.

The single swap point is ``get_agent_service()``. API routes, card schemas and
the frontend remain unchanged regardless of which backend is active.
"""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from typing import Optional

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import CatalogItem, Lead, Showroom
from ..repositories import (
    ReadOnlyCatalogRepo,
    ReadOnlyShowroomRepo,
    ScopedConversationRepo,
    ScopedLeadRepo,
    ScopedSessionRepo,
)
from ..schemas import (
    AgentCard,
    AgentResponse,
    CatalogCard,
    CatalogItemOut,
    LeadOut,
    ShowroomCard,
    ShowroomOut,
)
from ..agent.guardrails import check_message_guardrail, session_limit_reached_message
from ..agent.lead_capture import detect_buying_signals, has_contact_decline
from .estimate_service import is_per_unit
from .reply_style import get_arabic_reply_style

logger = logging.getLogger(__name__)

Lang = str  # "en" | "ar" | "ku"


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

class BaseAgentService(ABC):
    """Contract every concierge backend must implement (mock or real LLM)."""

    @abstractmethod
    async def process_message(
        self,
        session_id: str,
        message: str,
        locale: str | None = None,
        channel: str = "web",
    ) -> AgentResponse:
        """Handle one user turn: persist side effects, return reply + rich cards.

        ``locale`` is the active UI language (en | ar | ku) used as a tie-breaker
        on short/ambiguous inputs; ``channel`` is the origin (web, whatsapp, ...).
        """


def get_agent_service(db: Session, language: Lang = "en") -> BaseAgentService:
    """Single swap point between the real LangGraph agent and the mock fallback."""
    settings = get_settings()
    if settings.agent_mode == "mock":
        return MockAgentService(db=db, language=language)
    if not settings.llm_configured:
        logger.warning(
            "AGENT_MODE=llm but no LLM_API_KEY / LLM_BASE_URL is configured; "
            "falling back to MockAgentService"
        )
        return MockAgentService(db=db, language=language)
    try:
        from ..agent.service import LangGraphAgentService

        return LangGraphAgentService(db=db, language=language, settings=settings)
    except Exception:  # noqa: BLE001 - keep the demo resilient
        logger.exception("Failed to initialise LangGraphAgentService; falling back to mock")
        return MockAgentService(db=db, language=language)


# ---------------------------------------------------------------------------
# Language tables
# ---------------------------------------------------------------------------

SPACE_LABELS: dict[str, dict[str, str]] = {
    "Kitchen": {"en": "kitchen", "ar": "مطبخ", "ku": "چێشتخانە"},
    "Wardrobe": {"en": "wardrobe", "ar": "خزائن", "ku": "جلوبەرگ"},
    "Living": {"en": "living room", "ar": "صالة", "ku": "دیوانخانە"},
    "Bedroom": {"en": "bedroom", "ar": "غرفة نوم", "ku": "ژووری نووستن"},
    "Flooring": {"en": "flooring", "ar": "أرضيات", "ku": "زەوی"},
    "Outdoor": {"en": "outdoor", "ar": "خارجي", "ku": "دەرەوە"},
}

STYLE_LABELS: dict[str, dict[str, str]] = {
    "Modern": {"en": "Modern", "ar": "مودرن", "ku": "مۆدێرن"},
    "Classic": {"en": "Classic", "ar": "كلاسيك", "ku": "کلاسیک"},
    "Minimal": {"en": "Minimal", "ar": "مينيمال", "ku": "مینیمال"},
}

CITY_LABELS: dict[str, dict[str, str]] = {
    "Erbil": {"en": "Erbil", "ar": "أربيل", "ku": "هەولێر"},
    "Baghdad": {"en": "Baghdad", "ar": "بغداد", "ku": "بەغدا"},
    "Sulaymaniyah": {"en": "Sulaymaniyah", "ar": "السليمانية", "ku": "سلێمانی"},
    "Kirkuk": {"en": "Kirkuk", "ar": "كركوك", "ku": "کەرکووک"},
}

HERITAGE_KEYS = {
    "LUBE": "heritage_lube",
    "CREO": "heritage_creo",
    "FAER Ambienti": "heritage_faer",
    "Frigerio": "heritage_frigerio",
    "Vittoria Frigerio": "heritage_vittoria",
    "CANTORI": "heritage_cantori",
    "SKEMA": "heritage_skema",
}

FEATURED_BONUS = {"Brera": 0.5, "Maxima": 0.45, "Dao Soft": 0.4, "George": 0.35}

STRINGS: dict[str, dict[str, str]] = {
    "greeting": {
        "en": "Welcome to Delos International — Italian luxury, composed for your home. I can help you explore our Italian collections, estimate your investment, find your nearest showroom, or arrange a consultation with our designers. Where shall we begin?",
        "ar": "هلا بيك في ديلوس إنترناشونال — فخامة إيطالية تناسب بيتك. أقدر أساعدك تستكشف تشكيلاتنا الإيطالية، تحسب تقدير التكلفة، تلاقي أقرب معرض إلك، أو تحجز استشارة مع مصممينا. من وين نبدأ؟",
        "ku": "بەخێربێیت بۆ دیلۆس ئینتەرناشناڵ — لوکسی ئیتاڵی بۆ ماڵەکەت. دەتوانم یارمەتیت بدەم کۆلێکشنە ئیتاڵییەکان ببینیت، تێچووەکەت خەمڵێنی، نزیکترین پێشانگا بدۆزیتەوە، یان ڕاوێژکاری لەگەڵ دیزاینەرەکانمان حجز بکەیت. لە کوێوە دەست پێبکەین؟",
    },
    "thanks": {
        "en": "With pleasure. Whenever you are ready, I am here for your kitchen, wardrobe or living room — or to book your consultation.",
        "ar": "العفو، هذا واجبنا. بأي وقت تحب آني جاهز — سواء لمطبخك أو خزائنك أو صالتك، أو لحجز استشارتك.",
        "ku": "بە دڵخۆشی. هەر کاتێک ئامادە بوویت ئێمە ئامادەین — بۆ چێشتخانە، جلوبەرگ یان دیوانخانەکەت، یان بۆ حجزکردنی ڕاوێژکاری.",
    },
    "help": {
        "en": "I am the Delos design concierge. Try saying: “Show me LUBE kitchens”, “Estimate my kitchen — 24 m², modern”, “Nearest showroom in Erbil”, or “Book a consultation with a designer”.",
        "ar": "آني مساعد التصميم في ديلوس. جرب تقلي: «وريني مطابخ LUBE»، «احسبلي مطبخي — 24 متر، مودرن»، «أقرب معرض بأربيل»، أو «احجز استشارة مع مصمم».",
        "ku": "من ڕاوێژکاری دیزاینی دیلۆسم. بۆ نموونە پێم بڵێ: «چێشتخانەکانی LUBE نیشان بدە»، «چێشتخانەکەم خەمڵێنە — 24 م²، مۆدێرن»، «نزیکترین پێشانگا لە هەولێر»، یان «ڕاوێژکاری لەگەڵ دیزاینەر حجز بکە».",
    },
    "fallback": {
        "en": "I would love to help with that. I am at my best when we talk about your space: ask about our Italian collections, request a price estimate, find your nearest showroom, or book a consultation with a Delos designer.",
        "ar": "خوشم يساعدك بهذا. أحسن شي احجيلي عن مساحتك: اسألني عن تشكيلاتنا الإيطالية، اطلب تقدير للسعر، دور على أقرب معرض، أو احجز استشارة مع مصمم ديلوس.",
        "ku": "خۆشحاڵ دەبم یارمەتیت بدەم. باشترین شت باسی بۆشاییەکەت بکە: پرسیار لە کۆلێکشنە ئیتاڵییەکان بکە، خەمڵاندنی نرخ بخوازە، نزیکترین پێشانگا بدۆزەرەوە، یان ڕاوێژکاری لەگەڵ دیزاینەری دیلۆس حجز بکە.",
    },
    "showroom_ask_city": {
        "en": "Of course — which city are you in? We have showrooms in Erbil, Baghdad, Sulaymaniyah and Kirkuk.",
        "ar": "حاضر — بأي مدينة انت بيها؟ عدنا معارض بأربيل، بغداد، السليمانية وكركوك.",
        "ku": "بێگومان — لە کام شارۆچکەیت؟ پێشانگامان هەیە لە هەولێر، بەغدا، سلێمانی و کەرکووک.",
    },
    "showroom_found": {
        "en": "Our {city} showroom is at {address} — open {hours}. You are welcome any time; our team can walk you through materials and full-size displays.",
        "ar": "معرضنا ب{city} عنوانه {address} — الدوام {hours}. حياك الله بأي وقت؛ فريقنا يراويك الخامات والمعروضات الحقيقية.",
        "ku": "پێشانگاکەمان لە {city} لە {address} ـە — کاتژمێری کار {hours}. بەخێربێیت هەر کاتێک؛ تیمەکەمان شێوە و نموونە ڕاستەقینەکانت نیشان دەدات.",
    },
    "catalog_general": {
        "en": "Here are {n} Italian pieces from the Delos collections I would shortlist for your space:",
        "ar": "هذي {n} قطع إيطالية من تشكيلات ديلوس ترشحها مصممينا لمساحتك:",
        "ku": "ئەمە {n} پارچەی ئیتاڵی لە کۆلێکشنەکانی دیلۆس کە دیزاینەرەکانمان بۆ بۆشاییەکەت هەڵدەبژێرن:",
    },
    "catalog_brand": {
        "en": "{heritage} Here are {n} pieces I would shortlist for you:",
        "ar": "{heritage} هذي {n} قطع ترشحها مصممينا إلك:",
        "ku": "{heritage} ئەمە {n} پارچە کە بۆت هەڵدەبژێرن:",
    },
    "catalog_ask_style": {
        "en": "Which style do you prefer: Modern, Classic, or Minimal?",
        "ar": "أي ستايل تفضل: مودرن، كلاسيك لو مينيمال؟",
        "ku": "کام شێواز پێت خۆشە: مۆدێرن، کلاسیک یان مینیمال؟",
    },
    "catalog_ask_style_kitchen": {
        "en": "Our kitchens come in Modern, Classic, and Borgo Antico styles. Which style do you prefer?",
        "ar": "عدنا مطابخ بستايلات مودرن، كلاسيك وبورغو أنتيكو. أي ستايل تفضل؟",
        "ku": "چێشتخانەکانمان بە شێوازی مۆدێرن، کلاسیک و بورگۆ ئانتیکۆ هەیە. کام شێواز پێت خۆشە؟",
    },
    "heritage_lube": {
        "en": "LUBE has crafted kitchens in Treia, Italy since 1967.",
        "ar": "لوبي تصنع المطابخ في تريا الإيطالية منذ 1967.",
        "ku": "LUBE لە ساڵی 1967ـەوە لە تریای ئیتاڵیا چێشتخانە دروست دەکات.",
    },
    "heritage_creo": {
        "en": "CREO is the modern kitchen house of Gruppo LUBE.",
        "ar": "كريو هي بيت المطابخ العصرية التابع لمجموعة LUBE.",
        "ku": "CREO ماڵی چێشتخانە مۆدێرنەکانی گروپی LUBE یە.",
    },
    "heritage_faer": {
        "en": "FAER Ambienti are Gruppo LUBE's bedroom and wardrobe specialists.",
        "ar": "فاير أمبينتي هم خبراء غرف النوم والخزائن في مجموعة LUBE.",
        "ku": "FAER Ambienti پسپۆڕی ژووری نوستن و جلوبەرگن لە گروپی LUBE.",
    },
    "heritage_frigerio": {
        "en": "Frigerio has been crafting furniture in Brianza since 1938.",
        "ar": "فريجيريو تصنع الأثاث في بريانزا منذ 1938.",
        "ku": "Frigerio لە ساڵی 1938ـەوە لە براینزا کەلوپەل دروست دەکات.",
    },
    "heritage_vittoria": {
        "en": "Vittoria Frigerio is the contemporary luxury line of Frigerio.",
        "ar": "فيتوريا فريجيريو هي الخط الفاخر العصري لدار فريجيريو.",
        "ku": "Vittoria Frigerio هێڵی لوکسی هاوچەرخی Frigerio یە.",
    },
    "heritage_cantori": {
        "en": "CANTORI pieces are handcrafted as works of art in Camerano since 1976.",
        "ar": "قطع كانتوري تُصنع كأعمال فنية في كاميرانو منذ 1976.",
        "ku": "پارچەکانی CANTORI وەک کاری هونەری لە کامێرانۆ لە ساڵی 1976ـەوە دروست دەکرێن.",
    },
    "heritage_skema": {
        "en": "SKEMA has crafted premium Italian flooring and surfaces since 1992.",
        "ar": "سكيما تصنع أرضيات وأسطح إيطالية فاخرة منذ 1992.",
        "ku": "SKEMA لە ساڵی 1992ـەوە زەوی و ڕووی ئیتاڵی پریمیۆم دروست دەکات.",
    },
    "quote_required": {
        "en": "Delos does not publish list prices online — {brand} {name} ({category}, {style}) is quoted individually after a site survey and 3D design session. Our showroom team can prepare a tailored, no-obligation quote for you.",
        "ar": "ديلوس ما تنشر أسعار القائمة أونلاين — {brand} {name} ({category}، {style}) يُسعّر بشكل خاص بعد الكشف بالموقع وجلسة تصميم ثلاثية الأبعاد. فريق المعرض يقدر يجهزلك عرض سعر مخصص بدون التزام.",
        "ku": "دیلۆس نرخی لیستی لەسەر ئینتەرنێت بڵاو ناکاتەوە — {brand} {name} ({category}، {style}) بە شێوەیەکی تایبەت دوای سەردانی شوێن و دانیشتنی دیزاینی 3D نرخ دەگیرێت. تیمی پێشانگا دەتوانێت نرخێکی تایبەت بۆت ئامادە بکات.",
    },
    "quote_ask_area": {
        "en": " Sharing the approximate area in m² helps our team prepare your quote.",
        "ar": " ذكر المساحة التقريبية بالمتر المربع يساعد فريقنا يجهز عرض السعر.",
        "ku": " گوتمانی ڕووبەری نزیکەیی بە م² یارمەتی تیمەکەمان دەدات بۆ ئامادەکردنی نرخ.",
    },
    "estimate_next_with_city": {
        "en": " Our {city} showroom team can refine this for you with a precise 3D plan.",
        "ar": " فريق معرض {city} جاهز يضبطلك التقدير بخطة 3D دقيقة.",
        "ku": " تیمی پێشانگای {city} دەتوانێت بە پلانێکی وردی 3D ئەمە بۆت وردتر بکاتەوە.",
    },
    "estimate_next_generic": {
        "en": " Shall I connect you with your nearest Delos showroom for a precise 3D plan?",
        "ar": " تحب أوصلك بأقرب معرض إلك لخطة 3D دقيقة؟",
        "ku": " بیانەوێت پەیوەندیت بە نزیکترین پێشانگای دیلۆسەوە بکەم بۆ پلانێکی وردی 3D؟",
    },
    "lead_ask_name": {
        "en": "It would be my pleasure to arrange a private consultation with a Delos designer. What is your name?",
        "ar": "يشرفني أرتبلك استشارة خاصة مع مصمم من ديلوس. شنو اسمك؟",
        "ku": "بە دڵخۆشی ڕاوێژکارییەکی تایبەت لەگەڵ دیزاینەرێکی دیلۆس ڕێک دەخەم. ناوت چییە؟",
    },
    "lead_ask_phone": {
        "en": "Thank you, {name}. What is the best phone number (with WhatsApp) for our team to reach you?",
        "ar": "شكراً {name}. شنو أحسن رقم هاتف (عليه واتساب) حتى يتواصلون وياك؟",
        "ku": "سوپاس {name}. باشترین ژمارەی تەلەفۆن (لەگەڵ WhatsApp) چییە بۆ ئەوەی تیمەکەمان پەیوەندیت پێوە بکات؟",
    },
    "lead_confirmed": {
        "en": "Thank you, {name} — your consultation request is registered with our design team{where}. A design consultant will contact you within 24 hours. You can also reach the showroom instantly on WhatsApp below.",
        "ar": "شكراً {name} — طلب الاستشارة مالك انسجل عند فريق ديلوس{where}. راح يتواصل وياك مستشار تصميم خلال 24 ساعة. وتكدر تراسل المعرض مباشرة على الواتساب من البطاقة تحت.",
        "ku": "سوپاس {name} — داواکاری ڕاوێژکارییەکەت لای تیمی دیلۆس{where} تۆمارکرا. ڕاوێژکارێکی دیزاین لە ماوەی 24 کاتژمێردا پەیوەندیت پێوە دەکات. هەروەها دەتوانیت دەستبەجێ لە WhatsApp پەیوەندی بکەیت.",
    },
    "lead_ask_city_suffix": {
        "en": " One more thing — which city are you in, so we direct you to the nearest showroom?",
        "ar": " وبس سؤال — بأي مدينة انت حتى نوجهك لأقرب معرض؟",
        "ku": " تەنها پرسیارێک — لە کام شار بیت تا ڕێنماییت بۆ نزیکترین پێشانگا بکەین؟",
    },
    "contact_ask": {
        "en": "If you'd like a tailored quote and 3D design for your project, share your name and WhatsApp number and our showroom team will follow up with you.",
        "ar": "إذا تحب نجهزلك عرض سعر وتصميم 3D لمشروعك، اكتب اسمك ورقم الواتساب وفريق المعرض يتواصل وياك.",
        "ku": "ئەگەر دەتەوێت نرخێکی تایبەت و دیزاینی 3D بۆ پڕۆژەکەت ئامادە بکەین، ناوت و ژمارەی واتساپ بنووسە تا تیمی پێشانگامان پەیوەندیت پێوە بکات.",
    },
    "contact_ask_name": {
        "en": "What name should our showroom team use when they follow up with you?",
        "ar": "شنو الاسم اللي نستخدمه لما يتواصل وياك فريق المعرض؟",
        "ku": "چ ناوێک بەکاربێنین کاتێک تیمی پێشانگا پەیوەندیت پێوە دەکات؟",
    },
}


# ---------------------------------------------------------------------------
# Keyword dictionaries (EN + Iraqi Arabic + Sorani Kurdish)
# ---------------------------------------------------------------------------

CITY_KEYWORDS: dict[str, list[str]] = {
    "Erbil": [
        "erbil", "arbil", "hawler", "اربيل", "أربيل", "اربل", "هەولێر", "هولێر",
        "duhok", "dahuk", "dohuk", "دهوك", "دهۆک",
        "nineveh", "ninawa", "mosul", "الموصل", "موصل", "نينوى",
    ],
    "Baghdad": [
        "baghdad", "بغداد", "بەغدا", "بغدا",
        "najaf", "al-najaf", "an-najaf", "النجف", "نجف",
        "karbala", "كربلاء", "كربلا",
        "basra", "basrah", "البصرة", "بصرة",
        "babil", "babylon", "babel", "بابل", "hilla", "الحلة",
        "wasit", "واسط", "kut", "الكوت",
        "diwaniyah", "diwaniya", "al-diwaniyah", "qadisiyyah", "الديوانية", "القادسية",
        "dhi qar", "dhi-qar", "thi qar", "ذي قار", "nasiriyah", "nasiriya", "الناصرية",
        "maysan", "misan", "ميسان", "amarah", "amara", "العمارة",
        "muthanna", "al-muthanna", "المثنى", "samawah", "samawa", "السماوة",
        "anbar", "al-anbar", "الانبار", "أنبار", "ramadi", "الرمادي",
        "fallujah", "falluja", "الفلوجة",
        "diyala", "ديالى", "baqubah", "baquba", "بعقوبة",
    ],
    "Sulaymaniyah": [
        "sulaymaniyah", "sulaimaniyah", "sulaimani", "slemani", "sulaymaniya",
        "سليمانية", "السليمانية", "سلێمانی",
        "halabja", "halabjah", "حلبجة", "هەڵەبجە",
    ],
    "Kirkuk": [
        "kirkuk", "karkuk", "كركوك", "کەرکووک", "کەرکوک",
        "saladin", "salah al-din", "salahuddin", "صلاح الدين",
        "tikrit", "takrit", "تكريت",
    ],
}

STYLE_KEYWORDS: dict[str, list[str]] = {
    "Modern": ["modern", "contemporary", "مودرن", "عصري", "عصریه", "عصريه", "حديث", "مۆدێرن", "هاوچەرخ"],
    "Classic": ["classic", "classical", "traditional", "كلاسيك", "كلاسيكي", "کلاسیک", "کلاسیکی"],
    "Minimal": ["minimal", "minimalist", "minimalism", "مينيمال", "بسيط", "مینیمال", "سادە"],
}

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Kitchen": ["kitchen", "kitchens", "مطبخ", "المطبخ", "مطابخ", "چێشتخانە", "چێشتخانەکان", "چێشتخانەکانی"],
    "Wardrobe": ["wardrobe", "wardrobes", "closet", "closets", "dressing room", "dressing rooms", "walk-in", "خزانة", "الخزانة", "خزائن", "ملابس", "جلوبەرگ", "جلوبەرگەکان"],
    "Living": ["living room", "living rooms", "living", "lounge", "sofa", "sofas", "صالة", "الصالة", "معيشة", "صالات", "مجلس", "ديوانخانة", "دیوانخانە", "دانیشتن", "قەنەفە"],
    "Bedroom": ["bedroom", "bedrooms", "bed", "beds", "night set", "night sets", "غرفة نوم", "غرف نوم", "سرير", "ژووری نووستن", "ژووری خەو"],
    "Flooring": ["flooring", "floor", "floors", "parquet", "أرضيات", "ارضيات", "پارکت", "زەوی"],
    "Outdoor": ["outdoor", "outdoors", "veranda", "terrace", "خارجي", "خارجية", "دەرەوە"],
}

BRAND_KEYWORDS: dict[str, list[str]] = {
    "Vittoria Frigerio": ["vittoria", "فيتوريا", "ڤیتۆریا"],
    "Frigerio": ["frigerio", "فريجيريو", "فریجیریۆ"],
    "CANTORI": ["cantori", "كانتوري", "کانتۆری"],
    "FAER Ambienti": ["faer", "فاير", "فایەر"],
    "SKEMA": ["skema", "سكيما", "سکیما"],
    "CREO": ["creo", "كريو", "كرێۆ", "کرێۆ"],
    "LUBE": ["lube", "لوبي", "لوبێ"],
}

SHOWROOM_KEYWORDS = [
    "showroom", "showrooms", "branch", "branches", "location", "locations",
    "nearest", "where are you", "visit", "address", "directions",
    "معرض", "المعرض", "معارض", "معارضكم", "معرضنا", "فرع", "الفروع", "فروع", "أقرب", "اقرب", "وين موجودين", "عنوان",
    "پێشانگا", "پێشانگاکان", "پێشانگاکەمان", "لق", "نزیکترین", "شوێن", "سەردان",
]
ESTIMATE_KEYWORDS = [
    "estimate", "price", "prices", "pricing", "cost", "costs", "how much", "budget", "quote", "quotation",
    "سعر", "أسعار", "اسعار", "السعر", "كم", "تكلفة", "التكلفة", "بشكد", "شكد", "كم يكلف",
    "نرخ", "نرخی", "نرخەکان", "چەند", "چەندێک", "تێچوو", "خەمڵێن", "خەمڵێنە", "خەمڵاندن", "بودجە",
]
CATALOG_KEYWORDS = [
    "explore", "show", "browse", "catalog", "catalogue", "collection", "collections",
    "models", "model", "furniture", "kitchens", "wardrobes", "sofas", "beds", "flooring",
    "lighting", "mirrors", "tables", "chairs",
    "استكشف", "شوف", "كتالوج", "تشكيلة", "تشكيلات", "موديل", "موديلات", "أثاث", "اثاث",
    "ببینە", "نیشان بدە", "کۆلێکشن", "کۆلێکشنەکان", "مۆدێل", "کەلوپەل",
]
LEAD_KEYWORDS = [
    "book", "booking", "consultation", "consult", "appointment", "contact me", "call me", "reserve",
    "احجز", "حجز", "استشارة", "استشاره", "موعد", "اتصل بي", "كلمني", "تواصل", "راسلني",
    "حجز بکە", "چاوپێکەوتن", "ڕاوێژ", "ڕاوێژکاری", "پەیوەندی", "پەیوەندیم پێوە بکە",
]
GREETING_KEYWORDS = [
    "hi", "hello", "hey", "good morning", "good evening", "good afternoon",
    "مرحبا", "هلا", "أهلا", "اهلا", "السلام عليكم", "صباح", "مساء",
    "سڵاو", "بەخێربێی", "چۆنی", "بەیانی باش", "ئێوارە باش",
]
THANKS_KEYWORDS = ["thanks", "thank you", "thank you very much", "thx", "شكرا", "شكراً", "مشكور", "سوپاس", "زۆر سوپاس"]
HELP_KEYWORDS = [
    "help", "what can you do", "how does this work", "how can you help",
    "مساعدة", "ساعدني", "شلون", "شنو تسوي", "شنو تقدر",
    "یارمەتی", "چۆن کار دەکات",
]

# Raw city/governorate mentions accumulated on the lead (does not change the
# single-showroom resolution in CITY_KEYWORDS above).
CITY_MENTION_KEYWORDS: dict[str, list[str]] = {
    "Erbil": ["erbil", "arbil", "hawler", "اربيل", "أربيل", "اربل", "هەولێر", "هولێر", "اربيل"],
    "Duhok": ["duhok", "dahuk", "dohuk", "دهوك", "دهۆک", "دهۆك"],
    "Mosul": ["mosul", "nineveh", "ninawa", "الموصل", "موصل", "نينوى", "نينوه"],
    "Baghdad": ["baghdad", "بغداد", "بەغدا", "بغدا"],
    "Najaf": ["najaf", "al-najaf", "an-najaf", "النجف", "نجف"],
    "Karbala": ["karbala", "كربلاء", "كربلا"],
    "Basra": ["basra", "basrah", "البصرة", "بصرة"],
    "Babil": ["babil", "babylon", "بابل", "hilla", "الحلة", "حلة"],
    "Wasit": ["wasit", "واسط", "kut", "الكوت"],
    "Diwaniyah": ["diwaniyah", "diwaniya", "الديوانية", "القادسية"],
    "Dhi Qar": ["dhi qar", "dhi-qar", "ذي قار", "nasiriyah", "nasiriya", "الناصرية"],
    "Maysan": ["maysan", "ميسان", "amarah", "amara", "العمارة"],
    "Muthanna": ["muthanna", "المثنى", "samawah", "samawa", "السماوة"],
    "Anbar": ["anbar", "الانبار", "أنبار", "ramadi", "الرمادي", "fallujah", "الفلوجة"],
    "Diyala": ["diyala", "ديالى", "baqubah", "baquba", "بعقوبة"],
    "Sulaymaniyah": [
        "sulaymaniyah", "sulaimaniyah", "sulaimani", "slemani",
        "سليمانية", "السليمانية", "سلێمانی",
    ],
    "Halabja": ["halabja", "halabjah", "حلبجة", "هەڵەبجە"],
    "Kirkuk": ["kirkuk", "karkuk", "كركوك", "کەرکووک", "کەرکوک"],
    "Tikrit": ["tikrit", "takrit", "تكريت"],
}

INTEREST_KEYWORDS: dict[str, list[str]] = {
    "kitchen": ["kitchen", "kitchens", "مطبخ", "المطبخ", "مطابخ", "چێشتخانە", "چێشتخانەکان"],
    "wardrobe": ["wardrobe", "wardrobes", "closet", "closets", "walk-in", "dressing room", "خزائن", "خزانة", "غرف الملابس", "الملابس", "ملابس", "جلوبەرگ", "جلوبەرگەکان"],
    "bookcase": ["bookcase", "bookcases", "bookshelf", "مكتبة", "المكتبة", "کتێبخانە", "کتابخانە"],
    "living_room": ["living room", "living", "lounge", "sofa", "صالة", "الصالة", "دیوانخانە"],
    "dining_table": ["dining table", "dining tables", "table", "tables", "طاولة", "طاولات"],
    "chairs": ["chair", "chairs", "stool", "stools", "كرسي", "كراسي", "کورسی"],
    "flooring": ["flooring", "floor", "floors", "أرضية", "ارضية", "سيراميك"],
    "full_home": ["full home", "whole home", "full house", "full-home", "بيت كامل", "منزل كامل"],
    "sideboard": ["sideboard", "sideboards"],
    "partition": ["partition", "partitions"],
    "panelling": ["panelling", "paneling"],
    "bench": ["bench", "benches"],
    "bedroom": ["bedroom", "bedrooms", "سرير", "غرفة نوم"],
}


# ---------------------------------------------------------------------------
# Text parsing helpers
# ---------------------------------------------------------------------------

_DIGIT_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_WORD_CHARS = r"a-z0-9؀-ۿ"

_AREA_UNIT_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:m\s*2|m²|sqm|sq\.?\s*m|square\s*met(?:er|re)s?|met(?:er|re)s?|متر|مترا|امتار|أمتار|م²|م2|مەتر)",
    re.IGNORECASE,
)
_BARE_NUMBER_RE = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)(?![\d.])")
_PHONE_RE = re.compile(r"(?<!\d)(?:(?:\+|00)?964|0)?[\s-]?7(?:[\s-]?\d){9}(?!\d)")

_EN_NAME_RE = re.compile(
    r"\b(?:my name is|name is|i am|i['’]m|call me|this is)\s+([A-Za-z][A-Za-z' -]{1,32})",
    re.IGNORECASE,
)
_AR_NAME_RE = re.compile(r"(?:اسمي|انا|اني|أنا|أني)\s+([؀-ۿ]+(?:\s+[؀-ۿ]+){0,3})")
_KU_NAME_RE = re.compile(r"(?:ناومم|ناوم)\s+([؀-ۿ]+(?:\s+[؀-ۿ]+){0,3})")

_EN_NAME_STOP = {
    "looking", "interested", "searching", "planning", "trying", "here", "from", "a", "an", "the",
    "not", "just", "ready", "wondering", "want", "need", "would", "have", "can", "will", "am",
    "is", "are", "my", "your", "sorry", "still", "at", "on", "to", "by", "via", "please",
    "number", "phone", "mobile", "whatsapp",
}
_NAME_STOP_ANY = {
    "from", "in", "and", "at", "with", "who", "for", "looking", "interested", "ready", "here",
    "من", "في", "و", "اريد", "أريد", "ابي", "أبي", "محتاج", "ابحث", "أبحث", "عن", "هنا", "اللي",
    "لە", "بۆ", "دەمەوێت", "دەمەوێ", "ئێمە", "لای",
}
# Short acknowledgements that must never be mistaken for a customer name.
_NAME_REPLY_STOP = {
    "ok", "okay", "yes", "no", "sure", "fine", "later", "maybe", "skip", "cancel",
    "nothing", "none", "nah", "yep", "nope", "dont", "don't",
    "نعم", "لا", "حسنا", "حسناً", "طيب", "اوكي", "أوكي", "لاحقا", "لاحقاً", "بعدين", "مو",
    "بەڵێ", "نەخێر", "باشە", "دوایی", "باسی",
}


def _normalize(text: str) -> str:
    return text.lower().translate(_DIGIT_TRANS)


def _hit(text: str, keywords: list[str]) -> bool:
    """ASCII keywords match on word boundaries; Arabic-script keywords match as substrings
    (so common attached suffixes such as ‑ی / ـنا still trigger)."""
    for kw in keywords:
        if kw.isascii():
            if re.search(rf"(?<![{_WORD_CHARS}]){re.escape(kw)}(?![{_WORD_CHARS}])", text):
                return True
        elif kw in text:
            return True
    return False


def _detect(text: str, table: dict[str, list[str]]) -> Optional[str]:
    for key, kws in table.items():
        if _hit(text, kws):
            return key
    return None


def _detect_all(text: str, table: dict[str, list[str]]) -> list[str]:
    found: list[str] = []
    for key, kws in table.items():
        if _hit(text, kws):
            found.append(key)
    return found


def _label(table: dict[str, dict[str, str]], value: Optional[str], lang: str) -> str:
    if not value:
        return ""
    entry = table.get(value)
    return entry.get(lang, value) if entry else value


def _tr(lang: str, key: str, **kwargs) -> str:
    template = STRINGS[key][lang]
    return template.format(**kwargs) if kwargs else template


def _fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def _extract_phone(text: str) -> tuple[Optional[str], str]:
    """Returns (normalized local phone 07XXXXXXXXX, text with the phone removed)."""
    match = _PHONE_RE.search(text)
    if not match:
        return None, text
    digits = re.sub(r"\D", "", match.group(0))
    if digits.startswith("00964"):
        digits = digits[5:]
    elif digits.startswith("964"):
        digits = digits[3:]
    if digits.startswith("0"):
        digits = digits[1:]
    if not (len(digits) == 10 and digits.startswith("7")):
        return None, text
    cleaned = text[: match.start()] + " " + text[match.end():]
    return "0" + digits, cleaned


def _extract_area(text: str, allow_bare: bool) -> Optional[float]:
    match = _AREA_UNIT_RE.search(text)
    if match:
        value = float(match.group(1).replace(",", "."))
        if 1 < value <= 2000:
            return value
    if allow_bare:
        for m in _BARE_NUMBER_RE.finditer(text):
            value = float(m.group(1).replace(",", "."))
            if 3 <= value <= 2000:
                return value
    return None


def _clean_name(candidate: str) -> Optional[str]:
    candidate = re.sub(r"[.,!?؟،]+", " ", candidate).strip()
    words: list[str] = []
    for word in candidate.split():
        if word.lower() in _NAME_STOP_ANY:
            break
        words.append(word)
        if len(words) == 3:
            break
    if not words:
        return None
    name = " ".join(words)
    if name.isascii():
        name = name.title()
    return name[:60] or None


def _extract_name(raw: str) -> Optional[str]:
    for regex in (_EN_NAME_RE, _AR_NAME_RE, _KU_NAME_RE):
        match = regex.search(raw)
        if not match:
            continue
        candidate = match.group(1).strip()
        first = candidate.split()[0].lower() if candidate.split() else ""
        if first in _EN_NAME_STOP or first in _NAME_STOP_ANY:
            return None
        cleaned = _clean_name(candidate)
        if cleaned:
            return cleaned
    return None


def _looks_like_name(raw: str) -> bool:
    text = raw.strip()
    if not text or len(text) > 40 or re.search(r"\d", text):
        return False
    words = text.split()
    if not (1 <= len(words) <= 4):
        return False
    if len(words) == 1 and words[0].strip(".,!?؟،").lower() in _NAME_REPLY_STOP:
        return False
    if len(re.findall(r"[^\W\d_]", text)) < 2:
        return False
    norm = _normalize(text)
    for table in (CITY_KEYWORDS, STYLE_KEYWORDS, CATEGORY_KEYWORDS, BRAND_KEYWORDS):
        if _detect(norm, table):
            return False
    for kws in (SHOWROOM_KEYWORDS, ESTIMATE_KEYWORDS, CATALOG_KEYWORDS, LEAD_KEYWORDS,
                GREETING_KEYWORDS, THANKS_KEYWORDS, HELP_KEYWORDS):
        if _hit(norm, kws):
            return False
    return True


# ---------------------------------------------------------------------------
# Mock implementation
# ---------------------------------------------------------------------------

class MockAgentService(BaseAgentService):
    """Deterministic keyword/intent engine standing in for the LLM agent."""

    def __init__(self, db: Session, language: Lang = "en"):
        self.db = db
        self.lang = language if language in ("en", "ar", "ku") else "en"
        self.catalog_repo = ReadOnlyCatalogRepo(db)
        self.showroom_repo = ReadOnlyShowroomRepo(db)

    # -- public contract ----------------------------------------------------

    async def process_message(
        self,
        session_id: str,
        message: str,
        locale: str | None = None,
        channel: str = "web",
    ) -> AgentResponse:
        if locale in ("en", "ar", "ku"):
            self.lang = locale
        raw = message.strip()
        text = _normalize(raw)

        lead_repo = ScopedLeadRepo(self.db, session_id)
        conversation_repo = ScopedConversationRepo(self.db, session_id)
        session_repo = ScopedSessionRepo(self.db, session_id)

        tokens_used, turn_count = session_repo.get_usage()
        settings = get_settings()
        arabic_style = get_arabic_reply_style(self.db)
        if (
            tokens_used >= int(settings.max_tokens_per_session)
            or turn_count >= int(settings.max_turns_per_session)
        ):
            existing = lead_repo.get_current_lead()
            return AgentResponse(
                reply=session_limit_reached_message(self.lang, arabic_style),
                cards=[],
                lead=LeadOut.model_validate(existing) if existing is not None else None,
                session_limit_reached=True,
            )

        guardrail = check_message_guardrail(raw, self.lang, arabic_style)
        if guardrail.blocked:
            session_repo.increment_turn()
            existing = lead_repo.get_current_lead()
            return AgentResponse(
                reply=guardrail.reply,
                cards=[],
                lead=LeadOut.model_validate(existing) if existing is not None else None,
            )

        session_repo.increment_turn()

        lead = lead_repo.get_current_lead()
        meta = conversation_repo.last_assistant_metadata()
        awaiting = meta.get("awaiting")
        last_item = self._last_catalog_item(meta)

        # ---- entity extraction ----
        phone, text_wo_phone = _extract_phone(text)
        city = _detect(text, CITY_KEYWORDS)
        style = _detect(text, STYLE_KEYWORDS)
        category = _detect(text, CATEGORY_KEYWORDS)
        brand = _detect(text, BRAND_KEYWORDS)

        intents = {
            "estimate": _hit(text, ESTIMATE_KEYWORDS),
            "lead": _hit(text, LEAD_KEYWORDS),
            "catalog": _hit(text, CATALOG_KEYWORDS),
            "showroom": _hit(text, SHOWROOM_KEYWORDS),
            "greeting": _hit(text, GREETING_KEYWORDS),
            "thanks": _hit(text, THANKS_KEYWORDS),
            "help": _hit(text, HELP_KEYWORDS),
        }

        area = _extract_area(text_wo_phone, allow_bare=False)
        if area is None and (intents["estimate"] or awaiting == "area"):
            area = _extract_area(text_wo_phone, allow_bare=True)

        name = _extract_name(raw)
        if name is None and awaiting == "name":
            candidate = text_wo_phone.strip()
            if candidate and _looks_like_name(candidate):
                name = _clean_name(candidate)

        # ---- persist extracted entities onto the session lead ----
        cities_mentioned = _detect_all(text, CITY_MENTION_KEYWORDS)
        interests_mentioned = _detect_all(text, INTEREST_KEYWORDS)
        entity_updates = {
            "customer_name": name,
            "phone": phone,
            "city": city,
            "cities_json": cities_mentioned or None,
            "space_type": category,
            "interests_json": interests_mentioned or None,
            "preferred_style": style,
            "area_sqm": area,
        }
        has_entities = any(value is not None and value != "" for value in entity_updates.values())
        if lead is not None or has_entities:
            entity_updates["channel"] = channel or "web"
        lead = self._merge_lead(lead_repo, lead, entity_updates)

        # ---- route to the right handler ----
        estimate_intent = intents["estimate"] or (
            area is not None
            and (awaiting == "area" or brand is not None or category is not None
                 or style is not None or intents["catalog"])
        )
        lead_intent = intents["lead"] or phone is not None or (awaiting == "name" and name is not None)
        catalog_intent = intents["catalog"] or brand is not None or category is not None or style is not None
        pleasantry = intents["thanks"] or intents["greeting"] or intents["help"]
        showroom_intent = intents["showroom"] or (
            city is not None and not (estimate_intent or lead_intent or catalog_intent)
        ) or (awaiting == "city" and not pleasantry)

        cards: list[AgentCard] = []
        awaiting_next: Optional[str] = None
        extra_budget: Optional[int] = None

        if estimate_intent:
            reply, cards, awaiting_next, extra_budget = self._handle_estimate(
                lead, brand, category, style, area, last_item
            )
        elif lead_intent:
            reply, cards, awaiting_next = self._handle_lead(lead)
        elif catalog_intent:
            reply, cards, awaiting_next = self._handle_catalog(lead, brand, category, style)
        elif showroom_intent:
            reply, cards, awaiting_next = self._handle_showroom(lead, city)
        elif intents["thanks"]:
            reply = _tr(self.lang, "thanks")
        elif intents["greeting"]:
            reply = _tr(self.lang, "greeting")
            if awaiting in ("name", "area", "city"):
                awaiting_next = awaiting  # keep the pending question alive
        elif intents["help"]:
            reply = _tr(self.lang, "help")
        else:
            reply = _tr(self.lang, "fallback")

        # ---- serious buyer detection: proactively ask for contact info ----
        if has_contact_decline(raw) or awaiting == "contact_declined":
            if not awaiting_next:
                awaiting_next = "contact_declined"
        else:
            effective_name = (lead.customer_name if lead else None) or name
            effective_phone = (lead.phone if lead else None) or phone
            eff_category = category or (lead.space_type if lead else None)
            eff_style = style or (lead.preferred_style if lead else None)
            configured_project = (
                eff_category in ("Kitchen", "Wardrobe", "Flooring") and bool(eff_style)
            )
            serious = (
                bool(detect_buying_signals(raw))
                or estimate_intent
                or area is not None
                or bool(lead and lead.area_sqm)
                or configured_project
                or (bool(brand) and bool(eff_category) and bool(eff_style))
            )
            if (
                serious
                and not lead_intent
                and not awaiting_next
                and awaiting != "name"
                and (not effective_name or not effective_phone)
            ):
                if not effective_name and not effective_phone:
                    reply = f"{reply} {_tr(self.lang, 'contact_ask')}"
                    awaiting_next = "name"
                elif not effective_phone:
                    reply = f"{reply} {_tr(self.lang, 'lead_ask_phone', name=effective_name)}"
                else:
                    reply = f"{reply} {_tr(self.lang, 'contact_ask_name')}"
                    awaiting_next = "name"

        # A city mentioned alongside a catalog reply also deserves its showroom card.
        if city is not None and not showroom_intent and not any(
            isinstance(c, ShowroomCard) for c in cards
        ):
            showroom = self._showroom_for_city(city)
            if showroom:
                cards.append(ShowroomCard(data=ShowroomOut.model_validate(showroom)))

        # ---- finalize lead (budget / status / score / AI summary) ----
        if extra_budget is not None and lead_repo.get_current_lead() is not None:
            lead_repo.upsert_current_lead({"estimated_budget": extra_budget})
        lead = self._finalize_lead(lead_repo)

        session_repo.add_tokens(max(1, (len(raw) + len(reply)) // 4))

        return AgentResponse(
            reply=reply,
            cards=cards,
            lead=LeadOut.model_validate(lead) if lead is not None else None,
            awaiting=awaiting_next,
        )

    # -- intent handlers ----------------------------------------------------

    def _handle_estimate(
        self,
        lead: Optional[Lead],
        brand: Optional[str],
        category: Optional[str],
        style: Optional[str],
        area: Optional[float],
        last_item: Optional[CatalogItem],
    ):
        lang = self.lang
        item = self._resolve_item(brand, category, style, lead, last_item)
        if item is None:
            return _tr(lang, "fallback"), [], None, None

        space = _label(SPACE_LABELS, item.category, lang)
        if lang == "en" and space:
            space = space[:1].upper() + space[1:]
        style_l = _label(STYLE_LABELS, item.style, lang)

        reply = _tr(
            lang, "quote_required",
            brand=item.brand, name=item.name, category=space, style=style_l,
        )
        awaiting: Optional[str] = None
        if not is_per_unit(item) and area is None:
            reply += _tr(lang, "quote_ask_area")
            awaiting = "area"
        showroom = lead.nearest_showroom if lead else None
        if showroom:
            reply += _tr(lang, "estimate_next_with_city", city=_label(CITY_LABELS, showroom.city, lang))
        else:
            reply += _tr(lang, "estimate_next_generic")

        cards = [CatalogCard(item=CatalogItemOut.model_validate(item))]
        return reply, cards, awaiting, None

    def _handle_catalog(
        self,
        lead: Optional[Lead],
        brand: Optional[str],
        category: Optional[str],
        style: Optional[str],
    ):
        lang = self.lang
        eff_brand = brand
        eff_category = category or (lead.space_type if lead else None)
        eff_style = style or (lead.preferred_style if lead else None)

        if not eff_style:
            key = (
                "catalog_ask_style_kitchen"
                if eff_category == "Kitchen"
                else "catalog_ask_style"
            )
            return _tr(lang, key), [], "style"

        items = self.catalog_repo.get_all()

        def filt(b, c, s):
            return [
                i for i in items
                if (not b or i.brand == b) and (not c or i.category == c) and (not s or i.style == s)
            ]

        candidates = (
            filt(eff_brand, eff_category, eff_style)
            or filt(eff_brand, eff_category, None)
            or filt(eff_brand, None, eff_style)
            or filt(eff_brand, None, None)
            or filt(None, eff_category, eff_style)
            or filt(None, eff_category, None)
            or filt(None, None, eff_style)
            or list(items)
        )
        if not candidates:
            return _tr(lang, "fallback"), [], None

        def score(item: CatalogItem) -> float:
            value = FEATURED_BONUS.get(item.name, 0.0)
            if eff_brand and item.brand == eff_brand:
                value += 4
            if eff_category and item.category == eff_category:
                value += 2
            if eff_style and item.style == eff_style:
                value += 1
            return value

        picks = sorted(candidates, key=lambda i: (-score(i), i.id))[:3]
        cards = [CatalogCard(item=CatalogItemOut.model_validate(i)) for i in picks]

        heritage_key = HERITAGE_KEYS.get(eff_brand or "")
        if heritage_key:
            reply = _tr(
                lang, "catalog_brand",
                heritage=_tr(lang, heritage_key), n=len(picks),
            )
        else:
            reply = _tr(lang, "catalog_general", n=len(picks))
        return reply, cards, None

    def _handle_showroom(self, lead: Optional[Lead], city: Optional[str]):
        lang = self.lang
        resolved_city = city or (lead.city if lead else None)
        if not resolved_city:
            return _tr(lang, "showroom_ask_city"), [], "city"
        showroom = self._showroom_for_city(resolved_city)
        if showroom is None:
            return _tr(lang, "showroom_ask_city"), [], "city"
        reply = _tr(
            lang, "showroom_found",
            city=_label(CITY_LABELS, showroom.city, lang),
            address=showroom.address, hours=showroom.working_hours,
        )
        return reply, [ShowroomCard(data=ShowroomOut.model_validate(showroom))], None

    def _handle_lead(self, lead: Optional[Lead]):
        lang = self.lang
        name = lead.customer_name if lead else None
        phone = lead.phone if lead else None
        city = lead.city if lead else None

        if not name:
            return _tr(lang, "lead_ask_name"), [], "name"
        if not phone:
            return _tr(lang, "lead_ask_phone", name=name), [], None

        city_l = _label(CITY_LABELS, city, lang) if city else ""
        if lang == "en":
            where = f" — {city_l} showroom" if city_l else ""
        elif lang == "ar":
            where = f" فرع {city_l}" if city_l else ""
        else:
            where = f" لە {city_l}" if city_l else ""

        reply = _tr(lang, "lead_confirmed", name=name, where=where)
        awaiting: Optional[str] = None
        cards: list[AgentCard] = []
        showroom = lead.nearest_showroom if lead else None
        if showroom:
            cards.append(ShowroomCard(data=ShowroomOut.model_validate(showroom)))
        if not city:
            reply += _tr(lang, "lead_ask_city_suffix")
            awaiting = "city"
        return reply, cards, awaiting

    # -- catalog helpers ----------------------------------------------------

    def _resolve_item(
        self,
        brand: Optional[str],
        category: Optional[str],
        style: Optional[str],
        lead: Optional[Lead],
        last_item: Optional[CatalogItem],
    ) -> Optional[CatalogItem]:
        eff_brand = brand
        eff_category = category or (lead.space_type if lead else None)
        eff_style = style or (lead.preferred_style if lead else None)
        if not eff_brand and not eff_category and not eff_style and last_item is not None:
            return last_item

        items = self.catalog_repo.get_all()
        ladders = [
            (eff_brand, eff_category, eff_style),
            (eff_brand, eff_category, None),
            (eff_brand, None, None),
            (None, eff_category, eff_style),
            (None, eff_category, None),
            (None, None, eff_style),
            (None, None, None),
        ]
        candidates = None
        for b, c, s in ladders:
            cands = [
                i for i in items
                if (not b or i.brand == b) and (not c or i.category == c) and (not s or i.style == s)
            ]
            if cands:
                candidates = cands
                break
        if not candidates:
            return None

        def score(item: CatalogItem) -> float:
            value = FEATURED_BONUS.get(item.name, 0.0)
            if eff_brand and item.brand == eff_brand:
                value += 4
            if eff_category and item.category == eff_category:
                value += 2
            if eff_style and item.style == eff_style:
                value += 1
            return value

        return max(candidates, key=lambda i: (score(i), -i.id))

    # -- persistence helpers ------------------------------------------------

    def _showroom_for_city(self, city: Optional[str]) -> Optional[Showroom]:
        return self.showroom_repo.find_by_city(city)

    def _last_catalog_item(self, meta: dict) -> Optional[CatalogItem]:
        for card in meta.get("cards", []) or []:
            if isinstance(card, dict) and card.get("type") == "catalog_card":
                item_id = (card.get("item") or {}).get("id")
                if item_id:
                    return self.catalog_repo.get_by_id(item_id)
        return None

    def _merge_lead(
        self,
        lead_repo: ScopedLeadRepo,
        lead: Optional[Lead],
        updates: dict,
    ) -> Optional[Lead]:
        relevant = {k: v for k, v in updates.items() if v is not None and v != ""}
        if not relevant:
            return lead
        if relevant.get("city"):
            showroom = self._showroom_for_city(relevant["city"])
            if showroom:
                relevant["nearest_showroom_id"] = showroom.id
        return lead_repo.upsert_current_lead(relevant)

    def _score_intent(self, lead: Lead) -> int:
        score = 10
        if lead.customer_name:
            score += 15
        if lead.phone:
            score += 25
        if lead.city:
            score += 10
        if lead.space_type:
            score += 10
        if lead.area_sqm:
            score += 10
        if lead.preferred_style:
            score += 5
        if lead.estimated_budget:
            score += 15
        return min(100, score)

    def _budget_tier(self, budget: Optional[int]) -> str:
        if not budget:
            return "unknown"
        if budget >= 30000:
            return "luxury"
        if budget >= 12000:
            return "premium"
        return "standard"

    def _build_labels(self, lead: Lead, budget_tier: str) -> list[str]:
        labels: list[str] = []
        if budget_tier in ("premium", "luxury"):
            labels.append("high-budget")
        if lead.space_type:
            labels.append(lead.space_type.lower())
        if lead.city:
            labels.append(lead.city.lower())
        if lead.phone:
            labels.append("contactable")
        if lead.phone and lead.city and lead.area_sqm:
            labels.append("ready-to-visit")
        return labels

    def _finalize_lead(self, lead_repo: ScopedLeadRepo) -> Optional[Lead]:
        lead = lead_repo.get_current_lead()
        if lead is None:
            return None
        if lead.phone and lead.estimated_budget:
            status = "hot"
        elif lead.phone or (lead.customer_name and lead.city):
            status = "qualified"
        else:
            status = "new"
        budget_tier = self._budget_tier(lead.estimated_budget)
        return lead_repo.upsert_current_lead(
            {
                "status": status,
                "ai_summary": self._build_summary(lead),
                "intent_score": self._score_intent(lead),
                "budget_tier": budget_tier,
                "labels_json": self._build_labels(lead, budget_tier),
            }
        )

    def _build_summary(self, lead: Lead) -> str:
        lang = self.lang
        name = lead.customer_name
        space = _label(SPACE_LABELS, lead.space_type, lang)
        style = _label(STYLE_LABELS, lead.preferred_style, lang)
        city = _label(CITY_LABELS, lead.city, lang) if lead.city else ""
        showroom_city = (
            _label(CITY_LABELS, lead.nearest_showroom.city, lang)
            if lead.nearest_showroom else ""
        )
        area = f" ({_fmt_num(lead.area_sqm)} m²)" if lead.area_sqm else ""
        budget = f"{lead.estimated_budget:,}" if lead.estimated_budget else ""
        ku_area = f" بە ڕووبەری {_fmt_num(lead.area_sqm)} م²" if lead.area_sqm else ""

        if lang == "ar":
            who = name or "زبون"
            where = f" من {city}" if city else ""
            if space and style:
                need = f"{space} {style}"
            elif space:
                need = space
            elif style:
                need = f"تصميم {style}"
            else:
                need = "مشروع تصميم"
            text = f"{who}{where} يخطط لـ{need}{area}."
            if budget:
                text += f" الميزانية التقديرية ≈ ${budget}."
            if showroom_city:
                text += f" أقرب معرض: {showroom_city}."
            if lead.phone:
                text += f" الهاتف: {lead.phone}."
            return text

        if lang == "ku":
            who = name or "کڕیار"
            where = f" لە {city}" if city else ""
            if space and style:
                need = f"پلانی {space} ({style})"
            elif space:
                need = f"پلانی {space}"
            elif style:
                need = f"پلانی {style}"
            else:
                need = "پڕۆژەیەکی دیزاین"
            text = f"{who}{where} {need}{ku_area} داڕێژێت."
            if budget:
                text += f" بودجەی خەمڵێنراو ≈ ${budget}."
            if showroom_city:
                text += f" نزیکترین پێشانگا: {showroom_city}."
            if lead.phone:
                text += f" تەلەفۆن: {lead.phone}."
            return text

        # English
        who = name or "Visitor"
        where = f" from {city}" if city else ""
        if style and space:
            need = f"a {style} {space}"
        elif space:
            need = f"a {space}"
        elif style:
            need = f"a {style} interior"
        else:
            need = "a design project"
        text = f"{who}{where} is planning {need}{area}."
        if budget:
            text += f" Estimated budget ≈ ${budget}."
        if showroom_city:
            text += f" Nearest showroom: {showroom_city}."
        if lead.phone:
            text += f" Phone: {lead.phone}."
        return text
