"""Lead, applicant and student records API (Module 4): list, detail with history, update, export."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
import re

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..text import plural
from .. import payments as pay
from ..audit import audit
from ..contacts import normalize_phone, records_with_phone, validate_phone
from ..conversations import conv_out
from ..database import get_db
from ..models import (ChapterTest, ChatMessage, ChatThread, Conversation, Course, Enrollment, Escalation, Invoice,
                      Payment, Record, RecordEvent, StudyPlan, User, now)
from ..pdf import table_csv, table_pdf
from ..records import DEPARTMENT_FOR, STAGE_LABEL, STAGES, add_event, set_stage
from ..security import has, is_scoped, require

CHANNEL_NAME = {"whatsapp": "WhatsApp", "voice": "Voice call"}
router = APIRouter(prefix="/api/staff/records", tags=["records"])


# A student's name, contact details, courses and enrolment status come from IQSF. EduGreet has no write access
# to IQSF, so changing them here would only make the two systems disagree: they are read-only.
IQSF_FIELDS = ("name", "email", "phone", "course_interest", "stage")
COURSE_STATUS = {"active": "enrolled", "withdrawn": "withdrawn", "expired": "expired"}


def is_iqsf(r: Record) -> bool:
    return r.kind == "student" or bool(r.iqsf_student_id)


def courses_for(db: Session, rows: list[Record]) -> dict[int, list[dict]]:
    """Every record's courses: a student's enrolments from the IQSF sync, otherwise the course they asked about."""
    ids = {r.user_id for r in rows if is_iqsf(r) and r.user_id}
    by_user: dict[int, list[dict]] = {}
    if ids:
        for e in db.scalars(select(Enrollment).where(Enrollment.user_id.in_(ids)).order_by(Enrollment.course_code)):
            by_user.setdefault(e.user_id, []).append({"code": e.course_code, "status": COURSE_STATUS.get(e.status, e.status)})
    return {r.id: (by_user.get(r.user_id, []) if is_iqsf(r) else
                   [{"code": r.course_interest, "status": "interested"}] if r.course_interest else []) for r in rows}


def record_out(r: Record, courses: list[dict] | None = None) -> dict:
    return {"id": r.id, "kind": r.kind, "stage": r.stage, "stage_label": STAGE_LABEL.get(r.stage, r.stage),
            "name": r.name, "email": r.email, "phone": r.phone, "course_interest": r.course_interest,
            # a lead made automatically from a message has no real name yet ("WhatsApp +92...")
            "named": r.name.strip() not in (f"WhatsApp {r.phone}", f"Voice {r.phone}", r.phone or ""),
            "courses": courses if courses is not None else [], "from_iqsf": is_iqsf(r),
            "source": r.source, "department": r.department, "eligibility": r.eligibility,
            "student_id": r.iqsf_student_id, "notes": r.notes, "created_at": r.created_at.isoformat(),
            "linked_record_id": r.linked_record_id,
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
                                Record.iqsf_student_id.ilike(like), Record.course_interest.ilike(like),
                                Record.user_id.in_(select(Enrollment.user_id).where(Enrollment.course_code.ilike(like)))))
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
    courses = courses_for(db, rows)
    counts = {k: 0 for k in STAGES}
    for r in db.scalars(_query(user, None, None, None)).all():
        counts[r.kind] += 1
    return {"scope": _scope(user), "counts": counts,
            "stages": {k: [{"value": s, "label": STAGE_LABEL[s]} for s in v] for k, v in STAGES.items()},
            "can_update": has(db, user, "records:update"), "can_create": has(db, user, "records:create"),
            "can_export": has(db, user, "records:export"),
            "items": [record_out(r, courses[r.id]) for r in rows]}


@router.get("/export")
def export_records(format: str = "csv", kind: str | None = None, stage: str | None = None, q: str | None = None,
                   user: User = Depends(require("records:export")), db: Session = Depends(get_db)):
    rows = db.scalars(_query(user, kind, stage, q)).all()
    cols = ["Name", "Type", "Stage", "Course", "Phone", "Email", "Student ID", "Source", "Eligibility", "Department",
            "Updated"]
    cs = courses_for(db, rows)
    data = [[r.name, r.kind, STAGE_LABEL.get(r.stage, r.stage),
             ", ".join(c["code"] + ("" if c["status"] in ("enrolled", "interested") else f" ({c['status']})") for c in cs[r.id]), r.phone or "", r.email or "",
             r.iqsf_student_id or "", r.source, r.eligibility or "", r.department, r.updated_at.strftime("%Y-%m-%d")]
            for r in rows]
    audit(db, user, "records_exported", "records", detail={"format": format, "rows": len(data), "kind": kind})
    stamp = now().strftime("%Y%m%d")
    if format == "pdf":
        scope = _scope(user)
        body = table_pdf("EduGreet records", f"{plural(len(data), 'record')} · {scope} · exported by {user.username} "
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
    return {**record_out(r, courses_for(db, [r])[r.id]), "history": history,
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
    if is_iqsf(r):
        locked = [f for f in IQSF_FIELDS if getattr(body, f) is not None and getattr(body, f) != getattr(r, f)]
        if locked:
            audit(db, user, "record_updated", f"record:{record_id}", "denied",
                  {"reason": "IQSF data is read-only", "fields": locked})
            raise HTTPException(403, "A student's name, contact details, courses and enrolment status come from IQSF "
                                     "and can only be changed in IQSF's own system. EduGreet updates them on the next "
                                     "sync. You can still add notes.")
    elif body.stage in STAGES["student"]:
        raise HTTPException(400, "Enrolled, Completed and Withdrawn are set only by the IQSF sync, once IQSF lists the "
                                 "person as a student. EduGreet then turns this record into the student record.")
    if body.phone is not None and body.phone.strip():
        try:
            body.phone = validate_phone(body.phone)
        except ValueError as e:
            raise HTTPException(422, {"field": "phone", "message": str(e)})
    if body.course_interest and not db.get(Course, body.course_interest):
        raise HTTPException(422, {"field": "course_interest", "message": "Choose a course IQSF offers from the list"})
    if body.email and body.email.strip() and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", body.email.strip()):
        raise HTTPException(422, {"field": "email", "message": "Enter a valid email address, e.g. name@example.com"})
    changes = {}
    for field in ("name", "email", "phone", "course_interest", "eligibility", "notes"):
        val = getattr(body, field)
        if val is not None and val != getattr(r, field):
            changes[field] = {"from": getattr(r, field), "to": val}
            setattr(r, field, val)
    if body.stage and body.stage != r.stage:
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
    confirm_duplicate: bool = False  # save even though the phone or email matches someone


def _check_lead(db: Session, body: NewRecord, exclude_id: int | None = None) -> tuple[str | None, list[dict]]:
    """Validates a lead's phone, email and course; returns (normalised phone, records it may duplicate)."""
    phone = None
    if body.phone and body.phone.strip():
        try:
            phone = validate_phone(body.phone)
        except ValueError as e:
            raise HTTPException(422, {"field": "phone", "message": str(e)})
    if body.email and body.email.strip() and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", body.email.strip()):
        raise HTTPException(422, {"field": "email", "message": "Enter a valid email address, e.g. name@example.com"})
    if body.course_interest and not db.get(Course, body.course_interest):
        raise HTTPException(422, {"field": "course_interest", "message": "Choose a course IQSF offers from the list"})
    if not phone and not (body.email or "").strip():
        raise HTTPException(422, {"field": "phone", "message": "Enter a phone number or an email address"})
    dups = []
    for r in (records_with_phone(db, phone) if phone else []):
        dups.append(r)
    if body.email and body.email.strip():
        dups += [r for r in db.scalars(select(Record).where(func.lower(Record.email) == body.email.strip().lower()))
                 if r not in dups]
    return phone, [{"id": r.id, "name": r.name, "kind": r.kind, "stage": r.stage,
                    "match": "phone" if phone and r.phone and normalize_phone(r.phone) == phone else "email"}
                   for r in dups if r.id != exclude_id]


