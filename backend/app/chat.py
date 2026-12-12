"""Exam Assistant chats (Module 5): saved conversations, one course per chat, with live progress steps.

A turn works like this:
  1. New chat on "Auto": work out which of the student's courses the question belongs to (supervisor routing).
     The chat is then filed under that course and stays with it.
  2. Follow-up in an existing chat: turn the follow-up into a stand-alone question using the conversation,
     so the search finds the right material ("explain the second point" -> "explain ... under IAS 2").
  3. Search the course store, rephrase and search again if the match is weak, write the answer from the
     sources, then check each sentence against the sources (retrieval/engine.py).
Each step is sent to the screen as it happens, and saved with the answer.
"""
from datetime import datetime, timezone

from sqlalchemy import select

from . import exam, llm, marking, student_profile
from .audit import audit
from .database import SessionLocal
from .models import ChatMessage, ChatThread, Course, KnowledgeGap, User
from .retrieval import engine as rag

HISTORY_MESSAGES = 10  # how much of a chat the assistant remembers


def thread_out(t: ChatThread) -> dict:
    return {"id": t.id, "title": t.title, "course_code": t.course_code,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None}


def message_out(m: ChatMessage) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "meta": m.meta or {},
            "created_at": m.created_at.isoformat() if m.created_at else None}


def _history(db, thread: ChatThread) -> str:
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.thread_id == thread.id)
                      .order_by(ChatMessage.id.desc()).limit(HISTORY_MESSAGES)).all()
    lines = []
    for m in reversed(msgs):
        who = "Student" if m.role == "student" else "Assistant"
        lines.append(f"{who}: {m.content[:1000]}")
    return "\n".join(lines)


def _standalone(question: str, history: str, course_label: str) -> str:
    out = llm.generate_json(
        f"A student is chatting with an exam assistant for {course_label}. Rewrite the student's LATEST message "
        "as one stand-alone search question that makes sense without the conversation (resolve words like "
        "'it', 'this', 'the second one'). Keep the student's own numbers. If it is already stand-alone, "
        'return it unchanged. Return JSON {"question": "..."}.\n\n'
        f"CONVERSATION:\n{history}\n\nLATEST MESSAGE: {question}",
        temperature=0.0,
    )
    q = str(out.get("question") or "").strip()
    return q or question


def _last_marking(db, thread: ChatThread) -> list[tuple[str, str]]:
    """The latest marked answer in the recent part of this chat, so "why did I lose marks?" can be answered."""
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.thread_id == thread.id)
                      .order_by(ChatMessage.id.desc()).limit(HISTORY_MESSAGES)).all()
    for m in msgs:
        mk = (m.meta or {}).get("marking")
        if mk:
            return [("The student's marked answer",
                     f"Question: {mk['question']}\nStudent's answer: {mk.get('answer', '')[:3000]}\n"
                     f"Result:\n{m.content}\nModel answer:\n{mk['model_answer']}")]
    return []


class _Stop(Exception):
    """Ends a turn early with a message for the student."""


