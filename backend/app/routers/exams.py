"""Mock exams for staff (Module 5): every attempt with its score and integrity record, staff decisions on attempts
(accept, void, reset), the per-chapter exam settings and question pool, and a read-only viewer of each chapter's
exam questions with a "retire question" action.

Permissions (Users & Permissions, row "Mock exams"): view = see attempts, logs and questions; update = change a
chapter's exam settings and retire questions; approve = accept, void or reset an attempt.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import mock
from ..audit import audit
from ..database import get_db
from ..models import ChapterTest, PracticeQuestion, Topic, User
from ..security import get_current_user, has

router = APIRouter(prefix="/api/staff/mock-exams", tags=["mock exams"])


def viewer(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    if user.role == "student" or not has(db, user, "mock_exams:view"):
        audit(db, user, "permission_check", "mock_exams:view", "denied")
        raise HTTPException(403, "You do not have permission for this")
    return user


def _must(db: Session, user: User, perm: str, what: str) -> None:
    if not has(db, user, perm):
        audit(db, user, "permission_check", perm, "denied")
        raise HTTPException(403, f"You do not have permission to {what}")


@router.get("")
def list_attempts(flagged: bool = False, course: str | None = None, offset: int = 0, limit: int = 50,
                  user: User = Depends(viewer), db: Session = Depends(get_db)):
    mock.expire_due(db)
    q = select(ChapterTest).where(ChapterTest.status != "abandoned")
    if flagged:
        q = q.where(ChapterTest.flagged.is_(True))
    if course:
        q = q.where(ChapterTest.course_code == course)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(ChapterTest.id.desc()).offset(max(offset, 0)).limit(min(max(limit, 1), 200))).all()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows})))}
    topics = {t.id: t for t in db.scalars(select(Topic).where(Topic.id.in_({r.topic_id for r in rows})))}
    flagged_n = db.scalar(select(func.count(ChapterTest.id)).where(ChapterTest.flagged.is_(True),
                                                                   ChapterTest.status != "abandoned"))
    waiting = db.scalar(select(func.count(ChapterTest.id)).where(ChapterTest.flagged.is_(True),
                                                                 ChapterTest.status != "abandoned",
                                                                 ChapterTest.review.is_(None)))
    return {"total": total, "flagged": flagged_n, "awaiting_review": waiting,
            "items": [mock.staff_row(db, r, users, topics) for r in rows],
            "max_violations": mock.max_violations(db), "need_accept": mock.need_accept(db),
            "can_edit": has(db, user, "mock_exams:update"), "can_review": has(db, user, "mock_exams:approve")}


@router.get("/settings")
def chapter_settings(user: User = Depends(viewer), db: Session = Depends(get_db)):
    """Per chapter: questions per exam, minutes, the exam question pool and how many full exams it allows."""
    pool = dict(db.execute(select(PracticeQuestion.topic_id, func.count(PracticeQuestion.id))
                           .where(PracticeQuestion.pool == "mock").group_by(PracticeQuestion.topic_id)).all())
    out = []
    for t in db.scalars(select(Topic).where(Topic.order < 100).order_by(Topic.course_code, Topic.order)):
        f = mock.exam_format(t)
        n = pool.get(t.id, 0)
        out.append({"topic_id": t.id, "course_code": t.course_code, "order": t.order, "title": t.title,
                    "questions": f["questions"], "minutes": f["minutes"], "custom_minutes": t.mock_minutes is not None,
                    "pool": n, "attempts_available": n // max(1, f["questions"])})
    return {"items": out, "default_questions": mock.DEFAULT_QUESTIONS,
            "seconds_per_question": mock.SECONDS_PER_QUESTION, "can_edit": has(db, user, "mock_exams:update")}


class ChapterExam(BaseModel):
    questions: int
    minutes: int | None = None  # None: 1.5 minutes a question


@router.put("/settings/{topic_id}")
def set_chapter_settings(topic_id: int, body: ChapterExam, user: User = Depends(viewer), db: Session = Depends(get_db)):
    _must(db, user, "mock_exams:update", "change exam settings")
    if not 3 <= body.questions <= 30:
        raise HTTPException(422, "Questions per exam must be between 3 and 30.")
    if body.minutes is not None and not 2 <= body.minutes <= 120:
        raise HTTPException(422, "Time must be between 2 and 120 minutes (leave it empty for 1.5 minutes a question).")
    t = db.get(Topic, topic_id)
    if not t:
        raise HTTPException(404, "Chapter not found")
    before = mock.exam_format(t)
    t.mock_questions, t.mock_minutes = body.questions, body.minutes
    db.commit()
    audit(db, user, "mock_settings_update", t.course_code,
          detail={"topic_id": t.id, "before": before, "after": mock.exam_format(t)})
    return {"topic_id": t.id, **mock.exam_format(t), "attempts_available": mock.attempts_left(db, t)}


@router.get("/questions/{topic_id}")
def chapter_questions(topic_id: int, user: User = Depends(viewer), db: Session = Depends(get_db)):
    """Read-only list of a chapter's exam questions with the answer, for staff review."""
    t = db.get(Topic, topic_id)
    if not t:
        raise HTTPException(404, "Chapter not found")
    rows = db.scalars(select(PracticeQuestion).where(PracticeQuestion.topic_id == topic_id,
                                                     PracticeQuestion.pool.in_(["mock", "retired"]))
                      .order_by(PracticeQuestion.pool, PracticeQuestion.id)).all()
    used = {}
    for ids in db.scalars(select(ChapterTest.question_ids).where(ChapterTest.topic_id == topic_id)):
        for i in ids or []:
            used[i] = used.get(i, 0) + 1
    audit(db, user, "mock_questions_viewed", t.course_code, detail={"topic_id": topic_id})
    return {"topic_id": t.id, "course_code": t.course_code, "title": t.title, "can_edit": has(db, user, "mock_exams:update"),
            "items": [{"id": q.id, "question": q.question, "options": q.options, "correct_index": q.correct_index,
                       "explanation": q.explanation, "difficulty": q.difficulty, "origin": q.origin,
                       "status": "in use" if q.pool == "mock" else "retired by staff" if q.retired_by_staff else "retired",
                       "times_used": used.get(q.id, 0)} for q in rows]}


