"""Session-scoped read access to persisted chat messages."""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ChatMessage


class ScopedConversationRepo:
    def __init__(self, db: Session, session_id: str):
        if not session_id or not isinstance(session_id, str):
            raise ValueError("ScopedConversationRepo requires a non-empty session_id")
        self._db = db
        self._session_id = session_id

    def recent_messages(
        self,
        limit: int = 12,
        exclude_trailing_user_message: str | None = None,
    ) -> list[ChatMessage]:
        rows = list(
            self._db.scalars(
                select(ChatMessage)
                .where(ChatMessage.session_id == self._session_id)
                .order_by(ChatMessage.id.desc())
                .limit(max(limit + 2, 2))
            ).all()
        )
        rows.reverse()
        if (
            exclude_trailing_user_message is not None
            and rows
            and rows[-1].role == "user"
            and rows[-1].content == exclude_trailing_user_message
        ):
            rows.pop()
        return rows[-max(limit, 0):] if limit > 0 else []

    def last_assistant_metadata(self) -> dict:
        msg = self._db.scalar(
            select(ChatMessage)
            .where(ChatMessage.session_id == self._session_id, ChatMessage.role == "assistant")
            .order_by(ChatMessage.id.desc())
            .limit(1)
        )
        if not msg or not msg.metadata_json:
            return {}
        try:
            data = json.loads(msg.metadata_json)
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}
