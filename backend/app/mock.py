"""Chapter mock exam (Module 5): harder than practice, timed and invigilated. Everything that matters is enforced here,
on the server, never in the browser:

- Own question pool: only exam-standard and hard questions from the "mock" pool, which practice never shows.
  A student never meets a question from an earlier mock attempt again (retired), nor one they answered in practice.
  When fewer unseen questions remain than the exam needs, new ones are written first (questions.generate).
- Shuffled: question order and option order are random per attempt and saved, so a refresh shows the same exam.
- No answers on the client: questions go out without the key or explanation; marking happens only here.
- Server timer: started_at and deadline are saved. Answers after the deadline are refused, and an attempt past
  its deadline is marked automatically (every minute, and whenever it is read), even if the tab was closed.
- One sitting at a time: one active attempt per student per chapter. Each sitting holds a token; opening the exam
  in another tab or device takes it over and the first one stops working (logged as an integrity event).
- Answers are saved as they are given, so a crash or refresh resumes the same questions and remaining time.
- Integrity events (leaving the tab, leaving full screen, copy/paste, right-click, devtools or print shortcuts,
  reload) are logged with server timestamps. The first is a warning; from the second the attempt is flagged for
  staff; at the limit (setting "mock_max_violations", default 3) it is submitted automatically.
- While an attempt is active the Exam Assistant, answer marking and practice for that course are closed.
"""
import random
import secrets
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import llm, questions as qbank, settings_store
from .database import SessionLocal
from .models import Attempt, ChapterTest, PracticeQuestion, Topic, User

DEFAULT_QUESTIONS = 10
SECONDS_PER_QUESTION = 90
GRACE_SECONDS = 5  # network delay allowed after the deadline
VIOLATIONS = {"left_page": "Switched tab/window", "fullscreen_exit": "Left full screen",
              "copy": "Tried to copy", "paste": "Tried to paste", "cut": "Tried to cut",
              "context_menu": "Right-clicked", "shortcut": "Used a blocked shortcut",
              "reload": "Reloaded or tried to leave the page", "takeover": "Opened the exam in another tab or device",
              "navigation": "Tried to leave the exam inside EduGreet"}
INFO = {"started": "Exam started", "resumed": "Exam resumed", "fullscreen_enter": "Entered full screen",
        "warning_shown": "Warning shown", "submitted": "Submitted by the student",
        "auto_submitted": "Submitted automatically"}
SAME_EVENT_WINDOW = 3  # seconds: blur + visibilitychange for one tab switch count once

SHORTCUTS = {"c": "Tried to copy", "v": "Tried to paste", "x": "Tried to cut", "a": "Tried to select all",
             "p": "Tried to print", "s": "Tried to save the page", "u": "Tried to view the page source",
             "f": "Tried to search the page"}


def event_label(kind: str, detail: str | None) -> str:
    """'shortcut' + 'ctrl+c' -> 'Tried to copy (Ctrl+C)'; F12 or Ctrl+Shift+I -> 'Opened devtools (F12)'."""
    if kind != "shortcut":
        return VIOLATIONS.get(kind) or INFO.get(kind, kind)
    d = (detail or "").lower().strip()
    keys = d.split("+") if "+" in d else (["ctrl", d] if len(d) == 1 else [d])
    shown = "+".join(k.upper() if len(k) == 1 else k.capitalize() for k in keys).replace("Printscreen", "PrtScn")
    last = keys[-1]
    if last == "f12" or ("shift" in keys and last in ("i", "j", "c", "k")):
        return f"Opened devtools ({shown})"
    if last == "printscreen":
        return f"Tried to take a screenshot ({shown})"
    return f"{SHORTCUTS[last]} ({shown})" if last in SHORTCUTS else f"Used a blocked shortcut ({shown})"


REVIEWS = {"accepted": "Accepted by staff", "voided": "Voided by staff (does not count; retake needed)",
           "reset": "Reset by staff (does not count; questions returned)"}


def need_accept(db: Session) -> bool:
    return bool(settings_store.get(db, "mock_flagged_need_accept"))


def counts(t: ChapterTest, need_accept_flag: bool) -> bool:
    """Whether a finished attempt counts towards the chapter's status (the same rule on every screen)."""
    if t.status not in ("submitted", "auto_submitted") or t.submitted_at is None:
        return False
    if t.review in ("voided", "reset"):
        return False
    if t.flagged and need_accept_flag and t.review != "accepted":
        return False
    return True