class RetireBody(BaseModel):
    reason: str


@router.post("/questions/{question_id}/retire")
def retire_question(question_id: int, body: RetireBody, user: User = Depends(viewer), db: Session = Depends(get_db)):
    _must(db, user, "mock_exams:update", "retire exam questions")
    if len(body.reason.strip()) < 3:
        raise HTTPException(422, "Write a short reason, e.g. 'two options are correct'.")
    q = db.get(PracticeQuestion, question_id)
    if not q or q.pool != "mock":
        raise HTTPException(404, "Exam question not found")
    q.pool, q.retired_by_staff = "retired", True
    db.commit()
    audit(db, user, "mock_question_retired", q.course_code,
          detail={"question_id": q.id, "topic_id": q.topic_id, "reason": body.reason.strip()[:300],
                  "question": q.question[:200]})
    return {"retired": q.id}


class ReviewBody(BaseModel):
    action: str
    reason: str


@router.post("/{attempt_id}/review")
def review_attempt(attempt_id: int, body: ReviewBody, user: User = Depends(viewer), db: Session = Depends(get_db)):
    """Accept (counts, even if flagged), Void (does not count; retake) or Reset (does not count; its questions go
    back to the student's pool). A reason is required and the decision is written to the audit log."""
    _must(db, user, "mock_exams:approve", "accept, void or reset attempts")
    if len(body.reason.strip()) < 3:
        raise HTTPException(422, "Write a short reason for the student's record.")
    t = db.get(ChapterTest, attempt_id)
    if not t or t.status == "abandoned" and t.review != "reset":
        raise HTTPException(404, "Attempt not found")
    before = t.review
    try:
        mock.review(db, t, body.action, body.reason, user)
    except mock.MockError as e:
        raise HTTPException(e.status, e.detail)
    u = db.get(User, t.user_id)
    audit(db, user, f"mock_attempt_{t.review}", t.course_code,
          detail={"attempt": t.id, "student": u.username if u else None, "reason": body.reason.strip()[:300],
                  "before": before, "score": t.score, "flagged": t.flagged})
    return mock.staff_row(db, t, {t.user_id: u}, {t.topic_id: db.get(Topic, t.topic_id)})


@router.get("/{attempt_id}")
def attempt_detail(attempt_id: int, user: User = Depends(viewer), db: Session = Depends(get_db)):
    t = db.get(ChapterTest, attempt_id)
    if not t:
        raise HTTPException(404, "Attempt not found")
    mock.expire_due(db, t.user_id)
    db.refresh(t)
    u, tp = db.get(User, t.user_id), db.get(Topic, t.topic_id)
    row = mock.staff_row(db, t, {t.user_id: u}, {t.topic_id: tp})
    audit(db, user, "mock_attempt_viewed", t.course_code, detail={"attempt": t.id, "student": row["student_id"]})
    events = [{**e, "label": mock.event_label(e.get("kind"), e.get("detail")) if e.get("kind") == "shortcut"
               else e.get("label")} for e in (t.events or [])]
    reviewer = db.get(User, t.reviewed_by) if t.reviewed_by else None
    return {**row, "deadline": mock.utc(t.deadline).isoformat() if t.deadline else None,
            "time_limit_min": round((t.time_limit_sec or 0) / 60), "events": events,
            "answered": sum(a is not None for a in (t.answers or [])),
            "reviewed_by": reviewer.full_name if reviewer else None,
            "can_review": has(db, user, "mock_exams:approve")}
