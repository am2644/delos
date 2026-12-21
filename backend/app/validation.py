"""Pure validation helpers (no FastAPI imports, safe for the channel-agnostic agent)."""

import uuid


def validate_session_id(value: str) -> str:
    """Validate and canonicalize a UUIDv4 session id.

    Raises ``ValueError`` when the value is not a syntactically valid UUIDv4.
    """
    if not isinstance(value, str):
        raise ValueError("session_id must be a valid UUIDv4")
    candidate = value.strip()
    try:
        parsed = uuid.UUID(candidate)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("session_id must be a valid UUIDv4") from exc
    if parsed.version != 4:
        raise ValueError("session_id must be a valid UUIDv4")
    return str(parsed)
