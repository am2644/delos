"""Central application settings (pydantic-settings).

Every environment variable used by the backend is declared here. Values are read
from the process environment first, then from ``backend/.env`` (or the project
root ``.env``) when running locally.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

DEFAULT_DATABASE_URL = f"sqlite:///{(BACKEND_DIR / 'delos.db').as_posix()}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(PROJECT_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- Core ----
    database_url: str = DEFAULT_DATABASE_URL
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    agent_mode: Literal["llm", "mock"] = "llm"

    # ---- LLM ----
    llm_provider: Literal["openai", "anthropic"] = "openai"
    llm_base_url: Optional[str] = None
    llm_model: str = "gpt-4o-mini"
    llm_analyzer_model: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_temperature: float = 0.4

    # ---- Speech-to-text (voice input, OpenAI-compatible /audio/transcriptions) ----
    stt_base_url: str = "https://api.openai.com/v1"
    stt_api_key: Optional[str] = None
    stt_model: str = "gpt-4o-mini-transcribe"
    stt_timeout_seconds: float = 60.0
    stt_max_audio_bytes: int = 10 * 1024 * 1024

    # ---- Future phone channel (independent of web chat) ----
    gemini_api_key: str = ""
    gemini_live_model: str = "gemini-2.5-flash-native-audio-preview-12-2025"
    sip_domain: str = "voice.navaphone.com"
    sip_username: str = ""
    sip_password: str = ""
    sip_port: int = 5060
    sip_transport: str = "udp"
    voice_internal_api_key: str = ""

    # ---- Catalog retrieval (SQLite FTS5) ----
    rag_top_k: int = 3

    # ---- Admin / notifications ----
    admin_username: str = "admin"
    admin_password: str = "delos2026"
    admin_session_secret: Optional[str] = None
    admin_session_ttl_hours: int = 24
    admin_api_key: Optional[str] = None
    admin_webhook_url: Optional[str] = None
    admin_notify_intent_threshold: int = 75
    webhook_timeout_seconds: float = 3.0

    # ---- Agent limits / security ----
    max_tool_iterations: int = 4
    history_messages_limit: int = 12
    rate_limit_per_minute: int = 60
    max_tokens_per_session: int = 150000
    max_turns_per_session: int = 25
    max_user_message_chars: int = 1500

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_configured(self) -> bool:
        if self.llm_provider == "anthropic":
            return bool(self.llm_api_key)
        return bool(self.llm_api_key or self.llm_base_url)

    @property
    def analyzer_model_name(self) -> str:
        return self.llm_analyzer_model or self.llm_model

    @property
    def stt_configured(self) -> bool:
        return bool(self.stt_api_key and self.stt_base_url)

    @property
    def using_default_admin_credentials(self) -> bool:
        return self.admin_username == "admin" and self.admin_password == "delos2026"


@lru_cache
def get_settings() -> Settings:
    return Settings()
