"""Student portal API: dashboard, Exam Assistant, and My Study Path (plan, chapter practice, chapter mock exams)."""
import json
import queue
import threading
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import chat, exam, llm, marking, mock, student_profile, study_path
from .. import questions as qbank
from ..audit import audit
from ..database import SessionLocal, get_db
from ..models import Attempt, ChapterTest, ChatMessage, ChatThread, Course, KnowledgeGap, PracticeQuestion, QueryLog, Topic, User
from ..retrieval import engine as rag
from ..security import require

router = APIRouter(prefix="/api/student", tags=["student"])
student = require("exam:use")


def check_course(db: Session, user: User, code: str) -> Course:
    course = db.get(Course, code)
    if not course or not exam.can_access(db, user, code):
        audit(db, user, "course_access", code, "denied")
        raise HTTPException(403, "You are not enrolled in this course")
    return course


@router.get("/dashboard")
def dashboard(user: User = Depends(student), db: Session = Depends(get_db)):
    enrolled = []
    for e in user.enrollments:
        c = e.course
        item = {"code": c.code, "name": c.name, "stage": c.stage, "group": c.group, "status": e.status,
                "has_material": c.has_material, "instructors": c.instructors,
                "synced_at": e.synced_at.isoformat() if e.synced_at else None}
        if e.status == "active":
            item["summary"] = exam.course_summary(db, user, c)
            item["summary"]["weak_topics"] = []
            if c.has_material:
                path = study_path.overview(db, user, c.code)
                item["path"] = {"next_step": path["next_step"], "progress": path["progress"],
                                "exam_date": path["settings"]["exam_date"] if path["settings"] else None}
                # the same "needs work" list the study path and the Exam Assistant use
                item["summary"]["weak_topics"] = [
                    {"topic_id": ch["topic_id"], "title": ch["title"], "reason": ch["needs_work"]}
                    for ch in path["chapters"] if ch["needs_work"]]
        enrolled.append(item)
    # recent questions come from the student's chats, so each one opens its chat
    rows = db.execute(select(ChatMessage, ChatThread).join(ChatThread, ChatThread.id == ChatMessage.thread_id)
                      .where(ChatThread.user_id == user.id, ChatMessage.role == "student")
                      .order_by(ChatMessage.id.desc()).limit(5)).all()
    recent = []
    for m, t in rows:
        reply = db.scalar(select(ChatMessage).where(ChatMessage.thread_id == t.id, ChatMessage.id > m.id,
                                                    ChatMessage.role == "assistant").order_by(ChatMessage.id).limit(1))
        meta = (reply.meta or {}) if reply else {}
        mark = (m.meta or {}).get("kind") == "mark"
        text = f"Marked answer: {(m.meta or {}).get('question', '')}" if mark else m.content.split("\n")[0]
        recent.append({"question": text[:200], "thread_id": t.id, "kind": "mark" if mark else "question",
                       "store": meta.get("answered_from") or meta.get("course_code") or t.course_code,
                       "confidence": meta.get("confidence"), "at": m.created_at.isoformat()})
    return {
        "student": {"name": user.full_name, "student_id": user.iqsf_student_id},
        "courses": enrolled,
        "recent_questions": recent,
    }


class AskBody(BaseModel):
    course_code: str = "auto"
    question: str = Field(min_length=3, max_length=1000)


