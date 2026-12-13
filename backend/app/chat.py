"""Exam Assistant chats (Module 5): saved conversations with live progress steps.

A turn works like this:
  1. Understand the message (one AI call): turn a follow-up into a stand-alone question using the conversation,
     and decide what it is: a course question, a question about the student's own studies, small talk, or
     something outside the student's courses (a cover letter, the weather). Only course questions are searched,
     and only an unanswered course question is recorded for staff.
  2. Pick the course for this question. An "Auto" chat is not tied to a course: every question goes to the
     course it belongs to. A chat started on one course stays there, but a question that clearly belongs to
     another of the student's courses is answered from that course, and the answer says so.
  3. Search the course store, rephrase and search again if the match is weak, write the answer from the
     sources, then check each sentence against the sources (retrieval/engine.py). A weak answer is first tried
     in the student's other courses before it is recorded as a knowledge gap.
While a mock exam is in progress the assistant is closed (mock.py).
Each step is sent to the screen as it happens, and saved with the answer.
"""
import re
from datetime import datetime, timezone

from sqlalchemy import select

from . import exam, llm, marking, mock, student_profile
from .audit import audit
from .database import SessionLocal
from .models import ChatMessage, ChatThread, Course, KnowledgeGap, User
from .retrieval import engine as rag

HISTORY_MESSAGES = 10  # how much of a chat the assistant remembers
SWITCH_MIN = 0.55      # another course must match at least this well to take over a question
SWITCH_MARGIN = 0.20   # ... and this much better than the chat's own course

_CHAT = re.compile(r"^\s*(hi+|hello+|hey+|salam|assalam[ou] ?alaikum|aoa|thanks?( you)?|thank u|thx|ok(ay)?|"
                   r"good (morning|afternoon|evening)|bye|shukriya|jazakallah)[\s!.,]*$", re.I)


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


def _understand(message: str, history: str, courses: list) -> dict:
    """One AI call: the stand-alone question and what kind of message it is."""
    names = "; ".join(f"{c.code} {c.name}" for c in courses) or "none"
    out = llm.generate_json(
        "A CA student in Pakistan is chatting with the EduGreet Exam Assistant. Their courses: " + names + ".\n"
        "1. Rewrite the LATEST message as one stand-alone question that makes sense without the conversation "
        "(resolve 'it', 'this', 'the second one'; keep the student's numbers; unchanged if already stand-alone).\n"
        "2. kind, one of:\n"
        "- course: about accounting, auditing, tax, law, finance, ICAP exams, IFRS/IAS/ISA or any topic a CA course "
        "could teach, even if it is not obviously in the courses listed\n"
        "- own_study: about the student's OWN progress, weak chapters, scores, exam date, plan, or what to study\n"
        "- chat: only a greeting, thanks or small talk\n"
        "- off_topic: anything else, e.g. writing a cover letter, CV or essay, jobs, coding, news, weather, jokes, "
        "general knowledge, personal advice, or asking the assistant to do non-study work\n"
        'Return JSON {"question": "...", "kind": "course|own_study|chat|off_topic"}.\n\n'
        + (f"CONVERSATION:\n{history}\n\n" if history else "") + f"LATEST MESSAGE: {message}",
        temperature=0.0,
    )
    kind = out.get("kind") if out.get("kind") in ("course", "own_study", "chat", "off_topic") else "course"
    return {"question": str(out.get("question") or "").strip() or message, "kind": kind}


