"""Lead, applicant and student records API (Module 4): list, detail with history, update, export."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import payments as pay
from ..audit import audit
from ..contacts import normalize_phone
from ..conversations import conv_out
from ..database import get_db
from ..models import Conversation, Escalation, Invoice, Payment, Record, RecordEvent, User, now
from ..pdf import table_csv, table_pdf
from ..records import DEPARTMENT_FOR, STAGE_LABEL, STAGES, add_event, set_stage
from ..security import has, is_scoped, require

CHANNEL_NAME = {"whatsapp": "WhatsApp", "voice": "Voice call"}
router = APIRouter(prefix="/api/staff/records", tags=["records"])


def record_out(r: Record) -> dict:
    return {"id": r.id, "kind": r.kind, "stage": r.stage, "stage_label": STAGE_LABEL.get(r.stage, r.stage),
            "name": r.name, "email": r.email, "phone": r.phone, "course_interest": r.course_interest,
            "source": r.source, "department": r.department, "eligibility": r.eligibility,
            "student_id": r.iqsf_student_id, "notes": r.notes, "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat()}


def _scope(user: User) -> str:
    if not is_scoped(user):
        return "All departments"
    return "Admissions and Student Support" if user.department == "Admissions" else user.department


def _sees(user: User, r: Record) -> bool:
    """Staff see their own department's records. Admissions also sees enrolled students, read-only."""
    return (not is_scoped(user) or r.department == user.department
            or (user.department == "Admissions" and r.kind == "student"))


def _query(user: User, kind: str | None, stage: str | None, q: str | None):
    query = select(Record)
    if is_scoped(user):
        mine = Record.department == user.department
        query = query.where(or_(mine, Record.kind == "student") if user.department == "Admissions" else mine)
    if kind:
        query = query.where(Record.kind == kind)
    if stage:
        query = query.where(Record.stage == stage)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Record.name.ilike(like), Record.phone.ilike(like), Record.email.ilike(like),
                                Record.iqsf_student_id.ilike(like), Record.course_interest.ilike(like)))
    return query.order_by(Record.updated_at.desc())


def own_record(db: Session, user: User, record_id: int, action: str) -> Record:
    r = db.get(Record, record_id)
    if not r:
        raise HTTPException(404, "Record not found")
    allowed = _sees(user, r)
    if action == "record_updated" and is_scoped(user):
        allowed = r.department == user.department
    if not allowed:
        audit(db, user, action, f"record:{record_id}", "denied", {"reason": "other department"})
        raise HTTPException(403, "This record belongs to another department")
    return r


@router.get("")
def list_records(kind: str | None = None, stage: str | None = None, q: str | None = None,
                 user: User = Depends(require("records:view")), db: Session = Depends(get_db)):
    rows = db.scalars(_query(user, kind, stage, q).limit(500)).all()
    counts = {k: 0 for k in STAGES}
    for r in db.scalars(_query(user, None, None, None)).all():
        counts[r.kind] += 1
    return {"scope": _scope(user), "counts": counts,
            "stages": {k: [{"value": s, "label": STAGE_LABEL[s]} for s in v] for k, v in STAGES.items()},
            "can_update": has(db, user, "records:update"), "can_create": has(db, user, "records:create"),
            "can_export": has(db, user, "records:export"), "items": [record_out(r) for r in rows]}


