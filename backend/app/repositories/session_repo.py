"""Session-scoped persistent usage tracking (tokens + turn count)."""

from sqlalchemy.orm import Session

from ..models import SessionUsage


class ScopedSessionRepo:
    def __init__(self, db: Session, session_id: str):
        if not session_id or not isinstance(session_id, str):
            raise ValueError("ScopedSessionRepo requires a non-empty session_id")
        self._db = db
        self._session_id = session_id

    def _get_or_create(self) -> SessionUsage:
        usage = self._db.get(SessionUsage, self._session_id)
        if usage is None:
            usage = SessionUsage(
                session_id=self._session_id,
                tokens_used=0,
                turn_count=0,
            )
            self._db.add(usage)
        return usage

    def get_usage(self) -> tuple[int, int]:
        usage = self._db.get(SessionUsage, self._session_id)
        if usage is None:
            return 0, 0
        return int(usage.tokens_used or 0), int(usage.turn_count or 0)

    def add_tokens(self, tokens: int) -> None:
        amount = int(tokens or 0)
        if amount <= 0:
            return
        usage = self._get_or_create()
        usage.tokens_used = int(usage.tokens_used or 0) + amount
        self._db.add(usage)
        self._db.commit()

    def increment_turn(self, count: int = 1) -> None:
        amount = max(1, int(count or 1))
        usage = self._get_or_create()
        usage.turn_count = int(usage.turn_count or 0) + amount
        self._db.add(usage)
        self._db.commit()
