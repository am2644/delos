"""High-level, multilingual catalog information for the phone agent."""
import hmac
import re
import unicodedata
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import CatalogItem, FAQ, Showroom
from ..knowledge import COMPANY_OVERVIEW
from ..repositories import ScopedLeadRepo

router = APIRouter(prefix="/internal", tags=["internal"])

# Arabic, Sorani, and Persian aliases of catalog labels.
_ALIASES = {
    "cantori": ("كانتوري", "کانتۆری"), "creo": ("كريو", "کریۆ"),
    "faer ambienti": ("فاير", "فائر", "فایەر"),
    "frigerio": ("فريجيريو", "فريجريو", "فریجیریۆ"),
    "vittoria frigerio": ("فيتوريا فريجيريو", "ڤیتۆریا فریجیریۆ"),
    "lube": ("لوبي", "لوبە", "لوبه"), "skema": ("سكيما", "سکێما"),
    "classic": ("كلاسيك", "كلاسيكي", "کلاسیکی"),
    "modern": ("مدرن", "مودرن", "حديث", "حديثة", "عصري", "عصرية", "مۆدێرن"),
    "minimal": ("مينيمال", "بسيط", "بسيطة", "مینیمال"),
    "bedroom": ("غرفة نوم", "غرف نوم", "ژووری نوستن"),
    "flooring": ("ارضيات", "أرضيات", "کەفپۆش"),
    "kitchen": ("آشپزخانه", "مطبخ", "مطابخ", "چێشتخانە"),
    "living": ("غرفة معيشة", "صالة", "ژووری دانیشتن"),
    "outdoor": ("خارجي", "خارجية", "دەرەوە"),
    "wardrobe": ("کمد", "خزانة", "دولاب", "کەمدان"),
}
_STYLE = {
    "fa": {"classic": "کلاسیک", "minimal": "مینیمال", "modern": "مدرن"},
    "en": {"classic": "classic", "minimal": "minimal", "modern": "modern"},
    "ar": {"classic": "الكلاسيكي", "minimal": "البسيط", "modern": "الحديث"},
    "ku": {"classic": "کلاسیکی", "minimal": "مینیمال", "modern": "مۆدێرن"},
}
_OVERVIEW = {
    "چه برندهایی دارید", "چه برند و سبک هایی دارید", "برندها", "کاتالوگ",
    "overview", "general overview", "brands", "styles", "catalog", "what brands and styles do you have",
    "ما هي العلامات التجارية والأنماط المتوفرة", "ما هي العلامات التجارية المتوفرة", "ما هي الأنماط المتوفرة",
    "شنو الماركات والستايلات عندكم", "شنو الماركات عندكم", "شنو عدكم ماركات", "الماركات", "العلامات التجارية", "الانماط",
    "چ برند و ستایلێکتان هەیە", "چ براند و ستایلێکتان هەیە", "براندەکان", "ستایلەکان",
}


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().translate(str.maketrans({"ي": "ی", "ك": "ک", "‌": " ", "أ": "ا", "إ": "ا", "آ": "ا"}))
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    return " ".join(re.findall(r"[^\W_]+", value, flags=re.UNICODE))


def _contains(query: str, phrase: str) -> bool:
    return bool(phrase and re.search(r"(?<!\w)" + re.escape(phrase).replace(r"\ ", r"\s+") + r"(?!\w)", query))


def _labels(values):
    return sorted({v for v in values if v and _normalize(v)}, key=str.casefold)


def _response(rows, limit: int, overview: bool, lang: str):
    brands = _labels(row[0] for row in rows)
    styles = _labels(row[1] for row in rows)
    categories = _labels(row[2] for row in rows)
    if not overview:
        brands, styles, categories = brands[:limit], styles[:limit], categories[:limit]
    if not rows:
        summary = {"fa": "نتیجه‌ای در دسته‌های کاتالوگ پیدا نشد.",
                   "en": "No matching catalog categories were found.",
                   "ar": "لم نعثر على نتائج مطابقة في فئات الكتالوج.",
                   "ku": "هیچ ئەنجامێکی گونجاو لە کاتەلۆگدا نەدۆزرایەوە."}[lang]
    else:
        separator = ", " if lang == "en" else "، "
        shown_brands = separator.join(brands[:min(limit, 3)])
        shown_styles = separator.join(_STYLE[lang].get(s.casefold(), s) for s in styles[:min(limit, 3)])
        more = overview and len(brands) > min(limit, 3)
        if lang == "en":
            parts = (["Brands include " + shown_brands + (" and others" if more else "")] if brands else []) + (["styles include " + shown_styles] if styles else [])
            summary = "; ".join(parts) + "." if parts else "Catalog categories are available."
        elif lang == "fa":
            parts = (["برندها شامل " + shown_brands + (" و برندهای دیگر" if more else "")] if brands else []) + (["سبک‌ها شامل " + shown_styles] if styles else [])
            summary = "، ".join(parts) + "." if parts else "دسته‌های کاتالوگ در دسترس هستند."
        elif lang == "ar":
            parts = (["من العلامات التجارية " + shown_brands + (" وغيرها" if more else "")] if brands else []) + (["ومن الأنماط " + shown_styles] if styles else [])
            summary = "، ".join(parts) + "." if parts else "تتوفر فئات في الكتالوج."
        else:
            parts = (["لە براندەکان " + shown_brands + (" و براندی تر" if more else "")] if brands else []) + (["لە ستایلەکان " + shown_styles] if styles else [])
            summary = "، ".join(parts) + " هەیە." if parts else "چەند پۆلێک لە کاتەلۆگدا هەیە."
    return {"brands": brands, "styles": styles, "categories": categories, "spoken_summary": summary}


