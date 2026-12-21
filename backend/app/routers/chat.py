import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent.guardrails import message_too_long_message
from ..config import get_settings
from ..database import get_db
from ..models import ChatMessage
from ..schemas import ChatHistoryOut, ChatMessageOut, ChatRequest, ChatResponse
from ..security import chat_rate_limit
from ..services.agent_service import get_agent_service
from ..services.reply_style import get_arabic_reply_style
from ..validation import validate_session_id

router = APIRouter(prefix="/chat", tags=["chat"])


def _parse_meta(metadata_json: str | None) -> dict:
    if not metadata_json:
        return {}
    try:
        data = json.loads(metadata_json)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def _public_cards(meta: dict) -> list[dict]:
    """Whitelist only public card data — never leak internal agent state (e.g. ``awaiting``)."""
    cards = meta.get("cards")
    return cards if isinstance(cards, list) else []


@router.post("", response_model=ChatResponse, dependencies=[Depends(chat_rate_limit)])
async def send_message(payload: ChatRequest, db: Session = Depends(get_db)):
    session_id = payload.session_id
    settings = get_settings()
    max_chars = int(settings.max_user_message_chars)
    if max_chars > 0 and len(payload.message) > max_chars:
        raise HTTPException(
            status_code=400,
            detail=message_too_long_message(
                max_chars, payload.language, get_arabic_reply_style(db)
            ),
        )

    user_msg = ChatMessage(session_id=session_id, role="user", content=payload.message)
    db.add(user_msg)
    db.commit()

    agent = get_agent_service(db=db, language=payload.language)
    result = await agent.process_message(
        session_id,
        payload.message,
        locale=payload.language,
        channel="web",
    )

    meta: dict = {"cards": [card.model_dump(mode="json") for card in result.cards]}
    if result.awaiting:
        meta["awaiting"] = result.awaiting
    if result.session_limit_reached:
        meta["session_limit_reached"] = True
    assistant_msg = ChatMessage(
        session_id=session_id,
        role="assistant",
        content=result.reply,
        metadata_json=json.dumps(meta, ensure_ascii=False),
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return ChatResponse(
        session_id=session_id,
        reply=result.reply,
        cards=result.cards,
        lead=result.lead,
        session_limit_reached=result.session_limit_reached,
        created_at=assistant_msg.created_at,
    )


@router.get("/{session_id}", response_model=ChatHistoryOut)
def get_history(session_id: str, db: Session = Depends(get_db)):
    try:
        canonical_session_id = validate_session_id(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    messages = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == canonical_session_id)
        .order_by(ChatMessage.id)
    ).all()
    out = []
    for msg in messages:
        meta = _parse_meta(msg.metadata_json)
        out.append(
            ChatMessageOut(
                id=msg.id,
                role=msg.role,
                content=msg.content,
                cards=_public_cards(meta),
                created_at=msg.created_at,
            )
        )
    return ChatHistoryOut(session_id=canonical_session_id, messages=out)
