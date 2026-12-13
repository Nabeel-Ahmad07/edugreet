"""What the Exam Assistant knows about the signed-in student: exam dates, chapter progress, weak topics, marks.

Only the student's own records are read. The figures come straight from the database; the AI never guesses them.
"""
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import exam, llm, material, study_path
from .models import ChatMessage, ChatThread, User

_ME = re.compile(r"\b(i|i'm|im|i've|my|me|mine)\b", re.I)
_STUDY = re.compile(
    r"\b(weak\w*|strong\w*|progress|days?|weeks?|exam date|study|studying|focus|revis\w+|plan|schedule|scores?|"
    r"marks?|results?|track|behind|ready|perform\w*|wrong|improve|next|start|today|chapters?|tests?)\b", re.I)


def _recent_marks(db: Session, user: User, code: str, limit: int = 3) -> list[dict]:
    rows = db.scalars(select(ChatMessage).join(ChatThread, ChatThread.id == ChatMessage.thread_id)
                      .where(ChatThread.user_id == user.id, ChatThread.course_code == code,
                             ChatMessage.role == "assistant")
                      .order_by(ChatMessage.id.desc()).limit(100))
    out = [m.meta["marking"] for m in rows if (m.meta or {}).get("marking")]
    return [{"topic": x.get("title"), "score": x["score"], "out_of": x["out_of"]} for x in out[:limit]]


def _needs_work(c: dict) -> bool:
    """The shared rule from study_path.chapter_states (dashboard, study path and assistant all use it)."""
    return bool(c["needs_work"])


def course_profile(db: Session, user: User, course) -> dict:
    o = study_path.overview(db, user, course.code)
    chapters, sched = o["chapters"], o["schedule"] or {}
    weeks = sched.get("weeks") or []

    def line(c):
        p, t = c["practice"], c["test"]
        facts = []
        if p["attempts"]:
            facts.append(f"{p['correct']} of the last {p['attempts']} practice questions right")
        if t["latest"] is not None:
            facts.append(f"latest mock exam {t['latest']:.0%}")
        if c["needs_work"]:
            facts.append(f"NEEDS WORK: {c['needs_work']}")
        return f"Chapter {c['chapter']} {c['title']}" + (f" ({', '.join(facts)})" if facts else "")

    return {
        "course": f"{course.code} {course.name}",
        "exam_date": o["settings"]["exam_date"] if o["settings"] else "not set yet",
        "days_to_exam": (date.fromisoformat(o["settings"]["exam_date"]) - date.today()).days if o["settings"] else None,
        "study_hours_per_week": o["settings"]["hours_per_week"] if o["settings"] else None,
        "chapters_total": len(chapters),
        "chapters_completed": [line(c) for c in chapters if c["status"] == "completed"],
        "chapters_needing_work": [line(c) for c in chapters if _needs_work(c)],
        "chapters_in_progress": [line(c) for c in chapters if c["status"] == "in_progress" and not _needs_work(c)],
        "chapters_not_started": sum(c["status"] == "not_started" for c in chapters),
        "suggested_next_step": o["next_step"]["text"],
        "plan_this_week": [f"{('Chapter ' + str(i['chapter']) + ' ') if i['chapter'] else ''}{i['title']}: {i['hours']} h"
                           for i in weeks[0]["items"]] if weeks else [],
        "chapters_left_out_of_plan_for_lack_of_time": [f"Chapter {c['chapter']} {c['title']}"
                                                        for c in sched.get("not_covered") or []],
        "recent_marked_answers": [f"{m['topic'] or 'own question'}: {m['score']:g}/{m['out_of']:g}"
                                  for m in _recent_marks(db, user, course.code)],
    }


def study_courses(db: Session, user: User) -> list:
    return [c for c in exam.active_courses(db, user) if c.has_material]


def may_be_about_student(message: str) -> bool:
    """Cheap first check, so ordinary course questions never wait for the second one."""
    return bool(_ME.search(message) and _STUDY.search(message))


