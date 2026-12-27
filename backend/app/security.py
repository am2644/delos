"""API security helpers: optional admin key and a lightweight in-memory rate limiter."""

from __future__ import annotations

import hmac
import threading
import time
from collections import deque

from fastapi import Header, HTTPException, Request

from .config import get_settings

# ---------------------------------------------------------------------------
# In-memory sliding-window rate limiter (per IP, per scope)
# ---------------------------------------------------------------------------


class SlidingWindowRateLimiter:
    def __init__(self, limit: int, window_seconds: float = 60.0):
        self.limit = max(1, int(limit))
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(current)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_limiters: dict[str, SlidingWindowRateLimiter] = {}
_limiters_lock = threading.Lock()


def _get_limiter(scope: str) -> SlidingWindowRateLimiter:
    limit = get_settings().rate_limit_per_minute
    cache_key = f"{scope}:{limit}"
    with _limiters_lock:
        limiter = _limiters.get(cache_key)
        if limiter is None:
            limiter = SlidingWindowRateLimiter(limit)
            _limiters[cache_key] = limiter
        return limiter


def reset_rate_limiters() -> None:
    with _limiters_lock:
        for limiter in _limiters.values():
            limiter.reset()


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def rate_limit_dependency(scope: str):
    async def dependency(request: Request) -> None:
        limiter = _get_limiter(scope)
        if not limiter.allow(_client_ip(request)):
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a moment and try again.",
            )

    return dependency


chat_rate_limit = rate_limit_dependency("chat")
estimate_rate_limit = rate_limit_dependency("estimate")
voice_rate_limit = rate_limit_dependency("voice")


# ---------------------------------------------------------------------------
# Optional admin API key
# ---------------------------------------------------------------------------


async def require_admin_key(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Enforce ``X-Admin-Key`` only when ``ADMIN_API_KEY`` is configured.

    Local development stays frictionless when the setting is unset; as soon as
    a key is configured every admin/CRM endpoint requires a matching header.
    """
    expected = get_settings().admin_api_key
    if not expected:
        return
    if not x_admin_key or not hmac.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
