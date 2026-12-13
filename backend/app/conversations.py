"""Voice and WhatsApp conversations (Module 3): one place for every transcript.

Each conversation belongs to a department (decided from what the user asked), so staff only see the
conversations of their own department. Opening a transcript is written to the audit log.
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Conversation, ConversationMessage, Escalation, Record, now

DEPT_FOR_INTENT = {"general_info": "Admissions", "personal_data": "Accounts", "exam_study": "Academics",
                   "human_request": "Student Support"}


def _aware(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=now().tzinfo)


def current_conversation(db: Session, channel: str, contact: str, simulated: bool = False, at=None) -> Conversation | None:
    """The contact's open conversation if it was active in the last 24 hours."""
    at = at or now()
    conv = db.scalar(select(Conversation).where(Conversation.channel == channel, Conversation.contact == contact,
                                                Conversation.simulated == simulated, Conversation.status != "closed")
                     .order_by(Conversation.id.desc()).limit(1))
    return conv if conv and _aware(conv.last_at) >= at - timedelta(hours=24) else None


def open_conversation(db: Session, channel: str, contact: str, department: str, topic: str,
                      name: str | None = None, at=None, record: Record | None = None,
                      simulated: bool = False) -> Conversation:
    """Continues the contact's conversation from the last 24 hours, or starts a new one."""
    at = at or now()
    conv = current_conversation(db, channel, contact, simulated, at)
    if conv:
        if record and not conv.record_id:
            conv.record_id, conv.contact_name = record.id, conv.contact_name or record.name
        return conv
    rec = record or db.scalar(select(Record).where(Record.phone == contact))
    conv = Conversation(channel=channel, contact=contact, contact_name=name or (rec.name if rec else None),
                        record_id=rec.id if rec else None, department=department, topic=topic[:200],
                        started_at=at, last_at=at, simulated=simulated)
    db.add(conv)
    db.flush()
    return conv


def add_message(db: Session, conv: Conversation, sender: str, text: str, name: str | None = None, at=None,
                meta: dict | None = None):
    at = at or now()
    db.add(ConversationMessage(conversation_id=conv.id, sender=sender, sender_name=name, text=text, created_at=at,
                               meta=meta))
    conv.last_at = at


def conv_out(db: Session, c: Conversation, full: bool = False) -> dict:
    msgs = db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == c.id)
                      .order_by(ConversationMessage.id)).all()
    named = c.contact_name and c.contact_name.strip() not in (f"WhatsApp {c.contact}", c.contact, f"Voice {c.contact}")
    out = {"id": c.id, "channel": c.channel, "simulated": bool(c.simulated), "contact": c.contact,
           "name": c.contact_name if named else (c.contact or "Unknown caller"), "named": bool(named),
           "record_id": c.record_id, "department": c.department, "topic": c.topic, "status": c.status,
           "duration_sec": c.duration_sec, "started_at": c.started_at.isoformat(), "last_at": c.last_at.isoformat(),
           "messages": len(msgs), "preview": msgs[-1].text[:140] if msgs else ""}
    if full:
        out["transcript"] = [{"id": m.id, "sender": m.sender, "name": m.sender_name, "text": m.text,
                              "at": m.created_at.isoformat(), "meta": m.meta} for m in msgs]
        out["escalations"] = [{"id": e.id, "status": e.status, "reason": e.reason}
                              for e in db.scalars(select(Escalation).where(Escalation.contact == c.contact))
                              if (e.context or {}).get("conversation_id") == c.id]
    return out
