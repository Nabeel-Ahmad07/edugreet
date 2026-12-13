"""Reports, exports and scheduled reports (Module 8).

Each report is a table (columns + rows) plus summary lines, so the same data is shown on screen and exported
as CSV or PDF. A report is only built for, and delivered to, users entitled to it: they need "reports:view"
and the right to view the report's underlying resource (records, analytics or payments).
"""
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import payments as pay
from .models import (Attempt, ChapterTest, ChatMessage, ChatThread, Course, Invoice, Payment, QueryLog, ReconMismatch, Record,
                     ReportDelivery, ReportSchedule, StudyPlan, User, now)
from .records import STAGE_LABEL
from .security import is_scoped, permissions_for

REPORTS = {
    "admissions": {"title": "Admissions and eligibility report", "resource": "records"},
    "exam_prep": {"title": "Exam preparation usage report", "resource": "analytics"},
    "payments": {"title": "Payments and reconciliation summary", "resource": "payments"},
}
FREQUENCY_DAYS = {"daily": 1, "weekly": 7, "monthly": 30}


def entitled(db: Session, user: User, report_type: str) -> bool:
    perms = permissions_for(db, user)
    return "reports:view" in perms and f"{REPORTS[report_type]['resource']}:view" in perms


def _admissions(db: Session, user: User) -> dict:
    q = select(Record).where(Record.kind.in_(["lead", "applicant"]))
    if is_scoped(user):
        q = q.where(Record.department == user.department)
    recs = db.scalars(q.order_by(Record.created_at.desc())).all()
    applicants = [r for r in recs if r.kind == "applicant"]
    elig = {k: sum(r.eligibility == k for r in applicants) for k in ("eligible", "not_eligible", "pending")}
    students = len(db.scalars(select(Record.id).where(Record.kind == "student")).all())
    rows = [[r.name, r.kind.title(), STAGE_LABEL.get(r.stage, r.stage), r.course_interest or "-", r.source,
             (r.eligibility or "-").replace("_", " "), r.created_at.strftime("%Y-%m-%d")] for r in recs]
    total = len(recs)
    return {
        "columns": ["Name", "Type", "Stage", "Course", "Source", "Eligibility", "Created"],
        "rows": rows,
        "summary": [
            f"Leads: {sum(r.kind == 'lead' for r in recs)} · Applicants: {len(applicants)} · Enrolled students: {students or 0}",
            f"Eligibility outcomes: {elig['eligible']} eligible, {elig['not_eligible']} not eligible, {elig['pending']} pending",
            f"Lost leads: {sum(r.stage == 'lost' for r in recs)} · Dropped applicants: {sum(r.stage == 'dropped' for r in recs)}",
        ] if total else ["No admissions records in your scope."],
        "kpis": {"leads": sum(r.kind == "lead" for r in recs), "applicants": len(applicants), **elig},
    }


def _exam_prep(db: Session, user: User) -> dict:
    """Exam preparation usage per student and course. The mock exam score uses the student portal's rule: the latest
    attempt that counts in each chapter, averaged over the chapters taken. Withdrawn students are left out."""
    from . import mock
    from .security import student_has_access

    rule = mock.need_accept(db)
    rows = []
    totals = {"questions": 0, "attempts": 0, "tests": 0, "flagged": 0, "voided": 0}
    left_out = 0
    for course in db.scalars(select(Course).where(Course.has_material).order_by(Course.code)).all():
        for u in db.scalars(select(User).where(User.role == "student").order_by(User.username)).all():
            if not any(e.course_code == course.code for e in u.enrollments):
                continue
            if not student_has_access(u) or not any(e.course_code == course.code and e.status == "active"
                                                    for e in u.enrollments):
                left_out += 1
                continue
            qs = db.scalar(select(func.count(ChatMessage.id)).join(ChatThread, ChatThread.id == ChatMessage.thread_id)
                           .where(ChatThread.user_id == u.id, ChatMessage.role == "student",
                                  or_(ChatThread.course_code == course.code,
                                      ChatMessage.meta["answered_from"].as_string() == course.code))) or 0
            chats = len(db.scalars(select(ChatThread.id).where(ChatThread.user_id == u.id,
                                                               ChatThread.course_code == course.code)).all())
            att = db.scalars(select(Attempt).where(Attempt.user_id == u.id, Attempt.course_code == course.code)).all()
            tests = db.scalars(select(ChapterTest).where(ChapterTest.user_id == u.id, ChapterTest.course_code == course.code,
                                                         ChapterTest.submitted_at.is_not(None))
                               .order_by(ChapterTest.submitted_at)).all()
            latest = {}
            for t in tests:
                if mock.counts(t, rule):
                    latest[t.topic_id] = t.score
            flagged = sum(bool(t.flagged) for t in tests)
            voided = sum(t.review in ("voided", "reset") for t in tests)
            plan = db.scalar(select(StudyPlan).where(StudyPlan.user_id == u.id, StudyPlan.course_code == course.code))
            acc = f"{sum(a.is_correct for a in att) / len(att):.0%}" if att else "-"
            score = f"{sum(latest.values()) / len(latest):.0%}" if latest else "-"
            rows.append([u.full_name, u.iqsf_student_id, course.code, qs, chats, len(att), acc, len(tests),
                         len(latest), score, flagged, voided, "yes" if plan else "no"])
            totals["questions"] += qs
            totals["attempts"] += len(att)
            totals["tests"] += len(tests)
            totals["flagged"] += flagged
            totals["voided"] += voided
    active = len({r[1] for r in rows if r[3] or r[5] or r[7]})
    return {
        "columns": ["Student", "Student ID", "Course", "Questions", "Chats", "Practice answers", "Accuracy",
                    "Mock exams taken", "Chapters with a score", "Mock exam score", "Flagged", "Voided", "Study plan"],
        "rows": rows,
        "summary": [f"{len(rows)} student-course enrolments in courses with study material; {active} students used exam preparation."
                    + (f" {left_out} withdrawn enrolment{'s' if left_out != 1 else ''} not shown." if left_out else ""),
                    f"{totals['questions']} questions asked · {totals['attempts']} practice answers · "
                    f"{totals['tests']} mock exam{'s' if totals['tests'] != 1 else ''} taken "
                    f"({totals['flagged']} flagged, {totals['voided']} voided or reset).",
                    "Mock exam score: the latest attempt that counts in each chapter, averaged over the chapters taken "
                    "(the same rule as the student portal)."
                    + (" Flagged attempts count only after staff accept them." if rule else "")],
        "kpis": {"enrolments": len(rows), "active_students": active, **totals},
    }


