"""Read-only showroom access. Deliberately exposes no write/delete methods."""

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Showroom

# Maps Iraqi cities / governorates (English, Arabic and Kurdish spellings) to the
# single nearest Delos showroom city: Erbil, Baghdad, Sulaymaniyah or Kirkuk.
CITY_ALIASES: dict[str, str] = {
    # ---- Erbil / northern region ----
    "erbil": "Erbil",
    "arbil": "Erbil",
    "hawler": "Erbil",
    "اربيل": "Erbil",
    "أربيل": "Erbil",
    "اربل": "Erbil",
    "هەولێر": "Erbil",
    "هولێر": "Erbil",
    "duhok": "Erbil",
    "dahuk": "Erbil",
    "dohuk": "Erbil",
    "دهوك": "Erbil",
    "دهۆک": "Erbil",
    "دهۆك": "Erbil",
    "nineveh": "Erbil",
    "ninawa": "Erbil",
    "mosul": "Erbil",
    "al-mosul": "Erbil",
    "الموصل": "Erbil",
    "موصل": "Erbil",
    "نينوى": "Erbil",
    "نينوه": "Erbil",
    # ---- Baghdad / central & southern region ----
    "baghdad": "Baghdad",
    "بغداد": "Baghdad",
    "بەغدا": "Baghdad",
    "بغدا": "Baghdad",
    "najaf": "Baghdad",
    "al-najaf": "Baghdad",
    "al najaf": "Baghdad",
    "an-najaf": "Baghdad",
    "najaf al-ashraf": "Baghdad",
    "النجف": "Baghdad",
    "نجف": "Baghdad",
    "النجف الاشرف": "Baghdad",
    "كربلاء": "Baghdad",
    "كربلا": "Baghdad",
    "karbala": "Baghdad",
    "karbalaa": "Baghdad",
    "basra": "Baghdad",
    "basrah": "Baghdad",
    "al-basra": "Baghdad",
    "البصرة": "Baghdad",
    "بصرة": "Baghdad",
    "babil": "Baghdad",
    "babylon": "Baghdad",
    "babel": "Baghdad",
    "بابل": "Baghdad",
    "hilla": "Baghdad",
    "hillah": "Baghdad",
    "الحلة": "Baghdad",
    "حلة": "Baghdad",
    "wasit": "Baghdad",
    "واسط": "Baghdad",
    "kut": "Baghdad",
    "al-kut": "Baghdad",
    "الكوت": "Baghdad",
    "كوت": "Baghdad",
    "diwaniyah": "Baghdad",
    "diwaniya": "Baghdad",
    "diwaniyya": "Baghdad",
    "al-diwaniyah": "Baghdad",
    "qadisiyyah": "Baghdad",
    "qadisiya": "Baghdad",
    "al-qadisiyyah": "Baghdad",
    "الديوانية": "Baghdad",
    "ديوانية": "Baghdad",
    "القادسية": "Baghdad",
    "dhi qar": "Baghdad",
    "dhi-qar": "Baghdad",
    "thi qar": "Baghdad",
    "thi-qar": "Baghdad",
    "thiqar": "Baghdad",
    "ذي قار": "Baghdad",
    "الناصرية": "Baghdad",
    "ناصرية": "Baghdad",
    "nasiriyah": "Baghdad",
    "nasiriya": "Baghdad",
    "maysan": "Baghdad",
    "missan": "Baghdad",
    "ميسان": "Baghdad",
    "amarah": "Baghdad",
    "amara": "Baghdad",
    "al-amarah": "Baghdad",
    "العمارة": "Baghdad",
    "عمارة": "Baghdad",
    "muthanna": "Baghdad",
    "al-muthanna": "Baghdad",
    "المثنى": "Baghdad",
    "مثنى": "Baghdad",
    "samawah": "Baghdad",
    "samawa": "Baghdad",
    "السماوة": "Baghdad",
    "سماوة": "Baghdad",
    "anbar": "Baghdad",
    "al-anbar": "Baghdad",
    "الانبار": "Baghdad",
    "أنبار": "Baghdad",
    "ramadi": "Baghdad",
    "al-ramadi": "Baghdad",
    "الرمادي": "Baghdad",
    "رمادي": "Baghdad",
    "fallujah": "Baghdad",
    "falluja": "Baghdad",
    "al-fallujah": "Baghdad",
    "الفلوجة": "Baghdad",
    "فلوجة": "Baghdad",
    "diyala": "Baghdad",
    "ديالى": "Baghdad",
    "ديالي": "Baghdad",
    "baqubah": "Baghdad",
    "baquba": "Baghdad",
    "بعقوبة": "Baghdad",
    # ---- Sulaymaniyah ----
    "sulaymaniyah": "Sulaymaniyah",
    "sulaimaniyah": "Sulaymaniyah",
    "sulaimani": "Sulaymaniyah",
    "slemani": "Sulaymaniyah",
    "sulaymaniya": "Sulaymaniyah",
    "سليمانية": "Sulaymaniyah",
    "السليمانية": "Sulaymaniyah",
    "سلێمانی": "Sulaymaniyah",
    "halabja": "Sulaymaniyah",
    "halabjah": "Sulaymaniyah",
    "حلبجة": "Sulaymaniyah",
    "هەڵەبجە": "Sulaymaniyah",
    # ---- Kirkuk ----
    "kirkuk": "Kirkuk",
    "karkuk": "Kirkuk",
    "كركوك": "Kirkuk",
    "کەرکووک": "Kirkuk",
    "کەرکوک": "Kirkuk",
    "saladin": "Kirkuk",
    "salah al-din": "Kirkuk",
    "salah al din": "Kirkuk",
    "salahuddin": "Kirkuk",
    "صلاح الدين": "Kirkuk",
    "tikrit": "Kirkuk",
    "takrit": "Kirkuk",
    "تكريت": "Kirkuk",
}

_ARABIC_DIACRITICS_RE = re.compile(r"[\u064B-\u0652\u0670\u0640]")


def _city_lookup_key(value: str) -> str:
    text = _ARABIC_DIACRITICS_RE.sub("", value.strip().lower())
    text = (
        text.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
    )
    return re.sub(r"\s+", " ", text)


_NORMALIZED_CITY_ALIASES: dict[str, str] = {
    _city_lookup_key(alias): city for alias, city in CITY_ALIASES.items()
}


class ReadOnlyShowroomRepo:
    def __init__(self, db: Session):
        self._db = db

    def get_all(self) -> list[Showroom]:
        return list(self._db.scalars(select(Showroom).order_by(Showroom.id)).all())

    def find_by_city(self, city: str | None) -> Showroom | None:
        if not city or not city.strip():
            return None
        raw = city.strip()
        candidates = [raw]
        # Tolerate "Erbil, Iraq" style inputs.
        cleaned = re.split(r"[,/|]", raw, maxsplit=1)[0].strip()
        if cleaned and cleaned != raw:
            candidates.append(cleaned)
        for candidate in candidates:
            canonical = _NORMALIZED_CITY_ALIASES.get(_city_lookup_key(candidate))
            target = canonical or candidate
            showroom = self._db.scalar(
                select(Showroom).where(func.lower(Showroom.city) == target.lower()).limit(1)
            )
            if showroom is not None:
                return showroom
        return None
