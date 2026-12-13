"""Lead, applicant and student records (Module 4) and the admission funnel (Module 7).

Lifecycle:  lead (new -> contacted -> qualified | lost)
            -> applicant (applied -> documents_pending -> eligible | not_eligible | dropped)
            -> student (enrolled -> completed | withdrawn)
Leads and applicants belong to the Admissions department; students to Student Support.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Record, RecordEvent, User, now

STAGES = {
    "lead": ["new", "contacted", "qualified", "lost"],
    "applicant": ["applied", "documents_pending", "eligible", "not_eligible", "dropped"],
    "student": ["enrolled", "completed", "withdrawn"],
    "guardian": ["unverified", "verified"],
}
STAGE_KIND = {s: k for k, ss in STAGES.items() for s in ss}
STAGE_LABEL = {
    "new": "New inquiry", "contacted": "Contacted", "qualified": "Qualified", "lost": "Lost",
    "applied": "Applied", "documents_pending": "Documents pending", "eligible": "Eligible",
    "not_eligible": "Not eligible", "dropped": "Dropped out", "enrolled": "Enrolled",
    "completed": "Completed", "withdrawn": "Withdrawn",
    "unverified": "Guardian (not verified)", "verified": "Guardian (verified)",
}
DEPARTMENT_FOR = {"lead": "Admissions", "applicant": "Admissions", "student": "Student Support",
                  "guardian": "Student Support"}

# Funnel steps and how far each stage has reached
FUNNEL = ["Inquiry", "Contacted", "Qualified", "Applied", "Eligible", "Enrolled"]
RANK = {"new": 0, "contacted": 1, "qualified": 2, "applied": 3, "documents_pending": 3, "not_eligible": 3,
        "dropped": 3, "eligible": 4, "enrolled": 5, "completed": 5, "withdrawn": 5, "unverified": 0, "verified": 0}


def add_event(db: Session, record: Record, kind: str, text: str, actor: str, stage: str | None = None,
              at=None) -> RecordEvent:
    ev = RecordEvent(record_id=record.id, kind=kind, text=text, stage=stage, actor=actor, created_at=at or now())
    db.add(ev)
    return ev


def set_stage(db: Session, record: Record, stage: str, actor: str, at=None, reason: str | None = None) -> None:
    if stage not in STAGE_KIND:
        raise ValueError(f"Unknown stage {stage}")
    old = record.stage
    record.stage = stage
    record.kind = STAGE_KIND[stage]
    record.department = DEPARTMENT_FOR[record.kind]
    if stage == "eligible":
        record.eligibility = "eligible"
    elif stage == "not_eligible":
        record.eligibility = "not_eligible"
    elif record.kind == "applicant" and not record.eligibility:
        record.eligibility = "pending"
    record.updated_at = at or now()
    why = f": {reason}" if reason else ""
    add_event(db, record, "stage", f"Stage changed from {STAGE_LABEL.get(old, old)} to {STAGE_LABEL[stage]}{why}",
              actor, stage, at)


def furthest_rank(db: Session, record: Record) -> int:
    stages = [record.stage] + [e.stage for e in db.scalars(
        select(RecordEvent).where(RecordEvent.record_id == record.id, RecordEvent.stage.is_not(None)))]
    return max((RANK.get(s, 0) for s in stages if s != "lost"), default=0)


def _matches(db: Session, phone: str | None, email: str | None, records_with_phone) -> list[Record]:
    out = []
    if phone:
        out += records_with_phone(db, phone)
    if email:
        out += [r for r in db.scalars(select(Record).where(func.lower(Record.email) == email.lower())) if r not in out]
    return sorted(out, key=lambda r: r.id)


def merge_into(db: Session, dup: Record, keep: Record) -> None:
    """Duplicate detection: moves a duplicate record's history, conversations and invoices, then removes it."""
    from .models import Conversation, Escalation, Invoice

    for model in (RecordEvent, Conversation, Invoice):
        for row in db.scalars(select(model).where(model.record_id == dup.id)):
            row.record_id = keep.id
    for e in db.scalars(select(Escalation)):
        if (e.context or {}).get("record_id") == dup.id:
            e.context = {**e.context, "record_id": keep.id}
    add_event(db, keep, "update", f"Merged duplicate {dup.kind} record #{dup.id} ({dup.name}, created "
              f"{dup.created_at:%d %b %Y}) into this record", "IQSF sync")
    db.flush()
    db.delete(dup)
    db.flush()


def upsert_student(db: Session, user: User, phone: str | None = None) -> Record:
    """Keeps a student record in step with the IQSF sync (Module 8)."""
    from .contacts import normalize_phone, records_with_phone

    rec = db.scalar(select(Record).where(Record.iqsf_student_id == user.iqsf_student_id))
    status = "enrolled" if user.is_active and any(e.status == "active" for e in user.enrollments) else "withdrawn"
    # Same person already known as a lead or applicant? That record becomes the student record (keeps its history)
    earlier = [r for r in _matches(db, phone, user.email, records_with_phone)
               if r.kind in ("lead", "applicant") and r is not rec]
    if not rec and earlier:
        rec = earlier.pop(0)
        how = "phone number" if phone and rec.phone and normalize_phone(rec.phone) == normalize_phone(phone) else "email"
        rec.iqsf_student_id, rec.user_id, rec.name = user.iqsf_student_id, user.id, user.full_name
        rec.email, rec.phone = user.email or rec.email, phone or rec.phone
        rec.course_interest = next((e.course_code for e in user.enrollments), rec.course_interest)
        set_stage(db, rec, status, "IQSF sync", reason=f"IQSF lists them as student {user.iqsf_student_id} (matched by {how})")
    for dup in earlier if rec else []:  # any other copies of the same person are merged in
        merge_into(db, dup, rec)
    if not rec:
        rec = Record(kind="student", stage=status, name=user.full_name, email=user.email, phone=phone, source="iqsf",
                     department="Student Support", iqsf_student_id=user.iqsf_student_id, user_id=user.id,
                     course_interest=next((e.course_code for e in user.enrollments), None))
        db.add(rec)
        db.flush()
        add_event(db, rec, "created", "Student record created from IQSF sync", "system", status)
    else:
        rec.user_id, rec.name = user.id, user.full_name
        rec.email = user.email or rec.email
        rec.phone = phone or rec.phone
        active = [e.course_code for e in user.enrollments if e.status == "active"]
        rec.course_interest = (active or [e.course_code for e in user.enrollments] or [rec.course_interest])[0]
        if rec.kind == "student" and rec.stage != status and rec.stage != "completed":
            set_stage(db, rec, status, "IQSF sync")
    return rec
