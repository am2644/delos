#!/usr/bin/env python3
"""Manual eval for the Iraqi Arabic Dialect & Tone Skill against the live LLM.

Runs every utterance through the real ``LangGraphAgentService`` (bound tools,
read-only repos, isolated temporary SQLite DB) so the production pipeline is
exercised and the real ``delos.db`` is never touched.

Not collected by pytest. Run from the project root with the backend virtualenv:

    backend/.venv/bin/python scripts/eval_iraqi_dialect.py
    backend/.venv/bin/python scripts/eval_iraqi_dialect.py --csv extra_utterances.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import re
import shutil
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.agent.rag.indexer import ensure_catalog_fts  # noqa: E402
from app.agent.service import LangGraphAgentService  # noqa: E402
from app.agent.skills import (  # noqa: E402
    FORBIDDEN_ARABIC_CHARS,
    should_activate_iraqi_dialect,
)
from app.config import get_settings  # noqa: E402
from app.database import Base  # noqa: E402
from app.seed import seed_database  # noqa: E402

BUILTIN_UTTERANCES = [
    "مرحبا، شلونكم؟ ناوين نسوي مطبخ جديد ببغداد، المساحة تقريباً 4 متر، شكد تقريباً السعر؟ وأقرب فرع إلي وين؟",
    "ماشالله على هل شغل فعلا اصلي بس عندي سؤال شكد يطلع خمس امتار كاونتر اذا موزحمه جاوبوني",
    "شغلك يخبل وعاشت ايدك بس ياريت الأسعار شويه تنزلون",
    "عاشت الايادي شغل راقي جدا تشتغل قسط؟",
    "حياك الله اخي رحمه لاهلك كلي المبلغ بالعراقي مااعرف بالدولار",
    "السلام عليكم عدكم فرع بأربيل لو بس بغداد؟",
    "شكد ياخذ وقت التسليم والتركيب اذا مستعجل؟",
    "عاشت ايديكم على هذا الشرح من زمان منتظره هيج توضيح",
    "اكو موديلات ارخص لو كلها هيج غالية؟",
    "حقك علينا محد يرد على رسائلي اريد احجي ويا احد",
    "شگد السعر باچر اگدر اجي للمعرض؟",
    "شوكت تفتحون بفرع ببغداد والجمعة مفتوحين لو عطلة؟",
    "اريد احجز موعد ويا المصمم ببغداد هذا الاسبوع",
    "صدك مطابخكم إيطالية أصلية لو تجميع محلي؟",
    "اريد اشوف موديلات مطابخ LUBE المودرن",
    "عدكم بس مطابخ لو هم غرف ملابس وكنتورات؟",
    "اريد ميز طعام وكراسي، شكد السعر؟",
    "القياس بالبيت والتصميم 3D مجاناً لو بفلوس؟",
    "اني من السليمانية وين اقرب فرع الي؟",
    "20",
]

ENGLISH_UTTERANCE = "Show me modern LUBE kitchens for a 20 sqm space"
KURDISH_UTTERANCE = "سڵاو، چێشتخانەی مۆدێرنم دەوێت لە هەولێر"

IRAQI_MARKERS = (
    "هلا",
    "تدلل",
    "شكد",
    "شنو",
    "شوكت",
    "صدك",
    "وين",
    "هسه",
    "هسة",
    "اكو",
    "أكو",
    "ماكو",
    "كلي",
    "دزلي",
    "اكدر",
    "أكدر",
    "تكدر",
    "نكدر",
    "خوش",
    "هواية",
    "عاشت",
    "عدنا",
    "عدكم",
    "احجي",
    "يمك",
    "من عيوني",
    "حقك علينا",
)

MSA_DRIFT_MARKERS = ("يوجد", "لماذا", "أرسل لي", "يمكنني", "الآن")

LEAKAGE_MARKERS = ("dsml", "[tool call", "[tool result", "<invoke")

ENGLISH_FALLBACK_PHRASES = (
    "could not complete that request",
    "let me summarize what i found",
    "thank you — i have noted your details",
    "thank you - i have noted your details",
    "how else may i assist",
    "cards are above",
    "addresses and hours",
)

GENDER_MASCULINE_MARKERS = (
    "بيك",
    "وياك",
    "إلك",
    "لك",
    "الك",
    "تحب",
    "تريد",
    "تقدر",
    "تكدر",
    "أرتبلك",
    "أساعدك",
    "أدلك",
    "أجاوبك",
    "أخبرك",
    "أعطيك",
    "أقولك",
    "أثبتلك",
    "تفضل",
    "عندك",
    "يمك",
    "منك",
    "فيك",
    "عليك",
)

GENDER_FEMININE_MARKERS = (
    "وياج",
    "بيج",
    "إلج",
    "لج",
    "الج",
    "تريدين",
    "تحبين",
    "تقدرين",
    "تكدرين",
    "تدللين",
    "تعرفين",
    "تسألين",
    "أرتبلج",
    "أساعدج",
    "أدلج",
    "أجاوبج",
    "أخبرج",
    "أعطيج",
    "أقولج",
    "أثبتلج",
    "عندج",
    "يمج",
    "منج",
    "فيج",
    "عليج",
)

GARBLED_TOKENS = ("بوينتك", "بوينتج", "بوينتكم", "وينتك", "وينتج")

_ARABIC_LETTER_RE = re.compile(r"[ء-ي]")
_ARABIC_SCRIPT_RE = re.compile(r"[؀-ۿ]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_LATIN_SENTENCE_RE = re.compile(r"[A-Za-z]+(?:[ \t]+[A-Za-z]+){3,}")
# A single Arabic letter glued to a Latin brand (e.g. وLinea) is valid Arabic
# typography, so mixed-script glitches require 2+ adjacent Arabic letters.
_ARABIC_LETTER_CLASS = r"[ء-غف-ي]"
_MIXED_SCRIPT_ADJACENCY_RE = re.compile(
    rf"{_ARABIC_LETTER_CLASS}{{2,}}[A-Za-z]|[A-Za-z]{_ARABIC_LETTER_CLASS}{{2,}}"
)
_KURDISH_REPLY_CHARS = FORBIDDEN_ARABIC_CHARS | {"ە"}


def _marker_regex(markers: tuple[str, ...]) -> re.Pattern[str]:
    joined = "|".join(re.escape(marker) for marker in sorted(markers, key=len, reverse=True))
    return re.compile(rf"(?<![ء-ي])(?:{joined})(?![ء-ي])")


_GENDER_MASCULINE_RE = _marker_regex(GENDER_MASCULINE_MARKERS)
_GENDER_FEMININE_RE = _marker_regex(GENDER_FEMININE_MARKERS)


def _count_hits(text: str, markers: tuple[str, ...]) -> int:
    return sum(text.count(marker) for marker in markers)


def _forbidden_chars(text: str) -> list[str]:
    return [char for char in text if char in FORBIDDEN_ARABIC_CHARS]


def _leaked_markup_hits(text: str) -> int:
    lowered = text.lower()
    return sum(lowered.count(marker) for marker in LEAKAGE_MARKERS)


def _is_english_fallback(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    lowered = stripped.lower()
    if any(phrase in lowered for phrase in ENGLISH_FALLBACK_PHRASES):
        return True
    if _LATIN_SENTENCE_RE.search(stripped):
        return True
    return not _ARABIC_LETTER_RE.search(stripped)


def _has_arabic_text(text: str) -> bool:
    return bool(_ARABIC_LETTER_RE.search(text))


def _has_gender_mix(text: str) -> bool:
    return bool(_GENDER_MASCULINE_RE.search(text)) and bool(
        _GENDER_FEMININE_RE.search(text)
    )


def _garbled_tokens(text: str) -> list[str]:
    found = [token for token in GARBLED_TOKENS if token in text]
    found.extend(match.group(0) for match in _MIXED_SCRIPT_ADJACENCY_RE.finditer(text))
    return found


@contextmanager
def _isolated_eval_db() -> Iterator[Session]:
    """Temporary SQLite DB seeded with catalog + showrooms (never touches delos.db)."""
    tmpdir = Path(tempfile.mkdtemp(prefix="delos_eval_"))
    engine = create_engine(
        f"sqlite:///{(tmpdir / 'eval.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = session_factory()
    try:
        Base.metadata.create_all(bind=engine)
        seed_database(db)
        ensure_catalog_fts(db)
        yield db
    finally:
        db.close()
        engine.dispose()
        shutil.rmtree(tmpdir, ignore_errors=True)


def _load_csv_messages(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [row for row in csv.reader(handle) if any(cell.strip() for cell in row)]
    if not rows:
        return []

    header = [cell.strip().lower() for cell in rows[0]]
    messages: list[str] = []
    if "text_iq" in header:
        text_idx = header.index("text_iq")
        speaker_idx = header.index("speaker") if "speaker" in header else None
        for row in rows[1:]:
            if speaker_idx is not None:
                speaker = row[speaker_idx].strip().lower() if speaker_idx < len(row) else ""
                if speaker != "customer":
                    continue
            cell = row[text_idx].strip() if text_idx < len(row) else ""
            if cell:
                messages.append(cell)
        return messages

    for row in rows:
        cell = row[0].strip() if row else ""
        if not cell or cell.lower() in {"message", "text", "utterance"}:
            continue
        messages.append(cell)
    return messages


async def run_eval(utterances: list[str]) -> int:
    settings = get_settings()
    if not settings.llm_configured:
        print("LLM is not configured (set LLM_API_KEY or LLM_BASE_URL in backend/.env).")
        return 2
    eval_settings = settings.model_copy(update={"admin_webhook_url": None})

    total_forbidden = 0
    total_iraqi_hits = 0
    total_drift_hits = 0
    total_leaked_markup = 0
    total_english_fallback = 0
    total_empty_arabic = 0
    total_gender_mix = 0
    total_garbled = 0
    drift_breakdown = {marker: 0 for marker in MSA_DRIFT_MARKERS}

    with _isolated_eval_db() as db:
        service = LangGraphAgentService(db, language="ar", settings=eval_settings)

        print("=== Iraqi Arabic Turns ===")
        for index, utterance in enumerate(utterances, start=1):
            skill_active = should_activate_iraqi_dialect(utterance, "ar")
            response = await service.process_message(
                session_id=str(uuid.uuid4()),
                message=utterance,
                locale="ar",
                channel="eval",
            )
            reply = (response.reply or "").strip()

            forbidden = _forbidden_chars(reply)
            iraqi_hits = _count_hits(reply, IRAQI_MARKERS)
            drift_hits = _count_hits(reply, MSA_DRIFT_MARKERS)
            leaked_markup = _leaked_markup_hits(reply)
            english_fallback = _is_english_fallback(reply)
            empty_arabic = not _has_arabic_text(reply)
            gender_mix = _has_gender_mix(reply)
            garbled = _garbled_tokens(reply)
            for marker in MSA_DRIFT_MARKERS:
                drift_breakdown[marker] += reply.count(marker)

            total_forbidden += len(forbidden)
            total_iraqi_hits += iraqi_hits
            total_drift_hits += drift_hits
            total_leaked_markup += leaked_markup
            total_english_fallback += int(english_fallback)
            total_empty_arabic += int(empty_arabic)
            total_gender_mix += int(gender_mix)
            total_garbled += len(garbled)

            print(f"[{index}/{len(utterances)}] skill={'on' if skill_active else 'off'}")
            print(f"  Customer: {utterance}")
            print(f"  Concierge: {reply}")
            print(
                f"  forbidden={len(forbidden)}"
                + (f" ({' '.join(sorted(set(forbidden)))})" if forbidden else "")
                + f" · iraqi_markers={iraqi_hits}"
                + f" · msa_drift={drift_hits}"
                + f" · leaked_markup={leaked_markup}"
                + f" · english_fallback={int(english_fallback)}"
                + f" · empty_arabic={int(empty_arabic)}"
                + f" · gender_mix={int(gender_mix)}"
                + f" · garbled_tokens={len(garbled)}"
                + (f" ({' '.join(garbled)})" if garbled else "")
            )
            print(flush=True)

        en_skill_active = should_activate_iraqi_dialect(ENGLISH_UTTERANCE, "en")
        en_response = await service.process_message(
            session_id=str(uuid.uuid4()),
            message=ENGLISH_UTTERANCE,
            locale="en",
            channel="eval",
        )
        en_reply = (en_response.reply or "").strip()
        en_forbidden = _forbidden_chars(en_reply)
        en_leaked = _leaked_markup_hits(en_reply)
        en_arabic_drift = bool(_ARABIC_SCRIPT_RE.search(en_reply))
        en_english_reply = bool(_LATIN_WORD_RE.search(en_reply))
        en_ok = (
            not en_skill_active
            and len(en_forbidden) == 0
            and en_leaked == 0
            and en_english_reply
            and not en_arabic_drift
        )

        ku_skill_active = should_activate_iraqi_dialect(KURDISH_UTTERANCE, "ku")
        ku_response = await service.process_message(
            session_id=str(uuid.uuid4()),
            message=KURDISH_UTTERANCE,
            locale="ku",
            channel="eval",
        )
        ku_reply = (ku_response.reply or "").strip()
        ku_leaked = _leaked_markup_hits(ku_reply)
        ku_kurdish_preserved = any(char in _KURDISH_REPLY_CHARS for char in ku_reply)
        ku_ok = not ku_skill_active and ku_leaked == 0 and ku_kurdish_preserved

    print("=== Cross-Language Regression Checks ===")
    print(
        f"[English] skill={'on' if en_skill_active else 'off'}"
        f" · result={'PASS' if en_ok else 'FAIL'}"
    )
    print(f"  Customer: {ENGLISH_UTTERANCE}")
    print(f"  Concierge: {en_reply}")
    print(
        f"  english_reply={int(en_english_reply)} · arabic_drift={int(en_arabic_drift)}"
        f" · forbidden={len(en_forbidden)} · leaked_markup={en_leaked}"
    )
    print(
        f"[Sorani Kurdish] skill={'on' if ku_skill_active else 'off'}"
        f" · result={'PASS' if ku_ok else 'FAIL'}"
    )
    print(f"  Customer: {KURDISH_UTTERANCE}")
    print(f"  Concierge: {ku_reply}")
    print(f"  kurdish_preserved={int(ku_kurdish_preserved)} · leaked_markup={ku_leaked}")

    print("=== Iraqi Dialect Eval Summary ===")
    print(f"Iraqi utterances evaluated: {len(utterances)}")
    print(
        "Forbidden characters (چ پ گ ژ ڤ ۆ ێ ڵ ڕ): "
        f"{total_forbidden} (target: 0)"
    )
    print(f"Iraqi dialect marker hits: {total_iraqi_hits}")
    breakdown = ", ".join(f"{marker}={drift_breakdown[marker]}" for marker in MSA_DRIFT_MARKERS)
    print(f"Stiff MSA drift hits: {total_drift_hits} ({breakdown})")
    print(f"leaked_markup_count: {total_leaked_markup} (target: 0)")
    print(f"english_fallback_count: {total_english_fallback} (target: 0)")
    print(f"empty_arabic_count: {total_empty_arabic} (target: 0)")
    print(f"gender_mix_count: {total_gender_mix} (target: 0)")
    print(f"garbled_tokens_count: {total_garbled} (target: 0)")
    print(f"english_regression_check: {'PASS' if en_ok else 'FAIL'}")
    print(f"sorani_kurdish_regression_check: {'PASS' if ku_ok else 'FAIL'}")

    passed = (
        total_forbidden == 0
        and total_drift_hits == 0
        and total_leaked_markup == 0
        and total_english_fallback == 0
        and total_empty_arabic == 0
        and total_gender_mix == 0
        and total_garbled == 0
        and en_ok
        and ku_ok
    )
    print(f"Verdict: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate the Iraqi Arabic Dialect & Tone Skill against the live LLM"
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help=(
            "Optional CSV of extra customer utterances (uses the text_iq column, "
            "filtering speaker == 'customer' when present; falls back to the first column)"
        ),
    )
    args = parser.parse_args()

    utterances = list(BUILTIN_UTTERANCES)
    if args.csv is not None:
        extra = _load_csv_messages(args.csv)
        print(f"Loaded {len(extra)} extra utterances from {args.csv}")
        utterances.extend(extra)

    return asyncio.run(run_eval(utterances))


if __name__ == "__main__":
    raise SystemExit(main())
