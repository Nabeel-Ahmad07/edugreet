"""Exam Preparation Engine (Module 5).

- Supervisor routing of a question to the right course store        (FE-2)
- Topic mastery and weak-topic flagging from practice attempts       (FE-8)
- Practice questions: question bank + Gemini-generated, grounded     (FE-7)
- The study plan, chapter tests and recommendations live in study_path.py (FE-9)
"""
import math
import random
import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import llm
from .models import Attempt, Chunk, Course, Enrollment, PracticeQuestion, Topic, User
from .retrieval import engine as rag


# ---------- Access ----------

def active_courses(db: Session, user: User) -> list[Course]:
    rows = db.scalars(
        select(Course).join(Enrollment, Enrollment.course_code == Course.code)
        .where(Enrollment.user_id == user.id, Enrollment.status == "active")
    ).all()
    return list(rows)


def can_access(db: Session, user: User, code: str) -> bool:
    return any(c.code == code for c in active_courses(db, user))


# ---------- Supervisor routing (FE-2) ----------

def route_question(db: Session, user: User, question: str, selected: str) -> tuple[str | None, str]:
    """Pick the course store for a question. Returns (course_code, reason)."""
    courses = active_courses(db, user)
    if selected and selected != "auto":
        return (selected, "selected by student") if any(c.code == selected for c in courses) else (None, "no access")
    with_material = [c for c in courses if c.has_material]
    if not with_material:
        return None, "none of your courses has study material yet"
    # 1. explicit course code in the question, e.g. "CAF 8" or "caf-01"
    for c in with_material:
        num = int(c.code.split("-")[1])
        if re.search(rf"\b{c.stage}[\s-]?0?{num}\b", question, re.I):
            return c.code, "course named in the question"
    if len(with_material) == 1:
        return with_material[0].code, "only course with material"
    # 2. best retrieval match across the student's course stores
    best, best_conf = None, -1.0
    for c in with_material:
        _, conf = rag.search(db, c.code, question, k=3)
        if conf > best_conf:
            best, best_conf = c.code, conf
    return best, f"best matching course store (match {best_conf:.2f})"


# ---------- Mastery (FE-8) ----------

def topic_mastery(db: Session, user: User, course_code: str) -> list[dict]:
    topics = db.scalars(select(Topic).where(Topic.course_code == course_code).order_by(Topic.order)).all()
    attempts = db.scalars(
        select(Attempt).where(Attempt.user_id == user.id, Attempt.course_code == course_code)
        .order_by(Attempt.created_at)
    ).all()
    by_topic: dict[int, list[bool]] = defaultdict(list)
    for a in attempts:
        by_topic[a.topic_id].append(a.is_correct)
    out = []
    for t in topics:
        results = by_topic.get(t.id, [])[-10:]  # last 10 attempts: recent performance matters most
        n, correct = len(results), sum(results)
        # Smoothed estimate (Beta(1,1) prior): avoids 0% or 100% after one answer
        mastery = (correct + 1) / (n + 2)
        if n == 0:
            status = "not_started"
        elif n >= 2 and mastery < 0.5:
            status = "weak"
        elif n >= 3 and mastery >= 0.75:
            status = "strong"
        else:
            status = "learning"
        out.append({"topic_id": t.id, "chapter": t.chapter, "title": t.title, "attempts": n, "correct": correct,
                    "mastery": round(mastery, 2), "status": status, "est_hours": t.est_hours})
    return out


def course_summary(db: Session, user: User, course: Course) -> dict:
    m = topic_mastery(db, user, course.code) if course.has_material else []
    started = [t for t in m if t["attempts"] > 0]
    total_attempts = sum(t["attempts"] for t in m)
    total_correct = sum(t["correct"] for t in m)
    return {
        "topics": len(m),
        "topics_started": len(started),
        "coverage": round(len(started) / len(m), 2) if m else 0,
        "accuracy": round(total_correct / total_attempts, 2) if total_attempts else None,
        "attempts": total_attempts,
        "weak_topics": [t["title"] for t in m if t["status"] == "weak"],
    }


