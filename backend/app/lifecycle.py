"""Automatic lifecycle stages for leads (Module 3, FE-1: identify leads, automated follow-ups).

What moves a lead on its own (staff can still change any stage by hand):
  New inquiry  - first WhatsApp message from an unknown number          (contacts.ensure_record)
  Contacted    - staff reply to them, or EduGreet sends a follow-up
  Qualified    - they show real intent: how to enrol, start date, fee for a course, their qualification
  Lost         - they say they are not interested, or no reply after 2 follow-ups
  New again    - a lost lead writes again
  Enrolled     - the IQSF sync shows them as a student: the same record becomes a student (records.upsert_student)

Applicant stages (applied, documents pending, eligible ...) come later with the documents and eligibility modules.
Every automatic change is written to the record's history with the reason.
"""
import re
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import llm, settings_store
from .conversations import add_message, open_conversation
from .integrations import whatsapp
from .models import Conversation, ConversationMessage, Record, RecordEvent, now
from .records import add_event, set_stage

ACTOR = "EduGreet AI"
NOT_INTERESTED = re.compile(r"\b(not interested|no thanks|no thank you|stop messag\w*|unsubscribe|don'?t (contact|message)|"
                            r"wrong number|already (joined|enrolled) (somewhere|elsewhere|another))\b", re.I)
WANTS_TO_JOIN = re.compile(r"\b(enrol+(ment)?|admission|register|registration|sign me up|join|apply|application|"
                           r"start date|when (do|does|will) (the )?(classes?|course|batch|session) (start|begin)|"
                           r"next batch|seats?|how (can|do) i (pay|apply|join|register))\b", re.I)
QUALIFICATION = re.compile(r"\b(i (have )?(passed|completed|done|cleared)|my (result|marks|grades?) (is|are|was)|"
                           r"intermediate|a[- ]?levels?|o[- ]?levels?|b\.?com|bba|f\.?sc|i\.?com|matric|graduat\w+)\b", re.I)


def _short(text: str) -> str:
    return text if len(text) <= 80 else text[:77] + "..."


def _signal(text: str, history: str) -> tuple[str | None, str]:
    """('lost' | 'qualified' | None, reason). Rules first; the AI only for longer messages the rules miss."""
    if NOT_INTERESTED.search(text):
        return "lost", f"said “{_short(text)}”"
    if WANTS_TO_JOIN.search(text):
        return "qualified", f"asked “{_short(text)}”"
    if QUALIFICATION.search(text):
        return "qualified", f"shared their qualification: “{_short(text)}”"
    if len(text.split()) < 4 or not llm.online():
        return None, ""
    try:
        out = llm.generate_json(
            "A prospective student is messaging IQ School of Finance (a CA coaching institute) on WhatsApp. "
            "Decide if their LATEST message shows one of these:\n"
            "- qualified: clear intent to join (asks how to enrol, start dates, payment, seats), or shares their "
            "academic qualification so they can join\n"
            "- lost: clearly says they are not interested or have chosen another institute\n"
            "- none: anything else, including general questions about fees or teachers\n"
            'Return JSON {"signal": "qualified|lost|none", "reason": "under 12 words"}.\n\n'
            + (f"Conversation so far:\n{history}\n\n" if history else "") + f"LATEST MESSAGE: {text}",
            temperature=0.0)
    except llm.LLMUnavailable:
        return None, ""
    sig = out.get("signal")
    reason = str(out.get("reason") or "").strip().rstrip(".")
    return (sig, reason or "AI judged the message") if sig in ("qualified", "lost") else (None, "")