class _Turn:
    """One request in a chat: live steps, the course check, and saving both messages."""

    def __init__(self, db, user_id: int, emit):
        self.db, self.emit, self.steps = db, emit, []
        self.user = db.get(User, user_id)
        self.thread: ChatThread | None = None
        self.code: str | None = None
        self.route_reason: str | None = None

    def step(self, key, label, status, detail=None):
        item = {"key": key, "label": label, "status": status, "detail": detail}
        for i, s in enumerate(self.steps):
            if s["key"] == key:
                self.steps[i] = item
                break
        else:
            self.steps.append(item)
        self.emit({"type": "step", **item})

    def load_thread(self, thread_id: int | None):
        if not thread_id:
            return
        t = self.db.get(ChatThread, thread_id)
        if not t or t.user_id != self.user.id:
            raise _Stop("Chat not found")
        self.thread, self.code = t, t.course_code

    def choose_course(self, course_choice: str, question: str):
        """New chat: work out which course it belongs to."""
        if not self.thread:
            self.step("route", "Working out which course this is about", "running")
            self.code, self.route_reason = exam.route_question(self.db, self.user, question, course_choice)
            if self.code is None and self.route_reason == "no access":
                self.step("route", "No access to this course", "done")
                audit(self.db, self.user, "course_access", course_choice, "denied")
                raise _Stop("You are not enrolled in this course")
            self.step("route", f"Filed under {self.code}" if self.code else "No course with study material", "done",
                      self.route_reason)
        self.check_access()

    def check_access(self):
        if self.code and not exam.can_access(self.db, self.user, self.code):
            audit(self.db, self.user, "course_access", self.code, "denied")
            raise _Stop(f"You no longer have access to {self.code}")

    def save_question(self, content: str, title: str, meta: dict | None = None):
        if not self.thread:
            title = title.strip().replace("\n", " ")
            self.thread = ChatThread(user_id=self.user.id, course_code=self.code,
                                     title=title[:57] + "..." if len(title) > 60 else title)
            self.db.add(self.thread)
            self.db.flush()
        self.thread.updated_at = datetime.now(timezone.utc)
        self.db.add(ChatMessage(thread_id=self.thread.id, role="student", content=content, meta=meta or {}))
        self.db.commit()
        self.emit({"type": "thread", "thread": thread_out(self.thread)})

    def save_reply(self, content: str, meta: dict):
        reply = ChatMessage(thread_id=self.thread.id, role="assistant", content=content,
                            meta={"steps": self.steps, "course_code": self.code,
                                  "route_reason": self.route_reason, **meta})
        self.db.add(reply)
        self.thread.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.emit({"type": "message", "message": message_out(reply), "thread": thread_out(self.thread)})


def _run(user_id: int, emit, work) -> None:
    """Runs work(turn) with its own DB session (it runs in a thread) and reports any problem to the screen."""
    db = SessionLocal()
    try:
        work(_Turn(db, user_id, emit))
    except _Stop as e:
        db.rollback()
        emit({"type": "error", "detail": str(e)})
    except Exception as e:  # report instead of leaving the screen waiting
        db.rollback()
        emit({"type": "error", "detail": f"Something went wrong while answering ({type(e).__name__}). Please try again."})
        raise
    finally:
        db.close()


def run_turn(user_id: int, thread_id: int | None, course_choice: str, message: str, emit,
             style: str = "standard") -> None:
    """One question and answer. Reports events through emit(dict)."""
    _run(user_id, emit, lambda t: _answer_turn(t, thread_id, course_choice, message, style))


