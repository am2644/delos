"""Speech-to-text via an OpenAI-compatible ``/audio/transcriptions`` gateway."""

from __future__ import annotations

import logging

import httpx

from ..config import get_settings

logger = logging.getLogger(__name__)


class TranscriptionNotConfiguredError(Exception):
    """Raised when no speech-to-text credentials are configured."""


class TranscriptionUpstreamError(Exception):
    """Raised when the upstream transcription provider fails."""


async def transcribe_audio(content: bytes, filename: str, content_type: str) -> str:
    settings = get_settings()
    if not settings.stt_configured:
        raise TranscriptionNotConfiguredError("Speech-to-text is not configured")

    url = f"{settings.stt_base_url.rstrip('/')}/audio/transcriptions"
    try:
        async with httpx.AsyncClient(timeout=settings.stt_timeout_seconds) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.stt_api_key}"},
                data={"model": settings.stt_model, "response_format": "json"},
                files={"file": (filename, content, content_type)},
            )
    except httpx.HTTPError as exc:
        logger.warning("Speech-to-text request failed: %s", exc)
        raise TranscriptionUpstreamError("Speech-to-text provider is unreachable") from exc

    if response.status_code >= 400:
        logger.warning(
            "Speech-to-text provider returned %s: %s",
            response.status_code,
            response.text[:500],
        )
        raise TranscriptionUpstreamError(
            f"Speech-to-text provider returned {response.status_code}"
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise TranscriptionUpstreamError("Speech-to-text provider returned invalid JSON") from exc
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str):
        raise TranscriptionUpstreamError("Speech-to-text provider returned no text")
    return text.strip()
