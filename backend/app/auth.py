"""Signed httpOnly-cookie admin authentication (stdlib-only HMAC-SHA256 sessions)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional

from fastapi import Header, HTTPException, Request, Response

from .config import Settings, get_settings

SESSION_COOKIE_NAME = "delos_admin_session"

# Random per-process fallback when ADMIN_SESSION_SECRET is not configured (local dev only).
_DEV_SESSION_SECRET = secrets.token_hex(32)


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _session_secret(settings: Settings) -> bytes:
    secret = settings.admin_session_secret or _DEV_SESSION_SECRET
    return secret.encode("utf-8")


def create_session_token(
    username: str, settings: Settings, now: Optional[float] = None
) -> str:
    issued = int(time.time() if now is None else now)
    payload = {
        "sub": username,
        "iat": issued,
        "exp": issued + max(1, int(settings.admin_session_ttl_hours)) * 3600,
        "nonce": secrets.token_hex(8),
    }
    payload_b64 = _b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        _session_secret(settings), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{payload_b64}.{_b64encode(signature)}"


def verify_session_token(
    token: Optional[str], settings: Settings, now: Optional[float] = None
) -> Optional[dict]:
    if not token or "." not in token:
        return None
    payload_b64, signature_b64 = token.rsplit(".", 1)
    expected = hmac.new(
        _session_secret(settings), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        provided = _b64decode(signature_b64)
    except Exception:  # noqa: BLE001 - malformed token means unauthenticated
        return None
    if not hmac.compare_digest(provided, expected):
        return None
    try:
        payload = json.loads(_b64decode(payload_b64))
    except Exception:  # noqa: BLE001 - malformed payload means unauthenticated
        return None
    if not isinstance(payload, dict):
        return None
    current = time.time() if now is None else now
    expires_at = payload.get("exp")
    if not isinstance(expires_at, (int, float)) or expires_at < current:
        return None
    if payload.get("sub") != settings.admin_username:
        return None
    return payload


def verify_credentials(username: str, password: str, settings: Settings) -> bool:
    user_ok = hmac.compare_digest(
        username.encode("utf-8"), settings.admin_username.encode("utf-8")
    )
    pass_ok = hmac.compare_digest(
        password.encode("utf-8"), settings.admin_password.encode("utf-8")
    )
    return user_ok and pass_ok


def _is_secure_request(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    host = request.url.hostname or ""
    return host not in ("localhost", "127.0.0.1", "testserver", "::1")


def set_session_cookie(
    response: Response, token: str, request: Request, settings: Settings
) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=_is_secure_request(request),
        max_age=max(1, int(settings.admin_session_ttl_hours)) * 3600,
        path="/",
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_is_secure_request(request),
    )


def _valid_api_key(provided: Optional[str], settings: Settings) -> bool:
    expected = settings.admin_api_key
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


async def require_admin(
    request: Request,
    x_admin_api_key: Optional[str] = Header(default=None, alias="X-Admin-API-Key"),
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> str:
    """FastAPI dependency: valid session cookie, or API key when configured.

    Returns the authenticated admin username. Raises ``401`` otherwise.
    """
    settings = get_settings()
    payload = verify_session_token(request.cookies.get(SESSION_COOKIE_NAME), settings)
    if payload is not None:
        return str(payload.get("sub") or settings.admin_username)
    for header_value in (x_admin_api_key, x_admin_key):
        if _valid_api_key(header_value, settings):
            return settings.admin_username
    raise HTTPException(status_code=401, detail="Authentication required")