@router.post("")
def create_record(body: NewRecord, user: User = Depends(require("records:create")), db: Session = Depends(get_db)):
    if is_scoped(user) and user.department != DEPARTMENT_FOR["lead"]:
        raise HTTPException(403, "New leads are created by the Admissions department")
    phone, dups = _check_lead(db, body)
    if dups and not body.confirm_duplicate:
        raise HTTPException(409, {"message": "This phone number or email already belongs to someone.",
                                  "duplicates": dups})
    r = Record(kind="lead", stage="new", name=" ".join(body.name.split()), phone=phone,
               email=(body.email or "").strip() or None, course_interest=body.course_interest or None,
               source=body.source, department="Admissions", notes=body.notes)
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


# ---------- Study activity of a student (QA item 10) ----------

@router.get("/{record_id}/study")
def study_activity(record_id: int, user: User = Depends(require("records:view")), db: Session = Depends(get_db)):
    """A student's use of the EduGreet portal: per course progress, practice accuracy, mock exams (with flagged and
    voided ones), the study plan, recent Exam Assistant questions and the last portal sign-in. Mock exam details
    are shown only to staff who may view mock exams."""
    from .. import mock, study_path
    from ..timefmt import pk

    r = own_record(db, user, record_id, "record_viewed")
    student = db.get(User, r.user_id) if r.user_id else None
    if not student or student.role != "student":
        return {"available": False, "reason": "This person has no EduGreet student portal account."}
    see_mock = has(db, user, "mock_exams:view")
    rule = mock.need_accept(db)
    courses = []
    for e in student.enrollments:
        course = db.get(Course, e.course_code)
        if not course or not course.has_material:
            courses.append({"code": e.course_code, "name": course.name if course else e.course_code,
                            "status": e.status, "has_material": False})
            continue
        chapters = study_path.chapter_states(db, student, e.course_code)
        practiced = [c for c in chapters if c["practice"]["attempts"]]
        answers = sum(c["practice"]["attempts"] for c in chapters)
        correct = sum(c["practice"]["correct"] for c in chapters)
        plan = db.scalar(select(StudyPlan).where(StudyPlan.user_id == student.id, StudyPlan.course_code == e.course_code))
        tests = db.scalars(select(ChapterTest).where(ChapterTest.user_id == student.id,
                                                     ChapterTest.course_code == e.course_code,
                                                     ChapterTest.status != "abandoned")
                           .order_by(ChapterTest.id.desc())).all()
        titles = {c["topic_id"]: f"Ch {c['chapter']} {c['title']}" for c in chapters}
        latest = [c["test"]["latest"] for c in chapters if c["test"]["latest"] is not None]
        courses.append({
            "code": e.course_code, "name": course.name, "status": e.status, "has_material": True,
            "chapters": len(chapters), "completed": sum(c["status"] == "completed" for c in chapters),
            "needs_work": [{"chapter": titles[c["topic_id"]], "reason": c["needs_work"]} for c in chapters if c["needs_work"]],
            "practice": {"answers": answers, "accuracy": round(correct / answers, 2) if answers else None,
                         "chapters": len(practiced)},
            "mock_score": round(sum(latest) / len(latest), 2) if latest else None,
            "plan": {"exam_date": plan.exam_date, "hours_per_week": plan.hours_per_week} if plan and plan.exam_date else None,
            "mock_exams": [{"id": t.id, "chapter": titles.get(t.topic_id, "?"), "score": t.score,
                            "status": t.status, "flagged": bool(t.flagged), "review": t.review,
                            "counts": mock.counts(t, rule), "violations": t.violations or 0,
                            "at": pk(t.submitted_at or t.started_at)} for t in tests[:20]] if see_mock else None,
        })
    recent = db.execute(select(ChatMessage.content, ChatMessage.created_at, ChatThread.course_code, ChatMessage.meta)
                        .join(ChatThread, ChatThread.id == ChatMessage.thread_id)
                        .where(ChatThread.user_id == student.id, ChatMessage.role == "student")
                        .order_by(ChatMessage.id.desc()).limit(8)).all()
    audit(db, user, "study_activity_viewed", f"record:{record_id}")
    return {"available": True, "student_id": student.iqsf_student_id, "portal_access": student.is_active,
            "last_login": pk(student.last_login_at) if student.last_login_at else None,
            "courses": courses, "can_see_mock": see_mock,
            "recent_questions": [{"question": (f"Marked answer: {(meta or {}).get('question', '')}"
                                               if (meta or {}).get("kind") == "mark" else q.split("\n")[0])[:200],
                                  "at": pk(at), "course": code} for q, at, code, meta in recent]}