def _off_topic_reply(courses: list) -> str:
    names = ", ".join(sorted(c.code for c in courses)) or "your courses"
    return ("Sorry, I can only help with your studies in " + names + ": explaining topics, working through "
            "calculations, planning what to study, and marking your written answers. Ask me anything from "
            "those courses.")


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
        """New chat, or an Auto chat: work out which course it belongs to."""
        if not self.code:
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
    if course_choice and course_choice != "auto" and not t.thread and not exam.can_access(db, user, course_choice):
        audit(db, user, "course_access", course_choice, "denied")
        raise _Stop("You are not enrolled in this course")
    active = mock.active_for_user(db, user)
    if active:
        raise _Stop(f"You have a mock exam in progress ({active.course_code}). The Exam Assistant is closed "
                    "until you submit it.")
    history = _history(db, t.thread) if t.thread else ""
    courses = student_profile.study_courses(db, user)
    # The chat's own course: fixed when the student chose one, None for an Auto chat
    fixed = t.thread.course_code if t.thread else (course_choice if course_choice not in (None, "", "auto") else None)
    t.code = fixed

    # 1. Understand the message
    question, kind = message, "course"
    if _CHAT.match(message):
        kind = "chat"
    elif llm.online():
        t.step("understand", "Reading your message", "running")
        try:
            u = _understand(message, history, courses)
            question, kind = u["question"], u["kind"]
        except llm.LLMUnavailable:
            pass
        t.step("understand", "Read your message", "done",
               {"course": f'question: "{question}"' if question != message else "a course question",
                "own_study": "about your own studies", "chat": "small talk",
                "off_topic": "outside your courses"}[kind])

    if kind in ("chat", "off_topic"):
        t.route_reason = "not a course question"
        t.save_question(message, message, {"style": style})
        text = (_off_topic_reply(courses) if kind == "off_topic" else
                "Hello! Ask me anything from your courses, or try \"What should I study today?\"" if not
                re.search(r"thank|shukriya|jazak|thx", message, re.I) else "You're welcome! Good luck with your studies.")
        audit(db, user, "exam_question", t.code or "all courses", detail={"kind": kind, "chat": t.thread.id})
        t.save_reply(text, {"kind": kind, "style": style})
        return

    # 2. About the student's own studies
    if kind == "own_study" or (kind == "course" and student_profile.may_be_about_student(message)):
        t.step("record", "Checking your study record", "running")
        try:
            about = student_profile.answer_about_student(db, user, message, history, fixed) if llm.online() else None
        except llm.LLMUnavailable:
            about = None
        t.step("record", "Checked your study record", "done",
               "answering from your own progress" if about else "this is a course question")
        if about:
            t.route_reason = "about your own studies"
            t.save_question(message, message, {"style": style})
            audit(db, user, "exam_question", t.code or "all courses", detail={"about": "own progress", "chat": t.thread.id})
            t.save_reply(about, {"kind": "about_you", "style": style})
            return

    # 3. Pick the course for this question
    t.step("route", "Working out which course this is about", "running")
    if not courses:
        t.step("route", "No course with study material", "done")
        t.save_question(message, message, {"style": style})
        t.save_reply("None of your enrolled courses has study material in EduGreet yet.",
                     {"level": "low", "confidence": 0, "sources": [], "style": style})
        return
    scores = exam.course_scores(db, user, question)
    named = exam.named_course(courses, message) or exam.named_course(courses, question)
    note = None
    if fixed:
        code, t.route_reason = fixed, "this chat's course"
        best = max(scores, key=scores.get)
        if named and named != fixed:
            code, t.route_reason = named, "course named in the question"
        elif (best != fixed and scores[best] >= SWITCH_MIN
              and scores[best] - scores.get(fixed, 0) >= SWITCH_MARGIN):
            code, t.route_reason = best, f"belongs to {best} (match {scores[best]:.0%} vs {scores.get(fixed, 0):.0%})"
        if code != fixed:
            note = f"_This is a {code} topic, so I answered from your {code} notes._"
    else:
        code = named or max(scores, key=scores.get)
        t.route_reason = "course named in the question" if named else f"best matching course (match {scores[code]:.0%})"
    t.step("route", f"Answering from {code}", "done", t.route_reason)
    t.code = fixed  # an Auto chat is saved without a course
    t.save_question(message, message, {"style": style})
    t.code = code

    # 4. Answer, and only record a real gap
    def learner_for(c):
        def learner(topic_ids):
            st = student_profile.topic_state(db, user, c, [i for i in topic_ids if i])
            if student_profile.personal_note(st, c):
                return f"they find the chapter '{st['title']}' difficult, so go step by step and avoid assuming knowledge"
            return None
        return learner

    def ask(c):
        course = db.get(Course, c)
        return rag.answer(db, c, question, channel="portal", user=user, store_label=f"{c} notes",
                          audience=f"{c} {course.name} exam preparation", on_step=t.step,
                          history=history or None, style=style, learner=learner_for(c),
                          on_draft=lambda text: t.emit({"type": "draft", "text": text}),
                          extra_sources=_last_marking(db, t.thread), log_gap=False)

    result = ask(code)
    if result["level"] == "low":
        others = sorted((c for c in scores if c != code and scores[c] >= SWITCH_MIN), key=scores.get, reverse=True)
        if others:
            t.step("other", f"Checking your {others[0]} notes too", "running")
            second = ask(others[0])
            if second["level"] != "low":
                result, code = second, others[0]
                note = f"_This is a {code} topic, so I answered from your {code} notes._"
            t.step("other", f"Checked your {others[0]} notes", "done",
                   "answered from there" if second["level"] != "low" else "not there either")
    t.code = code
    if result["level"] == "low":
        gap = KnowledgeGap(store=code, question=question, confidence=result["confidence"], channel="portal")
        db.add(gap)
        db.flush()
        result["gap_id"] = gap.id
    audit(db, user, "exam_question", code, detail={"confidence": result["confidence"],
                                                   "level": result["level"], "chat": t.thread.id})
    personal = None
    if result["level"] != "low":
        ids = [s["topic_id"] for s in result["sources"] if s["cited"] and s.get("topic_id")]
        personal = student_profile.personal_note(student_profile.topic_state(db, user, code, ids), code)
    text = f"{note}\n\n{result['answer']}" if note and result["level"] != "low" else result["answer"]
    t.save_reply(text, {
        "level": result["level"], "confidence": result["confidence"], "sources": result["sources"],
        "removed_claims": result["removed_claims"], "corrected_query": result["corrected_query"],
        "mode": result["mode"], "gap_id": result.get("gap_id"), "style": style, "personal": personal,
        "answered_from": code, "switched": bool(note and result["level"] != "low")})


def run_mark(user_id: int, thread_id: int | None, course_choice: str, answer: str, emit, *,
             ref: str | None = None, question: str | None = None, marks: float | None = None) -> None:
    """Mark my answer: marks one written answer and saves the result in the chat."""
    _run(user_id, emit, lambda t: _mark_turn(t, thread_id, course_choice, answer, ref, question, marks))


def _mark_turn(t: _Turn, thread_id, course_choice, answer, ref, question, marks) -> None:
    db = t.db
    t.load_thread(thread_id)
    active = mock.active_for_user(db, t.user)
    if active:
        raise _Stop(f"You have a mock exam in progress ({active.course_code}). Marking is closed until you submit it.")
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
