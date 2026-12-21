"""Chat-model factory supporting OpenAI, Anthropic, and OpenAI-compatible gateways.

``set_chat_model_factory`` is a small injection hook used by the offline test
suite to substitute a deterministic fake ``BaseChatModel`` without any network.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from langchain_core.language_models.chat_models import BaseChatModel

from ..config import Settings

logger = logging.getLogger(__name__)

_chat_model_factory: Optional[Callable[[str, Optional[float]], BaseChatModel]] = None


def set_chat_model_factory(
    factory: Optional[Callable[[str, Optional[float]], BaseChatModel]],
) -> None:
    global _chat_model_factory
    _chat_model_factory = factory


def build_chat_model(
    settings: Settings,
    model_name: str | None = None,
    temperature: float | None = None,
) -> BaseChatModel:
    resolved_model = model_name or settings.llm_model
    resolved_temperature = settings.llm_temperature if temperature is None else temperature

    if _chat_model_factory is not None:
        return _chat_model_factory(resolved_model, resolved_temperature)

    if settings.llm_provider == "anthropic":
        if not settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY is required for the anthropic provider")
        from langchain_anthropic import ChatAnthropic

        kwargs: dict = {
            "model": resolved_model,
            "api_key": settings.llm_api_key,
            "temperature": resolved_temperature,
            "max_tokens": 2048,
        }
        if settings.llm_base_url:
            kwargs["anthropic_api_url"] = settings.llm_base_url
        return ChatAnthropic(**kwargs)

    from langchain_openai import ChatOpenAI

    api_key = settings.llm_api_key or ("not-needed" if settings.llm_base_url else None)
    if not api_key:
        raise RuntimeError("LLM_API_KEY (or LLM_BASE_URL) is required for the openai provider")
    kwargs = {
        "model": resolved_model,
        "api_key": api_key,
        "temperature": resolved_temperature,
    }
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    return ChatOpenAI(**kwargs)