def require_internal_access(request: Request, x_internal_api_key: str = Header(default="")) -> None:
    key = get_settings().voice_internal_api_key
    if key:
        if not hmac.compare_digest(x_internal_api_key.encode(), key.encode()):
            raise HTTPException(status_code=401, detail="Invalid internal API key")
    elif not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="Internal API key required for non-local access")


@router.get("/catalog/search", dependencies=[Depends(require_internal_access)])
async def search_catalog(q: str = "", limit: int = Query(default=3, ge=1),
                         lang: Literal["en", "ar", "ku", "fa"] = "en", db: Session = Depends(get_db)):
    rows = db.execute(select(CatalogItem.brand, CatalogItem.style, CatalogItem.category).distinct()).all()
    query = _normalize(q)
    overview = not query or query in {_normalize(x) for x in _OVERVIEW}
    if overview:
        return _response(rows, min(limit, 5), True, lang)
    filters = []
    for index in range(3):
        candidates = []
        for label in _labels(row[index] for row in rows):
            aliases = (label, *_ALIASES.get(label.casefold(), ()))
            lengths = [len(_normalize(a)) for a in aliases if _contains(query, _normalize(a))]
            if lengths:
                candidates.append((max(lengths), label))
        if candidates:
            longest = max(length for length, _ in candidates)
            filters.append((index, {label for length, label in candidates if length == longest}))
    matched = [row for row in rows if all(row[index] in labels for index, labels in filters)] if filters else []
    return _response(matched, min(limit, 5), False, lang)


@router.get("/faqs", dependencies=[Depends(require_internal_access)])
def active_faqs(db: Session = Depends(get_db)):
    return [{"key": f.key, "answer_en": f.answer_en, "answer_ar_msa": f.answer_ar_msa,
             "answer_ar_iraqi": f.answer_ar_iraqi, "answer_ku": f.answer_ku}
            for f in db.scalars(select(FAQ).where(FAQ.is_active.is_(True)).order_by(FAQ.key))]


@router.get("/knowledge", dependencies=[Depends(require_internal_access)])
def voice_knowledge(db: Session = Depends(get_db)):
    from ..services.agent_service import STRINGS
    heritage = [v["en"] for k, v in STRINGS.items() if k.startswith("heritage_")]
    branches = [{"city": b.city, "address": b.address, "hours": b.working_hours,
                 "phone": b.phone, "whatsapp": b.whatsapp_number}
                for b in db.scalars(select(Showroom).order_by(Showroom.id))]
    return {"company": COMPANY_OVERVIEW, "heritage": heritage, "showrooms": branches,
            "services": "Design consultations, site survey, 3D design and individually tailored quotations; no online list prices.",
            "faqs": active_faqs(db)}


class PhoneLeadRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    customer_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=1, max_length=40)
    interest: str | None = Field(default=None, max_length=200)
    preferred_style: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=60)
    lang: Literal["en", "ar", "ku", "fa"] = "en"
    call_id: UUID | None = None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if not re.fullmatch(r"[+0-9 ()-]+", value) or not 7 <= sum(c.isdigit() for c in value) <= 15:
            raise ValueError("Enter a phone number containing 7 to 15 digits")
        return value


_CONFIRMATION = {
    "fa": "اطلاعات شما برای پیگیری ثبت شد.",
    "en": "Your details have been saved for follow-up.",
    "ar": "تم حفظ بياناتك للمتابعة.",
    "ku": "زانیارییەکانت بۆ پەیوەندی داهاتوو تۆمار کرا.",
}


@router.post("/leads", dependencies=[Depends(require_internal_access)])
def save_phone_lead(payload: PhoneLeadRequest, db: Session = Depends(get_db)):
    # The prefix isolates phone call IDs from web chat session IDs. Reuse a
    # call ID for retries and later updates to the same call's lead.
    session_id = f"phone:{payload.call_id or uuid4()}"
    fields = {"customer_name": payload.customer_name, "phone": payload.phone,
              "channel": "phone", "interests_json": [payload.interest] if payload.interest else [],
              "preferred_style": payload.preferred_style, "city": payload.city}
    lead = ScopedLeadRepo(db, session_id).upsert_current_lead(fields)
    return {"saved": True, "lead_id": lead.id, "spoken_confirmation": _CONFIRMATION[payload.lang]}