def _payments(db: Session, user: User) -> dict:
    invs = [pay.invoice_out(db, i) for i in db.scalars(select(Invoice).order_by(Invoice.id.desc())).all()]
    pays = db.scalars(select(Payment)).all()
    by_state = {s: sum(p.state == s for p in pays) for s in pay.STATES}
    open_mm = db.scalars(select(ReconMismatch).where(ReconMismatch.status == "open")).all()
    billed = sum(i["billed"] + i["adjusted"] for i in invs)
    collected = sum(i["paid"] - i["refunded"] for i in invs)
    rows = [[i["number"], i["name"], i["description"], i["billed"], i["adjusted"], i["paid"], i["refunded"],
             i["balance"], i["status"].replace("_", " ")] for i in invs]
    return {
        "columns": ["Invoice", "Name", "Description", "Billed", "Adjusted", "Paid", "Refunded", "Balance", "Status"],
        "rows": rows,
        "summary": [
            f"Billed {billed:,} PKR · collected {collected:,} PKR ({collected / billed:.0%} of billed) · outstanding {billed - collected:,} PKR"
            if billed else "No invoices yet.",
            "Payments by state: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in by_state.items()),
            f"Reconciliation: {len(open_mm)} open mismatch(es) with Neem.",
        ],
        "kpis": {"billed": billed, "collected": collected, "outstanding": billed - collected,
                 "open_mismatches": len(open_mm), **by_state},
    }


BUILDERS = {"admissions": _admissions, "exam_prep": _exam_prep, "payments": _payments}


def build(db: Session, report_type: str, user: User) -> dict:
    data = BUILDERS[report_type](db, user)
    return {"type": report_type, "title": REPORTS[report_type]["title"],
            "generated_at": now().isoformat(), "generated_for": user.username, **data}


def deliver(db: Session, sched: ReportSchedule) -> int:
    """Builds the report for each entitled role holder and puts it in their reports inbox."""
    sent = 0
    for u in db.scalars(select(User).where(User.role.in_(sched.roles), User.is_active)).all():
        if not entitled(db, u, sched.report_type):
            continue  # role holder not entitled to this report: nothing is delivered
        data = build(db, sched.report_type, u)
        db.add(ReportDelivery(schedule_id=sched.id, report_type=sched.report_type, recipient_id=u.id,
                              title=f"{data['title']} ({sched.frequency})", data=data))
        sent += 1
    sched.last_run_at = now()
    sched.next_run_at = now() + timedelta(days=FREQUENCY_DAYS[sched.frequency])
    db.commit()
    return sent


def run_due(db: Session) -> int:
    n = 0
    for s in db.scalars(select(ReportSchedule).where(ReportSchedule.active)).all():
        due = s.next_run_at if s.next_run_at.tzinfo else s.next_run_at.replace(tzinfo=now().tzinfo)
        if due <= now():
            n += deliver(db, s)
    return n