@router.post("/ask")
def ask(body: AskBody, user: User = Depends(student), db: Session = Depends(get_db)):
    """One-off question, e.g. "Ask about this chapter". Same rules as the chat: no answers during a mock exam,
    and requests outside the student's courses are declined without being recorded for staff."""
    if mock.active_for_user(db, user):
        raise HTTPException(409, "You have a mock exam in progress. The Exam Assistant is closed until you submit it.")
    if llm.online():
        try:
            kind = chat._understand(body.question, "", student_profile.study_courses(db, user))["kind"]
        except llm.LLMUnavailable:
            kind = "course"
        if kind in ("off_topic", "chat"):
            return {"answer": chat._off_topic_reply(student_profile.study_courses(db, user)) if kind == "off_topic"
                    else "Hello! Ask me anything about this chapter.", "level": "n/a", "confidence": None,
                    "sources": [], "course_code": None, "route_reason": "not a course question",
                    "removed_claims": [], "mode": "n/a"}
    code, reason = exam.route_question(db, user, body.question, body.course_code)
    if code is None:
        if reason == "no access":
            audit(db, user, "course_access", body.course_code, "denied")
            raise HTTPException(403, "You are not enrolled in this course")
        return {"answer": "None of your enrolled courses has study material in EduGreet yet. IQSF is adding "
                          "material course by course.", "level": "low", "confidence": 0, "sources": [],
                "course_code": None, "route_reason": reason, "removed_claims": [], "mode": "n/a"}
    course = db.get(Course, code)
    if not course.has_material:
        db.add(KnowledgeGap(store=code, question=body.question, confidence=0.0, channel="portal"))
        db.commit()
        return {"answer": f"There is no study material for {code} {course.name} in EduGreet yet, so I cannot "
                          "answer from IQSF material. Your question has been recorded for IQSF staff.",
                "level": "low", "confidence": 0, "sources": [], "course_code": code, "route_reason": reason,
                "removed_claims": [], "mode": "n/a"}
    result = rag.answer(db, code, body.question, channel="portal", user=user,
                        store_label=f"{code} {course.name}", audience=f"{code} {course.name} exam preparation", style="standard")
    audit(db, user, "exam_question", code, detail={"confidence": result["confidence"], "level": result["level"]})
    return {**result, "course_code": code, "course_name": course.name, "route_reason": reason}


# ---------- Exam Assistant chats (saved, one course per chat, live steps) ----------

@router.get("/chats")
def list_chats(user: User = Depends(student), db: Session = Depends(get_db)):
    rows = db.scalars(select(ChatThread).where(ChatThread.user_id == user.id)
                      .order_by(ChatThread.updated_at.desc())).all()
    return [chat.thread_out(t) for t in rows]


def own_thread(db: Session, user: User, thread_id: int) -> ChatThread:
    t = db.get(ChatThread, thread_id)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "Chat not found")
    return t


@router.get("/chats/{thread_id}")
def get_chat(thread_id: int, user: User = Depends(student), db: Session = Depends(get_db)):
    t = own_thread(db, user, thread_id)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.thread_id == t.id).order_by(ChatMessage.id)).all()
    return {"thread": chat.thread_out(t), "messages": [chat.message_out(m) for m in msgs]}


class RenameBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@router.patch("/chats/{thread_id}")
def rename_chat(thread_id: int, body: RenameBody, user: User = Depends(student), db: Session = Depends(get_db)):
    t = own_thread(db, user, thread_id)
    t.title = body.title.strip()
    db.commit()
    return chat.thread_out(t)


@router.delete("/chats/{thread_id}")
def delete_chat(thread_id: int, user: User = Depends(student), db: Session = Depends(get_db)):
    t = own_thread(db, user, thread_id)
    for m in db.scalars(select(ChatMessage).where(ChatMessage.thread_id == t.id)):
        db.delete(m)
    db.flush()  # PostgreSQL refuses to delete the chat while messages still point to it
    db.delete(t)
    db.commit()
    return {"deleted": thread_id}


class SendBody(BaseModel):
    thread_id: int | None = None
    course_code: str = "auto"
    message: str = Field(min_length=2, max_length=2000)
    style: Literal["standard", "quick", "simple"] = "standard"


class MarkBody(BaseModel):
    thread_id: int | None = None
    course_code: str = "auto"
    ref: str | None = None  # a question from the notes, e.g. CAF-01-T04/W1; otherwise give question and marks
    question: str | None = Field(default=None, min_length=10, max_length=3000)
    marks: float | None = Field(default=None, ge=1, le=25)
    answer: str = Field(min_length=10, max_length=8000)


@router.get("/assistant/start")
def assistant_start(course: str = "auto", user: User = Depends(student), db: Session = Depends(get_db)):
    out = student_profile.start_screen(db, user, None if course == "auto" else course)
    active = mock.active_for_user(db, user)
    out["active_mock"] = {"course_code": active.course_code, "topic_id": active.topic_id} if active else None
    return out


@router.get("/courses/{code}/written-questions")
def written_questions(code: str, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, code)
    return marking.questions(db, code)


@router.post("/chats/send")
def send_message(body: SendBody, user: User = Depends(student)):
    """Streams the turn as newline-delimited JSON: steps and the answer as it is written, then the saved answer."""
    return _stream(lambda emit: chat.run_turn(user.id, body.thread_id, body.course_code, body.message.strip(), emit,
                                              style=body.style))


