"""WhatsApp channel API (Module 1) and its routing step (Module 2).

- /whatsapp/simulate  staff send a message as if it came from WhatsApp (Channel Simulator)
- /whatsapp/thread    the simulator's live view of a conversation, including staff replies
- /whatsapp/webhook   Meta's webhook, ready for when the real WhatsApp number is connected

Both the simulator and the webhook use the same pipeline in app/whatsapp_agent.py.
"""
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import whatsapp_agent
from ..config import settings
from ..contacts import identify, normalize_phone
from ..conversations import conv_out
from ..database import SessionLocal, get_db
from ..integrations import whatsapp
from ..models import Conversation, Escalation, User
from ..security import require

router = APIRouter(prefix="/api/channels", tags=["channels"])
log = logging.getLogger("edugreet.channels")



class SimMessage(BaseModel):
    from_number: str = Field(pattern=r"^\+?\d{10,15}$")
    text: str = Field(min_length=1, max_length=1000)


@router.get("/whatsapp/status")
def status(staff: User = Depends(require("conversations:create"))):
    return {"mode": whatsapp.mode(), "webhook": "/api/channels/whatsapp/webhook"}


@router.post("/whatsapp/simulate")
def simulate(msg: SimMessage, staff: User = Depends(require("conversations:create")), db: Session = Depends(get_db)):
    return whatsapp_agent.handle_incoming(db, msg.from_number, msg.text, simulated=True)


@router.get("/whatsapp/thread")
def thread(phone: str = Query(pattern=r"^\+?\d{10,15}$"), staff: User = Depends(require("conversations:create")),
           db: Session = Depends(get_db)):
    """Who this number belongs to, and its latest simulated conversation (polled by the simulator)."""
    number = normalize_phone(phone)
    conv = db.scalar(select(Conversation).where(Conversation.channel == "whatsapp", Conversation.contact == number,
                                                Conversation.simulated.is_(True))
                     .order_by(Conversation.id.desc()).limit(1))
    esc = None
    if conv:
        for e in db.scalars(select(Escalation).where(Escalation.contact == number).order_by(Escalation.id.desc())):
            if (e.context or {}).get("conversation_id") == conv.id:
                esc = {"id": e.id, "status": e.status, "reason": e.reason}
                break
    return {"number": number, "contact": identify(db, number).out(), "mode": whatsapp.mode(),
            "conversation": conv_out(db, conv, full=True) if conv else None, "escalation": esc}


# ---------- Meta webhook (used once the real WhatsApp number is connected) ----------

@router.get("/whatsapp/webhook", response_class=PlainTextResponse)
def verify_webhook(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
                   challenge: str = Query("", alias="hub.challenge")):
    """Meta calls this once when the webhook is registered."""
    if mode == "subscribe" and settings.whatsapp_verify_token and token == settings.whatsapp_verify_token:
        return challenge
    raise HTTPException(403, "Verification failed")


def _process(messages: list[dict]):
    with SessionLocal() as db:
        for m in messages:
            try:
                whatsapp_agent.handle_incoming(db, m["from"], m["text"], name=m.get("name"), simulated=False)
            except Exception:  # one bad message must not stop the others
                db.rollback()
                log.exception("WhatsApp message %s could not be handled", m.get("id"))


@router.post("/whatsapp/webhook")
async def receive_webhook(request: Request, background: BackgroundTasks):
    raw = await request.body()
    if not whatsapp.signature_ok(raw, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(403, "Invalid signature")
    messages = whatsapp.parse_webhook(json.loads(raw or b"{}"))
    if messages:
        background.add_task(_process, messages)  # Meta wants a fast 200; the answer is sent afterwards
    return {"received": len(messages)}