def student_review_state(t: ChapterTest, need_accept_flag: bool) -> dict:
    """What the student is told about whether an attempt counts."""
    if t.review == "voided":
        note = "Voided by IQSF staff: it does not count. Please take a new mock exam."
    elif t.review == "reset":
        note = "Reset by IQSF staff: it does not count, and you can take the exam again."
    elif t.flagged and need_accept_flag and t.review != "accepted":
        note = "Waiting for IQSF staff to review it because of integrity warnings. It counts once they accept it."
    else:
        note = None
    return {"counted": counts(t, need_accept_flag), "review_state": t.review, "review_note": note}


class MockError(Exception):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.detail, self.status = detail, status


def utc(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def now() -> datetime:
    return datetime.now(timezone.utc)


def exam_format(topic: Topic) -> dict:
    n = topic.mock_questions or DEFAULT_QUESTIONS
    minutes = topic.mock_minutes or max(1, round(n * SECONDS_PER_QUESTION / 60))
    return {"questions": n, "minutes": minutes}


def max_violations(db: Session) -> int:
    return max(1, int(settings_store.get(db, "mock_max_violations")))


# ---------- Finding active attempts ----------

def expire_due(db: Session, user_id: int | None = None) -> int:
    """Marks every active attempt whose deadline has passed (scheduler job, and on every read)."""
    q = select(ChapterTest).where(ChapterTest.status == "active", ChapterTest.deadline.is_not(None),
                                  ChapterTest.deadline < now() - timedelta(seconds=GRACE_SECONDS))
    if user_id:
        q = q.where(ChapterTest.user_id == user_id)
    rows = db.scalars(q).all()
    for t in rows:
        _finish(db, t, "auto_submitted", "deadline")
    if rows:
        db.commit()
    return len(rows)


def active_for_user(db: Session, user: User, code: str | None = None) -> ChapterTest | None:
    expire_due(db, user.id)
    q = select(ChapterTest).where(ChapterTest.user_id == user.id, ChapterTest.status == "active")
    if code:
        q = q.where(ChapterTest.course_code == code)
    return db.scalar(q.order_by(ChapterTest.id.desc()).limit(1))


def active_for_topic(db: Session, user: User, topic_id: int) -> ChapterTest | None:
    expire_due(db, user.id)
    return db.scalar(select(ChapterTest).where(ChapterTest.user_id == user.id, ChapterTest.topic_id == topic_id,
                                               ChapterTest.status == "active").limit(1))


# ---------- Questions ----------

def _seen_ids(db: Session, user: User, topic: Topic) -> set[int]:
    seen = set(db.scalars(select(Attempt.question_id).where(Attempt.user_id == user.id, Attempt.topic_id == topic.id)))
    for ids in db.scalars(select(ChapterTest.question_ids).where(ChapterTest.user_id == user.id,
                                                                 ChapterTest.topic_id == topic.id,
                                                                 or_(ChapterTest.review.is_(None),
                                                                     ChapterTest.review != "reset"))):
        seen |= set(ids or [])  # a reset attempt gives its questions back
    return seen


def attempts_left(db: Session, topic: Topic) -> int:
    """Full mock exams a new student can sit before the chapter's pool runs out (each question is used once)."""
    n = db.scalar(select(func.count(PracticeQuestion.id)).where(PracticeQuestion.topic_id == topic.id,
                                                                 PracticeQuestion.pool == "mock")) or 0
    return n // max(1, exam_format(topic)["questions"])


def unseen_pool(db: Session, user: User, topic: Topic) -> list[PracticeQuestion]:
    seen = _seen_ids(db, user, topic)
    pool = db.scalars(select(PracticeQuestion).where(PracticeQuestion.topic_id == topic.id,
                                                     PracticeQuestion.pool == "mock")).all()
    return [q for q in pool if q.id not in seen]


def _top_up(db: Session, user: User, topic: Topic, need: int) -> list[PracticeQuestion]:
    """Writes new mock questions until the student has `need` unseen ones (a few AI rounds at most)."""
    fresh = unseen_pool(db, user, topic)
    for _ in range(3):
        if len(fresh) >= need or not llm.online():
            break
        try:
            qbank.generate(db, topic.course_code, topic, min(12, need - len(fresh) + 2), pool="mock")
        except llm.LLMUnavailable:
            break
        fresh = unseen_pool(db, user, topic)
    return fresh


def top_up_later(user_id: int, topic_id: int) -> None:
    """After an attempt: prepare the next one in the background so the student does not wait."""
    def work():
        with SessionLocal() as db:
            user, topic = db.get(User, user_id), db.get(Topic, topic_id)
            if user and topic:
                try:  # enough for the next two exams, so the pool never runs dry mid-course
                    _top_up(db, user, topic, 2 * exam_format(topic)["questions"])
                except Exception:  # noqa: BLE001  best effort; the next start tops up again
                    db.rollback()
    threading.Thread(target=work, daemon=True).start()


# ---------- Starting, resuming, answering ----------

def start(db: Session, user: User, topic: Topic, accepted_rules: bool, takeover: bool = False) -> ChapterTest:
    if not accepted_rules:
        raise MockError("Please read and accept the exam rules first.")
    other = active_for_user(db, user)
    if other and other.topic_id != topic.id:
        raise MockError("You already have a mock exam in progress in another chapter. Finish it first.", 409)
    if other:  # same chapter: resume here; the old tab or device stops working
        if not takeover:
            raise MockError("This exam is already open. Continue it here to resume.", 409)
        log(db, other, "takeover", "continued in a new tab or device")
        if other.violations >= max_violations(db):
            _finish(db, other, "auto_submitted", "violations")
            db.commit()
            raise MockError("This exam was submitted automatically: it reached the limit of integrity warnings.", 409)
        other.session_token = secrets.token_urlsafe(24)
        db.commit()
        return other
    fmt = exam_format(topic)
    fresh = _top_up(db, user, topic, fmt["questions"])
    if len(fresh) < fmt["questions"]:
        raise MockError("New exam questions for this chapter are still being prepared. Please try again in a "
                        "minute.", 503)
    chosen = choose(db, topic, fresh, fmt["questions"])
    orders = []
    for q in chosen:
        order = list(range(len(q.options)))
        random.shuffle(order)
        orders.append(order)
    started = now()
    t = ChapterTest(user_id=user.id, course_code=topic.course_code, topic_id=topic.id,
                    question_ids=[q.id for q in chosen], option_orders=orders, answers=[None] * len(chosen),
                    total=len(chosen), time_limit_sec=fmt["minutes"] * 60, started_at=started,
                    deadline=started + timedelta(minutes=fmt["minutes"]), status="active", events=[],
                    violations=0, flagged=False, session_token=secrets.token_urlsafe(24))
    db.add(t)
    db.flush()
    log(db, t, "started")
    db.commit()
    return t


MIN_CALC = MIN_HARD = 0.3  # share of each exam


def choose(db: Session, topic: Topic, fresh: list[PracticeQuestion], n: int) -> list[PracticeQuestion]:
    """Picks n questions: each on a different concept (not near-copies of each other or of a practice question),
    at least 30% calculations and 30% hard where the pool allows, and not too many where the right option is the
    longest one. Order is random."""
    practice = [p for p in db.scalars(select(PracticeQuestion.question).where(PracticeQuestion.topic_id == topic.id,
                                                                            PracticeQuestion.pool == "practice"))]
    fresh = [q for q in fresh if not qbank.defects(q.question, q.options, q.correct_index, q.explanation)]
    cands = [q for q in fresh if not any(qbank.similar(q.question, p) > 0.6 for p in practice)]
    random.shuffle(cands)
    need_calc, need_hard = -(-n * MIN_CALC // 1), -(-n * MIN_HARD // 1)

    def longest(q):
        return len(q.options[q.correct_index]) >= max(len(o) for o in q.options)

    picked: list[PracticeQuestion] = []

    def ok(q, strict=True):
        if q in picked:
            return False
        if strict and any(qbank.similar(q.question, p.question) > 0.4 for p in picked):
            return False
        if strict and longest(q) and sum(longest(p) for p in picked) >= max(1, n * 0.35):
            return False
        return True

    calc = qbank.is_calculation

    def hard(q):
        return q.difficulty == "hard"

    for strict in (True, False):
        for want in ("both", "hard", "calc", "any"):
            for q in cands:
                if len(picked) >= n:
                    break
                h, c = sum(hard(p) for p in picked), sum(calc(p) for p in picked)
                if want == "both" and not (hard(q) and calc(q) and (h < need_hard or c < need_calc)):
                    continue
                if want == "hard" and not (hard(q) and h < need_hard):
                    continue
                if want == "calc" and not (calc(q) and c < need_calc):
                    continue
                if ok(q, strict):
                    picked.append(q)
    random.shuffle(picked)
    return picked[:n]


def _questions(db: Session, t: ChapterTest) -> list[PracticeQuestion]:
    by_id = {q.id: q for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.id.in_(t.question_ids)))}
    return [by_id[i] for i in t.question_ids if i in by_id]