@router.post("/chats/mark")
def mark_answer(body: MarkBody, user: User = Depends(student)):
    """Marks a written answer. Streams like /chats/send."""
    if not body.ref and not (body.question and body.marks):
        raise HTTPException(422, "Give the question and how many marks it is worth.")
    return _stream(lambda emit: chat.run_mark(user.id, body.thread_id, body.course_code, body.answer.strip(), emit,
                                              ref=body.ref, question=body.question, marks=body.marks))


def _stream(run):
    events: queue.Queue = queue.Queue()
    done = object()

    def worker():
        try:
            run(events.put)
        except Exception:
            pass  # already reported to the client by chat.py
        finally:
            events.put(done)

    threading.Thread(target=worker, daemon=True).start()

    def stream():
        while True:
            item = events.get()
            if item is done:
                break
            yield json.dumps(item) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/courses/{code}/topics")
def topics(code: str, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, code)
    return exam.topic_mastery(db, user, code)


class PracticeBody(BaseModel):
    course_code: str
    topic_id: int | None = None
    count: int = Field(default=5, ge=1, le=10)
    generate_new: bool = False


def no_mock_running(db: Session, user: User, code: str) -> None:
    if mock.active_for_user(db, user, code):
        raise HTTPException(409, f"You have a mock exam in progress in {code}. Practice opens again after you submit it.")


@router.post("/practice")
def practice(body: PracticeBody, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, body.course_code)
    no_mock_running(db, user, body.course_code)
    qs, reason = exam.pick_practice(db, user, body.course_code, body.topic_id, body.count, body.generate_new)
    return {
        "reason": reason,
        "questions": [{"id": q.id, "question": qbank.british(q.question), "options": [qbank.british(o) for o in q.options],
                       "topic_id": q.topic_id,
                       "topic": q.topic.title, "origin": q.origin} for q in qs],
    }


class AnswerBody(BaseModel):
    question_id: int
    chosen_index: int = Field(ge=0, le=3)


@router.post("/practice/answer")
def answer_question(body: AnswerBody, user: User = Depends(student), db: Session = Depends(get_db)):
    q = db.get(PracticeQuestion, body.question_id)
    if not q:
        raise HTTPException(404, "Question not found")
    check_course(db, user, q.course_code)
    if q.pool == "mock":
        raise HTTPException(404, "Question not found")
    no_mock_running(db, user, q.course_code)
    correct = body.chosen_index == q.correct_index
    db.add(Attempt(user_id=user.id, question_id=q.id, topic_id=q.topic_id, course_code=q.course_code,
                   chosen_index=body.chosen_index, is_correct=correct))
    db.commit()
    topic_state = next(t for t in exam.topic_mastery(db, user, q.course_code) if t["topic_id"] == q.topic_id)
    return {"correct": correct, "correct_index": q.correct_index,
            "explanation": qbank.british(qbank.explanation_for(q)),
            "topic": topic_state}


# ---------- My Study Path: plan + chapter practice + chapter tests, per course ----------

class PathSettings(BaseModel):
    exam_date: date
    hours_per_week: float = Field(ge=1, le=60)


def check_topic(db: Session, code: str, topic_id: int) -> Topic:
    topic = db.get(Topic, topic_id)
    if not topic or topic.course_code != code:
        raise HTTPException(404, "Chapter not found in this course")
    return topic


@router.get("/path/{code}")
def get_path(code: str, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, code)
    return study_path.overview(db, user, code)


@router.put("/path/{code}/settings")
def set_path(code: str, body: PathSettings, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, code)
    try:
        study_path.save_settings(db, user, code, body.exam_date, body.hours_per_week)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user, "study_plan_saved", code, detail={"exam_date": body.exam_date.isoformat(),
                                                       "hours_per_week": body.hours_per_week})
    return study_path.overview(db, user, code)


@router.post("/path/{code}/generate")
def generate_path(code: str, body: PathSettings, user: User = Depends(student), db: Session = Depends(get_db)):
    """Builds the plan and streams each step as newline-delimited JSON, ending with {"type": "path"}."""
    course = check_course(db, user, code)
    if (body.exam_date - date.today()).days < 7:
        raise HTTPException(400, "The exam date must be at least one week away.")
    user_id, course_name = user.id, course.name
    events: queue.Queue = queue.Queue()
    done = object()

    def worker():
        own = SessionLocal()
        try:
            u = own.get(User, user_id)
            path = study_path.generate(own, u, code, course_name, body.exam_date, body.hours_per_week, events.put)
            audit(own, u, "study_plan_generated", code, detail={"exam_date": body.exam_date.isoformat(),
                                                                 "hours_per_week": body.hours_per_week})
            events.put({"type": "path", "path": path})
        except Exception as e:
            own.rollback()
            events.put({"type": "error", "detail": f"Could not build the plan ({type(e).__name__}). Please try again."})
        finally:
            own.close()
            events.put(done)

    threading.Thread(target=worker, daemon=True).start()

    def stream():
        while True:
            item = events.get()
            if item is done:
                break
            yield json.dumps(item) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/path/{code}/chapters/{topic_id}")
