"""Student portal API: dashboard, Exam Assistant, and My Study Path (plan, chapter practice, chapter tests)."""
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

from .. import chat, exam, marking, student_profile, study_path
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
            if c.has_material:
                path = study_path.overview(db, user, c.code)
                item["path"] = {"next_step": path["next_step"], "progress": path["progress"],
                                "exam_date": path["settings"]["exam_date"] if path["settings"] else None}
        enrolled.append(item)
    recent = db.scalars(select(QueryLog).where(QueryLog.user_id == user.id)
                        .order_by(QueryLog.id.desc()).limit(5)).all()
    return {
        "student": {"name": user.full_name, "student_id": user.iqsf_student_id},
        "courses": enrolled,
        "recent_questions": [{"question": q.question, "store": q.store, "confidence": q.confidence,
                              "at": q.created_at.isoformat()} for q in recent],
    }


class AskBody(BaseModel):
    course_code: str = "auto"
    question: str = Field(min_length=3, max_length=1000)


@router.post("/ask")
def ask(body: AskBody, user: User = Depends(student), db: Session = Depends(get_db)):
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
    return student_profile.start_screen(db, user, None if course == "auto" else course)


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


@router.post("/practice")
def practice(body: PracticeBody, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, body.course_code)
    qs, reason = exam.pick_practice(db, user, body.course_code, body.topic_id, body.count, body.generate_new)
    return {
        "reason": reason,
        "questions": [{"id": q.id, "question": q.question, "options": q.options, "topic_id": q.topic_id,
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
    correct = body.chosen_index == q.correct_index
    db.add(Attempt(user_id=user.id, question_id=q.id, topic_id=q.topic_id, course_code=q.course_code,
                   chosen_index=body.chosen_index, is_correct=correct))
    db.commit()
    topic_state = next(t for t in exam.topic_mastery(db, user, q.course_code) if t["topic_id"] == q.topic_id)
    return {"correct": correct, "correct_index": q.correct_index, "explanation": q.explanation,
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


@router.post("/path/{code}/chapters/{topic_id}/tests")
def start_test(code: str, topic_id: int, user: User = Depends(student), db: Session = Depends(get_db)):
    check_course(db, user, code)
    try:
        test = study_path.start_test(db, user, code, check_topic(db, code, topic_id))
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user, "chapter_test_started", code, detail={"topic_id": topic_id, "test_id": test.id})
    return {
        "test_id": test.id, "time_limit_sec": test.time_limit_sec, "started_at": test.started_at.isoformat(),
        "questions": [{"id": q.id, "question": q.question, "options": q.options, "origin": q.origin}
                      for q in study_path.test_questions(db, test)],
    }


class SubmitBody(BaseModel):
    answers: list[int | None]


@router.post("/tests/{test_id}/submit")
def submit_test(test_id: int, body: SubmitBody, user: User = Depends(student), db: Session = Depends(get_db)):
    test = db.get(ChapterTest, test_id)
    if not test or test.user_id != user.id:
        raise HTTPException(404, "Test not found")
    check_course(db, user, test.course_code)
    try:
        result = study_path.submit_test(db, user, test, body.answers)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user, "chapter_test_submitted", test.course_code,
          detail={"topic_id": test.topic_id, "score": result["score"]})
    return result