def _check(db: Session, t: ChapterTest, user: User, token: str | None) -> None:
    if t.user_id != user.id:
        raise MockError("Exam not found", 404)
    expire_due(db, user.id)
    db.refresh(t)
    if t.status != "active":
        raise MockError("This exam has finished.", 409)
    if not token or token != t.session_token:
        raise MockError("This exam is now open in another tab or device.", 409)


def paper(db: Session, t: ChapterTest) -> dict:
    """What the student's screen gets: questions in the attempt's order, options shuffled, no key."""
    qs = _questions(db, t)
    orders = t.option_orders or [list(range(len(q.options))) for q in qs]
    answers = t.answers or [None] * len(qs)
    shown = []
    for q, order, a in zip(qs, orders, answers):
        shown.append({"options": [qbank.british(q.options[i]) for i in order], "question": qbank.british(q.question),
                      "difficulty": q.difficulty, "chosen": order.index(a) if a is not None else None})
    topic = db.get(Topic, t.topic_id)
    return {"id": t.id, "status": t.status, "course_code": t.course_code, "topic_id": t.topic_id,
            "chapter_title": topic.title if topic else "", "questions": shown,
            "started_at": utc(t.started_at).isoformat(), "deadline": utc(t.deadline).isoformat(),
            "server_now": now().isoformat(), "seconds_left": max(0, int((utc(t.deadline) - now()).total_seconds())),
            "violations": t.violations, "max_violations": max_violations(db), "flagged": t.flagged}


