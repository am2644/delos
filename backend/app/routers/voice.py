import re

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..config import get_settings
from ..schemas import TranscribeResponse
from ..security import voice_rate_limit
from ..services.transcription_service import (
    TranscriptionNotConfiguredError,
    TranscriptionUpstreamError,
    transcribe_audio,
)

router = APIRouter(prefix="/voice", tags=["voice"])

_ALLOWED_EXACT_TYPES = {"video/webm", "video/mp4", "application/octet-stream"}


def _safe_filename(raw: str | None) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", (raw or "").strip())[:80].lstrip(".")
    return name or "audio.webm"


@router.post(
    "/transcribe",
    response_model=TranscribeResponse,
    dependencies=[Depends(voice_rate_limit)],
)
async def transcribe(file: UploadFile = File(...)):
    settings = get_settings()
    content_type = (file.content_type or "").lower()
    if not (content_type.startswith("audio/") or content_type in _ALLOWED_EXACT_TYPES):
        raise HTTPException(status_code=415, detail="Unsupported audio format")

    max_bytes = int(settings.stt_max_audio_bytes)
    content = await file.read(max_bytes + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Empty audio upload")
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail="Audio upload is too large")

    try:
        text = await transcribe_audio(
            content,
            _safe_filename(file.filename),
            file.content_type or "audio/webm",
        )
    except TranscriptionNotConfiguredError as exc:
        raise HTTPException(
            status_code=503, detail="Voice input is not available right now."
        ) from exc
    except TranscriptionUpstreamError as exc:
        raise HTTPException(
            status_code=502, detail="Voice transcription failed. Please try again."
        ) from exc

    return TranscribeResponse(text=text)