# ---------- Practice questions (FE-7) ----------

def _generate_questions(db: Session, course_code: str, topic: Topic, count: int) -> list[PracticeQuestion]:
    chunks = db.scalars(select(Chunk).where(Chunk.store == course_code, Chunk.topic_id == topic.id)).all()
    if not chunks:
        return []
    chunks = random.sample(chunks, len(chunks))  # a different part of the chapter each time
    material = "\n\n".join(c.text for c in chunks)[:8000]
    out = llm.generate_json(
        f"You write CA (ICAP) exam practice questions for the course {course_code}, topic '{topic.title}'.\n"
        f"Write {count} multiple-choice questions in the style of professional exam objective questions. "
        "Use ONLY facts in the MATERIAL. Mix concept questions and short numerical scenarios where the material "
        "allows. Each question has exactly 4 options and one correct answer. The explanation must say why the "
        "answer is right, using the material.\n"
        'Return JSON {"questions": [{"q": "...", "options": ["...","...","...","..."], "answer": 0, '
        '"explanation": "..."}]}\n\nMATERIAL:\n' + material,
        temperature=0.7,
    )
    saved = []
    for q in out.get("questions", [])[:count]:
        opts = q.get("options") or []
        ans = q.get("answer")
        if not q.get("q") or len(opts) != 4 or not isinstance(ans, int) or not 0 <= ans < 4:
            continue  # reject malformed questions
        pq = PracticeQuestion(course_code=course_code, topic_id=topic.id, question=str(q["q"]),
                              options=[str(o) for o in opts], correct_index=ans,
                              explanation=str(q.get("explanation", "")), origin="generated",
                              source_chunk_ids=[c.id for c in chunks])
        db.add(pq)
        saved.append(pq)
    db.commit()
    return saved


def pick_practice(db: Session, user: User, course_code: str, topic_id: int | None, count: int,
                  generate_new: bool) -> tuple[list[PracticeQuestion], str]:
    mastery = topic_mastery(db, user, course_code)
    if topic_id:
        target_ids = [topic_id]
        reason = "selected topic"
    else:
        # Weak topics first, then not started, then learning; strong topics last
        rank = {"weak": 0, "not_started": 1, "learning": 2, "strong": 3}
        ordered = sorted(mastery, key=lambda t: (rank[t["status"]], t["mastery"]))
        target_ids = [t["topic_id"] for t in ordered[:3]]
        reason = "focus on your weakest and unstarted topics"

    answered = {a.question_id for a in db.scalars(select(Attempt).where(Attempt.user_id == user.id))}
    questions: list[PracticeQuestion] = []
    if generate_new and llm.online():
        per_topic = max(1, math.ceil(count / len(target_ids)))
        for tid in target_ids:
            topic = db.get(Topic, tid)
            try:
                questions += _generate_questions(db, course_code, topic, per_topic)
            except llm.LLMUnavailable:
                break
            if len(questions) >= count:
                break
    if len(questions) < count:
        pool = db.scalars(select(PracticeQuestion).where(PracticeQuestion.course_code == course_code,
                                                         PracticeQuestion.topic_id.in_(target_ids))).all()
        fresh = [q for q in pool if q.id not in answered and q not in questions]
        seen = [q for q in pool if q.id in answered and q not in questions]
        random.shuffle(fresh)
        random.shuffle(seen)
        questions += (fresh + seen)[: count - len(questions)]
    if len(questions) < count and not topic_id:
        rest = db.scalars(select(PracticeQuestion).where(PracticeQuestion.course_code == course_code)).all()
        extra = [q for q in rest if q not in questions]
        random.shuffle(extra)
        questions += extra[: count - len(questions)]
    return questions[:count], reason