def save_answer(db: Session, user: User, t: ChapterTest, token: str, n: int, choice: int | None) -> dict:
    _check(db, t, user, token)
    if now() > utc(t.deadline) + timedelta(seconds=GRACE_SECONDS):
        _finish(db, t, "auto_submitted", "deadline")
        db.commit()
        raise MockError("Time is up. Answers given after the deadline are not accepted.", 409)
    if not 0 <= n < len(t.question_ids):
        raise MockError("No such question.")
    order = (t.option_orders or [])[n] if t.option_orders else None
    if choice is not None and (not order or not 0 <= choice < len(order)):
        raise MockError("No such option.")
    answers = list(t.answers or [None] * len(t.question_ids))
    answers[n] = order[choice] if choice is not None else None  # saved as the original option
    t.answers = answers
    db.commit()
    return {"saved": True, "answered": sum(a is not None for a in answers)}


def log(db: Session, t: ChapterTest, kind: str, detail: str | None = None) -> bool:
    """Adds an integrity event. Returns True when it counted as a new violation."""
    events = list(t.events or [])
    stamp = now()
    counted = False
    if kind in VIOLATIONS:
        recent = [e for e in events if e.get("violation") and
                  (stamp - datetime.fromisoformat(e["at"])).total_seconds() < SAME_EVENT_WINDOW]
        same_switch = kind == "left_page" or kind == "fullscreen_exit"
        if not (recent and same_switch and any(e["kind"] in ("left_page", "fullscreen_exit") for e in recent)):
            counted = True
            t.violations = (t.violations or 0) + 1
            if t.violations >= 2:
                t.flagged = True
    events.append({"at": stamp.isoformat(), "kind": kind, "label": event_label(kind, detail),
                   "detail": (detail or "")[:200] or None, "violation": counted})
    t.events = events
    return counted


def record_event(db: Session, user: User, t: ChapterTest, token: str, kind: str, detail: str | None) -> dict:
    if kind not in VIOLATIONS and kind not in INFO:
        raise MockError("Unknown event.")
    _check(db, t, user, token)
    counted = log(db, t, kind, detail)
    limit = max_violations(db)
    finished = False
    if counted and t.violations >= limit:
        _finish(db, t, "auto_submitted", "violations")
        finished = True
    db.commit()
    return {"violations": t.violations, "max_violations": limit, "counted": counted, "flagged": t.flagged,
            "finished": finished, "result": result(db, t) if finished else None}


# ---------- Finishing and marking ----------

