"""Offline tests for the push-to-talk transcription endpoint."""

from __future__ import annotations

import pytest

from app.services import transcription_service


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json payload")
        return self._payload


class _FakeAsyncClient:
    requests: list[dict] = []
    response = _FakeResponse(payload={"text": "show me lube kitchens"})

    def __init__(self, timeout=None):
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def post(self, url, **kwargs):
        type(self).requests.append({"url": url, "timeout": self.timeout, **kwargs})
        return type(self).response


@pytest.fixture()
def fake_stt(monkeypatch, settings_env):
    _FakeAsyncClient.requests = []
    _FakeAsyncClient.response = _FakeResponse(payload={"text": "  show me lube kitchens  "})
    settings_env(STT_API_KEY="test-key", STT_BASE_URL="https://stt.example.test/v1")
    monkeypatch.setattr(transcription_service.httpx, "AsyncClient", _FakeAsyncClient)
    return _FakeAsyncClient


def _upload(client):
    return client.post(
        "/api/voice/transcribe",
        files={"file": ("voice.webm", b"fake-audio-bytes", "audio/webm")},
    )


def test_transcribe_forwards_audio_and_returns_text(client, fake_stt):
    response = _upload(client)
    assert response.status_code == 200
    assert response.json() == {"text": "show me lube kitchens"}

    request = fake_stt.requests[-1]
    assert request["url"] == "https://stt.example.test/v1/audio/transcriptions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["data"]["model"] == "gpt-4o-mini-transcribe"
    assert request["data"]["response_format"] == "json"
    filename, content, content_type = request["files"]["file"]
    assert filename == "voice.webm"
    assert content == b"fake-audio-bytes"
    assert content_type == "audio/webm"


def test_transcribe_without_config_returns_503(client, settings_env):
    settings_env(STT_API_KEY="", STT_BASE_URL="")
    response = _upload(client)
    assert response.status_code == 503


def test_transcribe_upstream_error_returns_502(client, fake_stt):
    fake_stt.response = _FakeResponse(status_code=401, text="unauthorized")
    response = _upload(client)
    assert response.status_code == 502


def test_transcribe_sanitizes_upload_filename(client, fake_stt):
    response = client.post(
        "/api/voice/transcribe",
        files={"file": ("../../evil name!.webm", b"abc", "audio/webm")},
    )
    assert response.status_code == 200
    filename, _, _ = fake_stt.requests[-1]["files"]["file"]
    assert filename.endswith(".webm")
    assert "/" not in filename and " " not in filename


def test_transcribe_rejects_unsupported_type(client, fake_stt):
    response = client.post(
        "/api/voice/transcribe",
        files={"file": ("voice.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 415


def test_transcribe_rejects_empty_audio(client, fake_stt):
    response = client.post(
        "/api/voice/transcribe",
        files={"file": ("voice.webm", b"", "audio/webm")},
    )
    assert response.status_code == 400


def test_transcribe_rejects_oversized_audio(client, fake_stt, settings_env):
    settings_env(STT_MAX_AUDIO_BYTES="8")
    response = _upload(client)
    assert response.status_code == 413