@router.get("/export")
def export_records(format: str = "csv", kind: str | None = None, stage: str | None = None, q: str | None = None,
                   user: User = Depends(require("records:export")), db: Session = Depends(get_db)):
    rows = db.scalars(_query(user, kind, stage, q)).all()
    cols = ["Name", "Type", "Stage", "Course", "Phone", "Email", "Student ID", "Source", "Eligibility", "Department",
            "Updated"]
    data = [[r.name, r.kind, STAGE_LABEL.get(r.stage, r.stage), r.course_interest or "", r.phone or "", r.email or "",
             r.iqsf_student_id or "", r.source, r.eligibility or "", r.department, r.updated_at.strftime("%Y-%m-%d")]
            for r in rows]
    audit(db, user, "records_exported", "records", detail={"format": format, "rows": len(data), "kind": kind})
    stamp = now().strftime("%Y%m%d")
    if format == "pdf":
        scope = _scope(user)
        body = table_pdf("EduGreet records", f"{len(data)} record(s) · {scope} · exported by {user.username} "
                                             f"on {now():%Y-%m-%d %H:%M} UTC", cols, data)
        return Response(body, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="records-{stamp}.pdf"'})
    return Response(table_csv(cols, data), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="records-{stamp}.csv"'})


@router.post("/followups/run")
def run_followups(user: User = Depends(require("records:update")), db: Session = Depends(get_db)):
    """Sends lead follow-ups that are due now (the same check also runs every minute)."""
    from .. import lifecycle, settings_store

    done = lifecycle.run_followups(db)
    audit(db, user, "lead_followups_run", "records", detail=done)
    return {**done, "enabled": settings_store.get(db, "followups_enabled")}


@router.get("/{record_id}")
def get_record(record_id: int, user: User = Depends(require("records:view")), db: Session = Depends(get_db)):
    r = own_record(db, user, record_id, "record_viewed")
    audit(db, user, "record_viewed", f"record:{record_id}", detail={"kind": r.kind})
    events = db.scalars(select(RecordEvent).where(RecordEvent.record_id == r.id).order_by(RecordEvent.created_at)).all()
    convs = db.scalars(select(Conversation).where(or_(Conversation.record_id == r.id, Conversation.contact == (r.phone or "-")))
                       .order_by(Conversation.started_at)).all()
    escs = db.scalars(select(Escalation).where(Escalation.contact == (r.phone or "-"))).all()
    history = [{"at": e.created_at.isoformat(), "kind": e.kind, "text": e.text, "actor": e.actor} for e in events]
    history += [{"at": c.started_at.isoformat(), "kind": "conversation", "text": f"{CHANNEL_NAME.get(c.channel, c.channel.title())}: {c.topic}",
                 "actor": c.channel, "conversation_id": c.id} for c in convs]
    history += [{"at": e.created_at.isoformat(), "kind": "escalation", "text": f"Escalated: {e.reason} ({e.status})",
                 "actor": e.channel} for e in escs]
    history.sort(key=lambda h: h["at"])
    invoices = [pay.invoice_out(db, i) for i in db.scalars(select(Invoice).where(Invoice.record_id == r.id))]
    return {**record_out(r), "history": history,
            "conversations": [conv_out(db, c) for c in convs] if has(db, user, "conversations:view") else [],
            "invoices": invoices if has(db, user, "payments:view") else None,
            "can_update": has(db, user, "records:update") and (not is_scoped(user) or r.department == user.department),
            "stages": STAGES}


class RecordUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    course_interest: str | None = Field(default=None, max_length=20)
    stage: str | None = None
    eligibility: str | None = Field(default=None, pattern="^(pending|eligible|not_eligible)$")
    notes: str | None = Field(default=None, max_length=2000)


@router.patch("/{record_id}")
def update_record(record_id: int, body: RecordUpdate, user: User = Depends(require("records:update")),
                  db: Session = Depends(get_db)):
    r = own_record(db, user, record_id, "record_updated")
    changes = {}
    for field in ("name", "email", "phone", "course_interest", "eligibility", "notes"):
        val = getattr(body, field)
        if val is not None and val != getattr(r, field):
            changes[field] = {"from": getattr(r, field), "to": val}
            setattr(r, field, val)
    if body.stage and body.stage != r.stage:
        if r.kind == "student" and body.stage not in STAGES["student"]:
            raise HTTPException(400, "A student record can only move between student stages")
        changes["stage"] = {"from": r.stage, "to": body.stage}
        try:
            set_stage(db, r, body.stage, user.username)
        except ValueError as e:
            raise HTTPException(400, str(e))
    if not changes:
        return record_out(r)
    other = [k for k in changes if k not in ("stage", "notes")]
    if other:
        add_event(db, r, "update", "Updated " + ", ".join(k.replace("_", " ") for k in other), user.username)
    if "notes" in changes:
        add_event(db, r, "note", body.notes, user.username)
    r.updated_at = now()
    db.commit()
    audit(db, user, "record_updated", f"record:{record_id}",
          detail={k: {"from": str(v["from"])[:80], "to": str(v["to"])[:80]} for k, v in changes.items()})
    if r.department != user.department and is_scoped(user):
        return {**record_out(r), "moved": f"This record now belongs to {r.department}."}
    return record_out(r)


class NewRecord(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=120)
    course_interest: str | None = Field(default=None, max_length=20)
    source: str = Field(default="walk_in", pattern="^(whatsapp|voice|website|walk_in)$")
    notes: str | None = None


@router.post("")
def create_record(body: NewRecord, user: User = Depends(require("records:create")), db: Session = Depends(get_db)):
    if is_scoped(user) and user.department != DEPARTMENT_FOR["lead"]:
        raise HTTPException(403, "New leads are created by the Admissions department")
    r = Record(kind="lead", stage="new", name=body.name, phone=normalize_phone(body.phone) if body.phone else None, email=body.email,
               course_interest=body.course_interest, source=body.source, department="Admissions", notes=body.notes)
    db.add(r)
    db.flush()
    add_event(db, r, "created", f"Lead created by {user.username}", user.username, "new")
    db.commit()
    audit(db, user, "record_created", f"record:{r.id}", detail={"kind": "lead"})
    return record_out(r)


@router.get("/{record_id}/payments")
def record_payments(record_id: int, user: User = Depends(require("payments:view")), db: Session = Depends(get_db)):
    invs = db.scalars(select(Invoice).where(Invoice.record_id == record_id)).all()
    return [pay.payment_out(db, p) for i in invs for p in db.scalars(select(Payment).where(Payment.invoice_id == i.id))]
