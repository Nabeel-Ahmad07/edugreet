"""Conversation dashboard API (Module 3): voice and WhatsApp transcripts, search, filters, access control."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..conversations import conv_out
from ..database import get_db
from ..models import Conversation, ConversationMessage, User
from ..security import is_scoped, require

router = APIRouter(prefix="/api/staff/conversations", tags=["conversations"])


def scoped(q, user: User):
    return q.where(Conversation.department == user.department) if is_scoped(user) else q


@router.get("")
def list_conversations(channel: str | None = None, q: str | None = None, date_from: date | None = None,
                       date_to: date | None = None, status: str | None = None, department: str | None = None,
                       user: User = Depends(require("conversations:view")), db: Session = Depends(get_db)):
    query = scoped(select(Conversation), user)
    if channel:
        query = query.where(Conversation.channel == channel)
    if status:
        query = query.where(Conversation.status == status)
    if department and not is_scoped(user):
        query = query.where(Conversation.department == department)
    if date_from:
        query = query.where(Conversation.started_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.where(Conversation.started_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    if q and q.strip():
        like = f"%{q.strip()}%"
        in_text = select(ConversationMessage.conversation_id).where(ConversationMessage.text.ilike(like))
        query = query.where(or_(Conversation.contact_name.ilike(like), Conversation.contact.ilike(like),
                                Conversation.topic.ilike(like), Conversation.id.in_(in_text)))
    rows = db.scalars(query.order_by(Conversation.last_at.desc()).limit(300)).all()
    return {"scope": user.department if is_scoped(user) else "All departments",
            "items": [conv_out(db, c) for c in rows]}


@router.get("/{conv_id}")
def get_conversation(conv_id: int, user: User = Depends(require("conversations:view")), db: Session = Depends(get_db)):
    c = db.get(Conversation, conv_id)
    if not c:
        raise HTTPException(404, "Conversation not found")
    if is_scoped(user) and c.department != user.department:
        audit(db, user, "conversation_viewed", f"conversation:{conv_id}", "denied",
              {"reason": "other department", "department": c.department})
        raise HTTPException(403, "This conversation belongs to another department")
    audit(db, user, "conversation_viewed", f"conversation:{conv_id}",
          detail={"channel": c.channel, "contact": c.contact})
    return conv_out(db, c, full=True)
