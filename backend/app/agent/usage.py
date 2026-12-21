"""Token-usage extraction helpers for LLM responses (zero FastAPI imports).

Real providers expose token counts on ``AIMessage.usage_metadata`` (LangChain
normalized) or inside ``response_metadata`` (OpenAI ``token_usage`` / Anthropic
``usage``). When metadata is absent we fall back to a deterministic
``len(text) // 4`` estimate so session budgets still advance.
"""

from __future__ import annotations

from typing import Any, Optional


def _to_int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _from_usage_dict(usage: Any) -> Optional[int]:
    if not isinstance(usage, dict):
        return None
    total = _to_int(usage.get("total_tokens"))
    if total is not None and total > 0:
        return total
    input_tokens = _to_int(usage.get("input_tokens"))
    if input_tokens is None:
        input_tokens = _to_int(usage.get("prompt_tokens"))
    output_tokens = _to_int(usage.get("output_tokens"))
    if output_tokens is None:
        output_tokens = _to_int(usage.get("completion_tokens"))
    combined = (input_tokens or 0) + (output_tokens or 0)
    return combined if combined > 0 else None


def extract_usage_tokens_from_message(message: Any) -> Optional[int]:
    """Return actual input+output token count from message metadata, if present."""
    if message is None:
        return None
    usage_metadata = getattr(message, "usage_metadata", None)
    tokens = _from_usage_dict(usage_metadata)
    if tokens is not None:
        return tokens
    response_metadata = getattr(message, "response_metadata", None)
    if isinstance(response_metadata, dict):
        for key in ("token_usage", "usage", "usage_metadata"):
            tokens = _from_usage_dict(response_metadata.get(key))
            if tokens is not None:
                return tokens
        tokens = _from_usage_dict(response_metadata)
        if tokens is not None:
            return tokens
    return None


def estimate_tokens_from_text(text: Any) -> int:
    if not text:
        return 0
    return max(0, len(str(text)) // 4)


def tokens_from_llm_result(result: Any, fallback_text: str = "") -> int:
    """Extract tokens from a raw LLM result (message or include_raw dict)."""
    candidate = result
    if isinstance(result, dict):
        raw = result.get("raw")
        if raw is not None:
            candidate = raw
        elif "content" in result:
            candidate = result.get("content")
    tokens = extract_usage_tokens_from_message(candidate)
    if tokens is not None:
        return tokens
    if candidate is not None and not isinstance(candidate, (dict, str)):
        content = getattr(candidate, "content", None)
        if content and not fallback_text:
            fallback_text = content if isinstance(content, str) else str(content)
    return estimate_tokens_from_text(fallback_text)
