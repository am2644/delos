"""Backend tools for the future voice runtime."""
import os

import httpx

_FALLBACK = {
    "fa": "کاتالوگ در حال حاضر در دسترس نیست. لطفاً بعداً دوباره تلاش کنید.",
    "en": "The catalog is unavailable right now. Please try again later.",
    "ar": "الكتالوج غير متاح حالياً. يرجى المحاولة لاحقاً.",
    "ku": "کاتەلۆگ لە ئێستادا بەردەست نییە. تکایە دواتر دووبارە هەوڵ بدەرەوە.",
}


async def search_catalog_for_voice(query: str, limit: int = 3, lang: str = "en") -> dict:
    lang = lang if lang in _FALLBACK else "en"
    base_url = os.getenv("VOICE_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    key = os.getenv("VOICE_INTERNAL_API_KEY", "")
    headers = {"X-Internal-Api-Key": key} if key else {}
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(
                f"{base_url}/api/internal/catalog/search",
                params={"q": query, "limit": max(1, min(int(limit), 5)), "lang": lang}, headers=headers,
            )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict) or not isinstance(data.get("brands"), list) or not isinstance(data.get("spoken_summary"), str):
                raise ValueError("Invalid catalog response")
            return data
    except (httpx.HTTPError, ValueError):
        return {"brands": [], "styles": [], "categories": [], "spoken_summary": _FALLBACK[lang]}

_LEAD_FALLBACK = {
    "fa": "نتوانستم ثبت اطلاعات شما را تأیید کنم. لطفاً دوباره تلاش کنید.",
    "en": "I could not confirm that your details were saved. Please try again.",
    "ar": "لم أتمكن من تأكيد حفظ بياناتك. يرجى المحاولة مرة أخرى.",
    "ku": "نەم توانی دڵنیابم کە زانیارییەکانت تۆمار کراون. تکایە دووبارە هەوڵ بدەرەوە.",
}


async def save_customer_lead_for_voice(
    customer_name: str, phone: str, interest: str = "", preferred_style: str = "",
    city: str = "", lang: str = "en", call_id: str | None = None,
) -> dict:
    """Save confirmed contact details; reuse a call UUID for safe retries."""
    lang = lang if lang in _LEAD_FALLBACK else "en"
    base_url = os.getenv("VOICE_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    key = os.getenv("VOICE_INTERNAL_API_KEY", "")
    headers = {"X-Internal-Api-Key": key} if key else {}
    payload = {"customer_name": customer_name, "phone": phone, "interest": interest,
               "preferred_style": preferred_style, "city": city, "lang": lang}
    if call_id:
        payload["call_id"] = call_id
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.post(f"{base_url}/api/internal/leads", json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict) or data.get("saved") is not True or not isinstance(data.get("spoken_confirmation"), str):
                raise ValueError("Invalid lead response")
            return data
    except (httpx.HTTPError, ValueError):
        return {"saved": False, "spoken_confirmation": _LEAD_FALLBACK[lang]}


async def get_voice_knowledge() -> dict:
    base_url = os.getenv("VOICE_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    key = os.getenv("VOICE_INTERNAL_API_KEY", "")
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{base_url}/api/internal/knowledge", headers={"X-Internal-Api-Key": key} if key else {})
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid knowledge response")
            return data
    except (httpx.HTTPError, ValueError):
        return {}