def _answer_turn(t: _Turn, thread_id, course_choice, message, style) -> None:
    db, user = t.db, t.user
    t.load_thread(thread_id)
    t.check_access()
    history = _history(db, t.thread) if t.thread else ""

    # Is it about the student (progress, weak chapters, exam date) instead of the course?
    about = None
    if llm.online() and student_profile.may_be_about_student(message):
        t.step("record", "Checking your study record", "running")
        wanted = t.code or (course_choice if course_choice != "auto" else None)
        try:
            about = student_profile.answer_about_student(db, user, message, history, wanted)
        except llm.LLMUnavailable:
            about = None
        t.step("record", "Checked your study record", "done",
               "answering from your own progress" if about else "this is a course question")
        if about and not t.thread:
            courses = student_profile.study_courses(db, user)
            t.code = wanted if any(c.code == wanted for c in courses) else courses[0].code
            t.route_reason = "about your own studies"
    if about:
        t.save_question(message, message, {"style": style})
        audit(db, user, "exam_question", t.code, detail={"about": "own progress", "chat": t.thread.id})
        t.save_reply(about, {"kind": "about_you", "style": style})
        return

    t.choose_course(course_choice, message)
    t.save_question(message, message, {"style": style})

    course = db.get(Course, t.code) if t.code else None
    personal = None
    if not course or not course.has_material:
        text = ("None of your enrolled courses has study material in EduGreet yet." if not course else
                f"There is no study material for {t.code} {course.name} in EduGreet yet, so I cannot answer "
                "from course material. Your question has been recorded for staff.")
        if course:
            db.add(KnowledgeGap(store=t.code, question=message, confidence=0.0, channel="portal"))
        result = {"answer": text, "level": "low", "confidence": 0, "sources": [], "removed_claims": [],
                  "corrected_query": None, "mode": "n/a", "gap_id": None}
    else:
        question = message
        if history and llm.online():
            t.step("context", "Reading the conversation so far", "running")
            try:
                question = _standalone(message, history, f"{t.code} {course.name}")
            except llm.LLMUnavailable:
                question = message
            t.step("context", "Understood the follow-up", "done",
                   f'searching for: "{question}"' if question != message else "no rewording needed")

        def learner(topic_ids):
            c = student_profile.topic_state(db, user, t.code, [i for i in topic_ids if i])
            if student_profile.personal_note(c, t.code):
                return f"they find the chapter '{c['title']}' difficult, so go step by step and avoid assuming knowledge"
            return None

        result = rag.answer(db, t.code, question, channel="portal", user=user,
                            store_label=f"{t.code} notes", audience=f"{t.code} {course.name} exam preparation",
                            on_step=t.step, history=history or None, style=style, learner=learner,
                            on_draft=lambda text: t.emit({"type": "draft", "text": text}),
                            extra_sources=_last_marking(db, t.thread))
        audit(db, user, "exam_question", t.code, detail={"confidence": result["confidence"],
                                                         "level": result["level"], "chat": t.thread.id})
        if result["level"] != "low":
            ids = [s["topic_id"] for s in result["sources"] if s["cited"] and s.get("topic_id")]
            personal = student_profile.personal_note(student_profile.topic_state(db, user, t.code, ids), t.code)

    t.save_reply(result["answer"], {
        "level": result["level"], "confidence": result["confidence"], "sources": result["sources"],
        "removed_claims": result["removed_claims"], "corrected_query": result["corrected_query"],
        "mode": result["mode"], "gap_id": result.get("gap_id"), "style": style, "personal": personal})


def run_mark(user_id: int, thread_id: int | None, course_choice: str, answer: str, emit, *,
             ref: str | None = None, question: str | None = None, marks: float | None = None) -> None:
    """Mark my answer: marks one written answer and saves the result in the chat."""
    _run(user_id, emit, lambda t: _mark_turn(t, thread_id, course_choice, answer, ref, question, marks))


def _mark_turn(t: _Turn, thread_id, course_choice, answer, ref, question, marks) -> None:
    db = t.db
    t.load_thread(thread_id)
    if not t.thread and ref:
        course_choice = ref[:6]  # the question already says which course it belongs to
    t.choose_course(course_choice, question or ref)
    course = db.get(Course, t.code) if t.code else None
    if not course or not course.has_material:
        raise _Stop("There is no study material for this course yet, so answers can't be marked.")
    if not llm.online():
        raise _Stop("Marking needs the AI service, which is offline right now. Please try again later.")
    if ref:
        q = marking.find_question(t.code, ref)
        if not q:
            raise _Stop(f"That question isn't in {t.code}.")
        question, marks = q["question"], q["marks"]
    t.save_question(f"Mark my answer.\n\nQuestion ({marks:g} marks): {question}\n\nMy answer: {answer}",
                    f"Marking: {question}",
                    {"kind": "mark", "question": question, "marks": marks, "answer": answer})
    try:
        m = marking.mark(db, t.code, f"{t.code} {course.name}", answer, t.step, ref=ref, question=question, marks=marks)
    except (marking.CannotMark, llm.LLMUnavailable) as e:
        for s in list(t.steps):
            if s["status"] == "running":
                t.step(s["key"], s["label"], "done", "stopped")
        t.save_reply(str(e) if isinstance(e, marking.CannotMark) else
                     "I couldn't mark this just now because the AI service is busy. Please try again in a minute.",
                     {"kind": "mark_failed"})
        return
    audit(db, t.user, "answer_marked", t.code, detail={"score": m["score"], "out_of": m["out_of"], "chat": t.thread.id})
    t.save_reply(marking.summary(m), {"kind": "marking", "marking": {**m, "answer": answer}})