def on_inbound(db: Session, rec: Record, text: str, history: str = "") -> list[str]:
    """Called for every WhatsApp message from a lead. Returns steps for the simulator."""
    if rec.kind != "lead":
        return []
    steps = []
    if rec.stage == "lost":
        set_stage(db, rec, "new", ACTOR, reason="messaged again after being marked lost")
        steps.append("Lead stage: Lost → New inquiry (messaged again)")
    sig, reason = _signal(text, history)
    if sig == "lost" and rec.stage != "lost":
        old = rec.stage
        set_stage(db, rec, "lost", ACTOR, reason=reason)
        steps.append(f"Lead stage: {old} → Lost ({reason})")
    elif sig == "qualified" and rec.stage in ("new", "contacted"):
        old = rec.stage
        set_stage(db, rec, "qualified", ACTOR, reason=reason)
        steps.append(f"Lead stage: {old} → Qualified ({reason})")
    return steps


def on_staff_reply(db: Session, record_id: int | None, staff_name: str) -> None:
    rec = db.get(Record, record_id) if record_id else None
    if rec and rec.kind == "lead" and rec.stage == "new":
        set_stage(db, rec, "contacted", staff_name, reason=f"{staff_name} replied on WhatsApp")


# ---------- Automated follow-ups ----------

def _followup_text(rec: Record, n: int) -> str:
    name = "" if rec.name.startswith("WhatsApp ") else " " + rec.name.split()[0]
    about = rec.course_interest or "our CA courses"
    if n == 1:
        return (f"Hi{name}, this is IQ School of Finance. Just checking in on your question about {about}. "
                "Would you like help with fees, class timings or how to enrol? Reply here anytime.")
    return (f"Hi{name}, a last reminder from IQ School of Finance about {about}. If you would like to join later, "
            "just message us here and we will be happy to help.")


def _aware(dt):
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=now().tzinfo)


def run_followups(db: Session, at=None) -> dict:
    """Sends due follow-ups and marks silent leads as lost. Runs every minute; also from the Records page."""
    at = at or now()
    done = {"followups": 0, "lost": 0}
    if not settings_store.get(db, "followups_enabled"):
        return done
    first = timedelta(hours=float(settings_store.get(db, "followup_after_hours")))
    second = timedelta(hours=float(settings_store.get(db, "second_followup_after_hours")))
    give_up = timedelta(hours=float(settings_store.get(db, "lost_after_hours")))
    leads = db.scalars(select(Record).where(Record.kind == "lead", Record.stage.in_(["new", "contacted", "qualified"]),
                                            Record.phone.is_not(None))).all()
    for rec in leads:
        convs = db.scalars(select(Conversation).where(Conversation.record_id == rec.id,
                                                      Conversation.channel == "whatsapp")
                           .order_by(Conversation.id.desc())).all()
        if not convs or convs[0].status in ("escalated", "staff"):
            continue  # staff owe them a reply, or are talking to them: no automatic chasing
        last_in = _aware(db.scalar(select(func.max(ConversationMessage.created_at)).where(
            ConversationMessage.conversation_id.in_([c.id for c in convs]), ConversationMessage.sender == "user")))
        if not last_in:
            continue
        sent = db.scalars(select(RecordEvent).where(RecordEvent.record_id == rec.id, RecordEvent.kind == "followup",
                                                    RecordEvent.created_at > last_in)
                          .order_by(RecordEvent.created_at)).all()
        last_out = _aware(sent[-1].created_at) if sent else None
        if not sent and at - last_in >= first or len(sent) == 1 and at - last_out >= second:
            n = len(sent) + 1
            conv = open_conversation(db, "whatsapp", rec.phone, convs[0].department, convs[0].topic,
                                     record=rec, simulated=bool(convs[0].simulated), at=at)
            text = _followup_text(rec, n)
            add_message(db, conv, "ai", text, at=at)
            status = whatsapp.send(db, rec.phone, text, simulated=bool(conv.simulated))["status"]
            add_event(db, rec, "followup", f"Follow-up {n} sent on WhatsApp ({status})", ACTOR, at=at)
            if rec.stage == "new":
                set_stage(db, rec, "contacted", ACTOR, at=at, reason="EduGreet sent a follow-up")
            done["followups"] += 1
        elif len(sent) >= 2 and at - last_out >= give_up:
            set_stage(db, rec, "lost", ACTOR, at=at, reason="no reply after 2 follow-ups")
            done["lost"] += 1
    db.commit()
    return done