def get_chapter(code: str, topic_id: int, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, code)
    return study_path.chapter_detail(db, user, code, check_topic(db, code, topic_id))


# ---------- Chapter mock exam (rules in mock.py) ----------

def _mock_error(e: mock.MockError):
    raise HTTPException(e.status, e.detail)


def own_attempt(db: Session, user: User, attempt_id: int) -> ChapterTest:
    t = db.get(ChapterTest, attempt_id)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "Exam not found")
    check_course(db, user, t.course_code)
    return t


class MockStart(BaseModel):
    accepted_rules: bool = False
    takeover: bool = False  # continue an open attempt here; the other tab or device stops working


@router.post("/path/{code}/chapters/{topic_id}/mock")
def start_mock(code: str, topic_id: int, body: MockStart, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, code)
    topic = check_topic(db, code, topic_id)
    try:
        t = mock.start(db, user, topic, body.accepted_rules, body.takeover)
    except mock.MockError as e:
        _mock_error(e)
    audit(db, user, "mock_exam_started", code, detail={"topic_id": topic_id, "attempt": t.id,
                                                       "takeover": body.takeover})
    return {"token": t.session_token, **mock.paper(db, t)}


@router.get("/mock/{attempt_id}")
def get_mock(attempt_id: int, token: str | None = None, user: User = Depends(student), db: Session = Depends(get_db)):
    """Resume after a refresh (same questions, remaining time), or the review once finished."""
    t = own_attempt(db, user, attempt_id)
    mock.expire_due(db, user.id)
    db.refresh(t)
    if t.status != "active":
        return {"finished": True, "result": mock.result(db, t)}
    if not token or token != t.session_token:
        return {"finished": False, "elsewhere": True, "id": t.id, "topic_id": t.topic_id,
                "course_code": t.course_code}
    mock.log(db, t, "resumed")
    db.commit()
    return {"finished": False, "elsewhere": False, "token": token, **mock.paper(db, t)}


class MockAnswer(BaseModel):
    token: str
    n: int = Field(ge=0)
    choice: int | None = Field(default=None, ge=0, le=5)


@router.put("/mock/{attempt_id}/answer")
def mock_answer(attempt_id: int, body: MockAnswer, user: User = Depends(student), db: Session = Depends(get_db)):
    t = own_attempt(db, user, attempt_id)
    try:
        return mock.save_answer(db, user, t, body.token, body.n, body.choice)
    except mock.MockError as e:
        _mock_error(e)


class MockEvent(BaseModel):
    token: str
    kind: str = Field(max_length=30)
    detail: str | None = Field(default=None, max_length=200)


@router.post("/mock/{attempt_id}/event")
def mock_event(attempt_id: int, body: MockEvent, user: User = Depends(student), db: Session = Depends(get_db)):
    t = own_attempt(db, user, attempt_id)
    try:
        out = mock.record_event(db, user, t, body.token, body.kind, body.detail)
    except mock.MockError as e:
        _mock_error(e)
    if out["finished"]:
        audit(db, user, "mock_exam_auto_submitted", t.course_code,
              detail={"attempt": t.id, "reason": "integrity limit", "violations": out["violations"]})
    return out


class MockSubmit(BaseModel):
    token: str | None = None


@router.post("/mock/{attempt_id}/submit")
def submit_mock(attempt_id: int, body: MockSubmit, user: User = Depends(student), db: Session = Depends(get_db)):
    t = own_attempt(db, user, attempt_id)
    try:
        result = mock.submit(db, user, t, body.token)
    except mock.MockError as e:
        _mock_error(e)
    audit(db, user, "mock_exam_submitted", t.course_code,
          detail={"attempt": t.id, "score": result["score"], "reason": result["submit_reason"],
                  "flagged": result["flagged"]})
    state = next(c for c in study_path.chapter_states(db, user, t.course_code) if c["topic_id"] == t.topic_id)
    return {**result, "chapter": state}