def answer_about_student(db: Session, user: User, message: str, history: str, code: str | None) -> str | None:
    """Answers questions like "what should I study today?". None means it is really a course question."""
    courses = study_courses(db, user)
    if code:
        courses = [c for c in courses if c.code == code] or courses
    if not courses:
        return None
    records = [course_profile(db, user, c) for c in courses]
    out = llm.generate_json(
        "You are a friendly study coach inside EduGreet, talking to a CA student. Decide if the MESSAGE asks about "
        "the student's OWN studying: progress, weak chapters, marks, exam date, plan, or what to study next. "
        "A question about accounting or auditing itself is NOT about the student, even if it says 'I' or 'my' "
        "(for example 'how do I record my depreciation' or 'how many marks is question 1 in the exam'). Neither is a question about one answer marked in this conversation ('why did I lose marks?').\n"
        "If it is, answer using ONLY the STUDENT RECORD. Never invent a figure. If there is little or no practice "
        "yet, say so honestly and suggest the next step. If any chapter NEEDS WORK, mention it first when the "
        "student asks what to study or how they are doing. Speak to the student as 'you', simple English, under 130 words, "
        "Markdown bullets allowed. Do not end with a question or an offer. EduGreet offers: chapter notes, practice questions, chapter mock exams and marking of "
        "written answers.\n"
        'Return JSON {"about_student": true|false, "answer": "..."}.\n\n'
        f"TODAY: {date.today():%A %d %B %Y}\nSTUDENT: {user.full_name.split()[0]}\nSTUDENT RECORD: {records}\n\n"
        + (f"CONVERSATION SO FAR:\n{history}\n\n" if history else "") + f"MESSAGE: {message}",
        temperature=0.2,
    )
    text = str(out.get("answer") or "").strip()
    return text if out.get("about_student") is True and text else None


def topic_state(db: Session, user: User, code: str, topic_ids: list[int]) -> dict | None:
    """The chapter an answer mainly came from, with the student's progress in it."""
    if not topic_ids:
        return None
    main = max(dict.fromkeys(topic_ids), key=topic_ids.count)
    return next((c for c in study_path.chapter_states(db, user, code) if c["topic_id"] == main), None)


def personal_note(c: dict | None, code: str) -> dict | None:
    """A short note under an answer when the student has struggled with that chapter."""
    if not c or not _needs_work(c):
        return None
    p, t = c["practice"], c["test"]
    if t["latest"] is not None and c["status"] in ("redo", "revise"):
        text = f"You scored {t['latest']:.0%} in your last mock exam on {c['title']}. A little more practice will help."
    else:
        text = (f"You got {p['attempts'] - p['correct']} of your last {p['attempts']} practice questions wrong in "
                f"{c['title']}. Let's fix that.")
    return {"text": text, "link": f"/student/path/{code}/{c['topic_id']}?tab=practice", "action": "Practise this chapter"}


def start_screen(db: Session, user: User, code: str | None) -> dict:
    """Personal line and question suggestions for the empty chat screen."""
    courses = study_courses(db, user)
    if code:
        courses = [c for c in courses if c.code == code] or courses
    lines, questions = [], ["What should I study today?"]
    for c in courses:
        o = study_path.overview(db, user, c.code)
        bits = []
        if o["settings"]:
            days = (date.fromisoformat(o["settings"]["exam_date"]) - date.today()).days
            if days >= 0:
                bits.append(f"{days} days to your exam")
        hard = [x for x in o["chapters"] if _needs_work(x)]
        if hard:
            bits.append("needs work: " + hard[0]["title"])
        if bits:
            lines.append({"course": c.code, "text": " · ".join(bits)})
        # questions from the chapter to work on next
        target = hard[0]["title"] if hard else next(
            (x["title"] for x in o["chapters"] if x["topic_id"] == o["next_step"]["topic_id"]), None)
        t = next((t for t in material.course_topics(c.code) if t["title"] == target), None)
        if t:
            questions += t["student_questions"][: 3 if len(courses) == 1 else 2]
    return {"lines": lines, "questions": questions[:5]}