def _finish(db: Session, t: ChapterTest, status: str, reason: str) -> None:
    """Marks the attempt from the answers saved on the server."""
    if t.status != "active":
        return
    qs = _questions(db, t)
    answers = (list(t.answers or []) + [None] * len(qs))[: len(qs)]
    correct = sum(1 for q, a in zip(qs, answers) if a == q.correct_index)
    t.answers, t.correct = answers, correct
    t.score = round(correct / len(qs), 2) if qs else 0.0
    t.status, t.submit_reason = status, reason
    deadline = utc(t.deadline)
    t.submitted_at = min(now(), deadline) if reason == "deadline" and deadline else now()
    t.session_token = None
    if reason == "violations":
        t.flagged = True
    log(db, t, "auto_submitted" if status == "auto_submitted" else "submitted",
        {"deadline": "time ran out", "violations": "integrity limit reached"}.get(reason))
    top_up_later(t.user_id, t.topic_id)


def submit(db: Session, user: User, t: ChapterTest, token: str | None) -> dict:
    if t.user_id != user.id:
        raise MockError("Exam not found", 404)
    expire_due(db, user.id)
    db.refresh(t)
    if t.status == "active":
        if token != t.session_token:
            raise MockError("This exam is now open in another tab or device.", 409)
        _finish(db, t, "submitted", "student")
        db.commit()
    return result(db, t)


def result(db: Session, t: ChapterTest) -> dict:
    """The review after the exam: explanations are only sent once the attempt is finished."""
    if t.status == "active":
        raise MockError("The exam is still in progress.", 409)
    qs = _questions(db, t)
    orders = t.option_orders or [list(range(len(q.options))) for q in qs]
    answers = (list(t.answers or []) + [None] * len(qs))[: len(qs)]
    review = []
    for q, order, a in zip(qs, orders, answers):
        review.append({"id": q.id, "question": qbank.british(q.question),
                       "options": [qbank.british(q.options[i]) for i in order],
                       "chosen": order.index(a) if a is not None else None,
                       "correct_index": order.index(q.correct_index), "is_correct": a == q.correct_index,
                       "explanation": qbank.british(qbank.explanation_for(q, order)), "difficulty": q.difficulty})
    return {"id": t.id, "status": t.status, "submit_reason": t.submit_reason, "score": t.score,
            "correct": t.correct, "total": len(qs), "review": review, "flagged": t.flagged,
            "violations": t.violations, "topic_id": t.topic_id, "course_code": t.course_code,
            "submitted_at": utc(t.submitted_at).isoformat() if t.submitted_at else None,
            **student_review_state(t, need_accept(db))}


def staff_row(db: Session, t: ChapterTest, users: dict, topics: dict) -> dict:
    u, tp = users.get(t.user_id), topics.get(t.topic_id)
    return {"id": t.id, "student": u.full_name if u else "?", "student_id": u.username if u else "?",
            "course_code": t.course_code, "chapter": tp.title if tp else "?", "status": t.status,
            "submit_reason": t.submit_reason, "score": t.score, "correct": t.correct, "total": t.total,
            "violations": t.violations or 0, "flagged": bool(t.flagged),
            "review": t.review, "review_label": REVIEWS.get(t.review), "review_reason": t.review_reason,
            "reviewed_at": utc(t.reviewed_at).isoformat() if t.reviewed_at else None,
            "counts": counts(t, need_accept(db)),
            "started_at": utc(t.started_at).isoformat() if t.started_at else None,
            "submitted_at": utc(t.submitted_at).isoformat() if t.submitted_at else None}


def review(db: Session, t: ChapterTest, action: str, reason: str, staff: User) -> None:
    """Staff decision on an attempt: accept (counts even if flagged), void (does not count; the student retakes
    with new questions) or reset (does not count, and the attempt's questions go back into the student's pool;
    an exam still running is ended)."""
    if action not in ("accept", "void", "reset"):
        raise MockError("Choose accept, void or reset.")
    if t.status == "active":
        if action != "reset":
            raise MockError("This exam is still running. Only Reset can end it.", 409)
        t.status, t.session_token, t.submitted_at = "abandoned", None, now()
        log(db, t, "submitted", "ended by staff (reset)")
    t.review = {"accept": "accepted", "void": "voided", "reset": "reset"}[action]
    t.review_reason, t.reviewed_by, t.reviewed_at = reason.strip(), staff.id, now()
    db.commit()
