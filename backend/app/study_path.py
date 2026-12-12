"""My Study Path (Module 5, FE-7 to FE-9): one place for the plan, chapter practice and chapter tests.

Everything here is per student AND per course. Nothing in one course reads or changes another course,
so a student with several courses keeps a separate, independent path for each.

How a chapter's status is decided:
  - latest chapter test >= 75%   -> completed  (move on)
  - latest chapter test 50-74%   -> revise     (move on, added to revision)
  - latest chapter test  < 50%   -> redo       (redo the chapter)
  - practised but no test yet    -> in_progress
  - nothing yet                  -> not_started
The weekly schedule is rebuilt from these statuses every time it is shown, so it updates itself.
"""
import math
import random
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import exam, llm, material
from .models import ChapterTest, Document, PracticeQuestion, StudyPlan, Topic, User

PASS = 0.75
REVISE = 0.50
TEST_SIZE = 5
SECONDS_PER_QUESTION = 90

RECOMMENDATION = {
    "completed": "Well done. Move on to the next chapter.",
    "revise": "Move on, and come back to this chapter in revision.",
    "redo": "Redo this chapter: re-read the notes, practise, then retake the test.",
    "not_started": "Read the notes, then practise.",
}


# ---------- Settings (exam date and hours) ----------

def get_settings(db: Session, user: User, course_code: str) -> StudyPlan | None:
    return db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id, StudyPlan.course_code == course_code)
                     .order_by(StudyPlan.id.desc()).limit(1))


def save_settings(db: Session, user: User, course_code: str, exam_date: date, hours_per_week: float) -> StudyPlan:
    if (exam_date - date.today()).days < 7:
        raise ValueError("The exam date must be at least one week away.")
    row = get_settings(db, user, course_code)
    if not row:
        row = StudyPlan(user_id=user.id, course_code=course_code, plan={})
        db.add(row)
    row.exam_date = exam_date.isoformat()
    row.hours_per_week = hours_per_week
    db.commit()
    return row


# ---------- Chapter states ----------

def _tests(db: Session, user: User, course_code: str) -> list[ChapterTest]:
    return list(db.scalars(
        select(ChapterTest).where(ChapterTest.user_id == user.id, ChapterTest.course_code == course_code,
                                  ChapterTest.submitted_at.is_not(None))
        .order_by(ChapterTest.submitted_at)
    ))


def chapter_states(db: Session, user: User, course_code: str) -> list[dict]:
    practice = exam.topic_mastery(db, user, course_code)
    tests_by_topic: dict[int, list[ChapterTest]] = {}
    for t in _tests(db, user, course_code):
        tests_by_topic.setdefault(t.topic_id, []).append(t)

    out = []
    for no, p in enumerate(practice, start=1):
        tests = tests_by_topic.get(p["topic_id"], [])
        latest = tests[-1].score if tests else None
        if latest is not None:
            status = "completed" if latest >= PASS else "revise" if latest >= REVISE else "redo"
            rec = RECOMMENDATION[status]
        elif p["attempts"]:
            status = "in_progress"
            rec = ("Practice shows this chapter is weak. Re-read the notes and practise more before the test."
                   if p["status"] == "weak" else "Practise a little more, or take the chapter test when ready.")
        else:
            status, rec = "not_started", RECOMMENDATION["not_started"]
        out.append({
            "topic_id": p["topic_id"], "chapter": no, "section": p["chapter"], "title": p["title"],
            "est_hours": p["est_hours"],
            "status": status, "recommendation": rec,
            "practice": {"attempts": p["attempts"], "correct": p["correct"],
                         "accuracy": round(p["correct"] / p["attempts"], 2) if p["attempts"] else None,
                         "level": p["status"]},
            "test": {"attempts": len(tests), "latest": latest,
                     "best": max(t.score for t in tests) if tests else None},
        })
    return out


def next_step(chapters: list[dict]) -> dict:
    def pick(status):
        return next((c for c in chapters if c["status"] == status), None)

    for status, text in [
        ("redo", "Redo chapter {ch}: {title}. Your last test was below 50%."),
        ("in_progress", "Finish chapter {ch}: {title}. Practise, then take the chapter test."),
        ("not_started", "Start chapter {ch}: {title}."),
        ("revise", "Revise chapter {ch}: {title}, then retake its test."),
    ]:
        c = pick(status)
        if c:
            return {"topic_id": c["topic_id"], "text": text.format(ch=c["chapter"], title=c["title"]),
                    "status": status}
    return {"topic_id": None, "status": "done",
            "text": "Every chapter is complete. Keep retaking chapter tests to stay exam-ready."}


# ---------- Live schedule ----------

def build_schedule(chapters: list[dict], settings: StudyPlan | None) -> dict | None:
    if not settings:
        return None
    today = date.today()
    exam_day = date.fromisoformat(settings.exam_date)
    hpw = settings.hours_per_week
    days_left = (exam_day - today).days
    base = {"exam_date": settings.exam_date, "hours_per_week": hpw, "days_left": days_left}
    if days_left <= 0:
        return {**base, "weeks": [], "warning": "Your exam date has passed. Set a new date to get a plan."}

    weeks_total = max(1, math.ceil(days_left / 7))
    revision_weeks = 0 if weeks_total <= 1 else 1 if weeks_total <= 4 else 2
    study_weeks = max(1, weeks_total - revision_weeks)

    weight = {"not_started": 1.0, "redo": 0.8, "in_progress": 0.6}
    todo = []
    for c in chapters:  # syllabus order is the suggested order; students may still open any chapter
        if c["status"] in weight:
            h = c["est_hours"] * weight[c["status"]] * (1.3 if c["practice"]["level"] == "weak" else 1.0)
            todo.append((c, h))
    needed = sum(h for _, h in todo)
    capacity = study_weeks * hpw
    scale = min(1.0, capacity / needed) if needed else 1.0
    # spread the work evenly over the study weeks, never above the student's weekly hours
    # (10% headroom so whole chapters fit without spilling into the revision weeks)
    budget = min(hpw, needed * scale / study_weeks * 1.1) if needed else hpw
    budget = max(budget, min(hpw, 2.0))

    weeks, items, used = [], [], 0.0
    for c, h in todo:
        remaining, part = round(max(0.5, h * scale), 1), 0
        while remaining > 0.05:
            space = budget - used
            if space < min(1.0, remaining) and items:  # avoid tiny leftovers at the end of a week
                weeks.append(items)
                items, used = [], 0.0
                space = budget
            take = round(min(remaining, space), 1)
            part += 1
            items.append({"topic_id": c["topic_id"], "chapter": c["chapter"], "title": c["title"], "hours": take,
                          "status": c["status"], "continued": part > 1,
                          "activity": {"not_started": "Notes, practice, then chapter test",
                                       "in_progress": "Practice, then chapter test",
                                       "redo": "Re-read notes, practise, retake test"}[c["status"]]})
            used += take
            remaining = round(remaining - take, 1)
    if items:
        weeks.append(items)

    revise = sorted([c for c in chapters if c["status"] in ("revise", "redo")],
                    key=lambda c: c["test"]["latest"] if c["test"]["latest"] is not None else 0)
    revision_items = [{"topic_id": c["topic_id"], "chapter": c["chapter"], "title": c["title"],
                       "hours": round(hpw / max(1, min(len(revise), 6)), 1), "status": c["status"],
                       "continued": False, "activity": "Revise notes and retake the chapter test"}
                      for c in revise[:6]]
    if not revision_items:
        revision_items = [{"topic_id": None, "chapter": "", "title": "Mixed revision of all chapters", "hours": hpw,
                           "status": "revision", "continued": False,
                           "activity": "Retake chapter tests across the course"}]

    schedule = []
    for i, w in enumerate(weeks):
        schedule.append({"week": i + 1, "starts": (today + timedelta(days=7 * i)).isoformat(), "phase": "study",
                         "items": w, "hours": round(sum(x["hours"] for x in w), 1)})
    start = len(weeks)
    for r in range(max(revision_weeks, 1 if not weeks else 0)):
        d = today + timedelta(days=7 * (start + r))
        if d >= exam_day:
            break
        schedule.append({"week": start + r + 1, "starts": d.isoformat(), "phase": "revision",
                         "items": revision_items, "hours": hpw})
    warning = None
    note = None
    if weeks and budget < hpw - 0.5:
        note = (f"Your chapters need about {budget:.1f} h a week, so the plan is spread evenly until the exam. "
                f"Use the rest of your {hpw:g} h for extra practice and chapter tests.")
    if scale < 1.0:
        warning = (f"Your hours cover about {int(scale * 100)}% of the suggested study time. Time per chapter "
                   "was reduced; add more hours per week or move the exam date if you can.")
    return {**base, "weeks": schedule, "warning": warning, "note": note}


def overview(db: Session, user: User, course_code: str) -> dict:
    chapters = chapter_states(db, user, course_code)
    settings = get_settings(db, user, course_code)
    scores = [c["test"]["latest"] for c in chapters if c["test"]["latest"] is not None]
    return {
        "course_code": course_code,
        "settings": {"exam_date": settings.exam_date, "hours_per_week": settings.hours_per_week,
                     "advice": (settings.plan or {}).get("advice"),
                     "generated_at": (settings.plan or {}).get("generated_at")} if settings else None,
        "chapters": chapters,
        "next_step": next_step(chapters),
        "progress": {
            "total": len(chapters),
            "completed": sum(c["status"] == "completed" for c in chapters),
            "to_revise": sum(c["status"] == "revise" for c in chapters),
            "to_redo": sum(c["status"] == "redo" for c in chapters),
            "average_test": round(sum(scores) / len(scores), 2) if scores else None,
        },
        "schedule": build_schedule(chapters, settings),
    }


# ---------- Plan generation (shown live on screen, step by step) ----------

def _advice_fallback(code: str, chapters: list[dict], sched: dict) -> list[str]:
    weak = [c for c in chapters if c["status"] in ("redo", "revise") or c["practice"]["level"] == "weak"]
    study = [w for w in sched["weeks"] if w["phase"] == "study"]
    tips = [f"Follow the weekly plan in order: {len(study)} study week(s), then revision before your {code} exam."]
    if weak:
        tips.append("Start with the chapters you found hard: " + ", ".join(f"Ch {c['chapter']}" for c in weak[:3]) + ".")
    tips.append("For each chapter: read the notes, practise until most answers are right, then take the chapter test.")
    tips.append("Aim for 75% or more in every chapter test. Below 50% means redo the chapter.")
    return tips


def generate(db: Session, user: User, course_code: str, course_name: str, exam_date: date,
             hours_per_week: float, emit, pace: float = 0.35) -> dict:
    """Builds (or rebuilds) the student's plan for one course, reporting each step through emit(dict)."""
    import time

    def step(key, label, status, detail=None):
        emit({"type": "step", "key": key, "label": label, "status": status, "detail": detail})

    step("syllabus", f"Reading the {course_code} syllabus", "running")
    chapters = chapter_states(db, user, course_code)
    time.sleep(pace)
    total_h = sum(c["est_hours"] for c in chapters)
    step("syllabus", f"Read the {course_code} syllabus", "done", f"{len(chapters)} chapters · about {total_h:g} h of study")

    step("progress", "Checking your progress so far", "running")
    time.sleep(pace)
    practised = sum(c["practice"]["attempts"] > 0 for c in chapters)
    tested = sum(c["test"]["latest"] is not None for c in chapters)
    weak = [c for c in chapters if c["status"] in ("redo", "revise") or c["practice"]["level"] == "weak"]
    step("progress", "Checked your progress", "done",
         f"{practised} practised · {tested} tested · {len(weak)} need extra work" if practised or tested
         else "fresh start: no practice or tests yet")

    step("time", "Working out your time", "running")
    row = save_settings(db, user, course_code, exam_date, hours_per_week)
    days = (exam_date - date.today()).days
    time.sleep(pace)
    step("time", "Worked out your time", "done",
         f"{days} days to the exam · {math.ceil(days / 7)} weeks · {hours_per_week:g} h a week")

    step("schedule", "Building your weekly schedule", "running")
    sched = build_schedule(chapters, row)
    time.sleep(pace)
    n_study = sum(w["phase"] == "study" for w in sched["weeks"])
    n_rev = sum(w["phase"] == "revision" for w in sched["weeks"])
    step("schedule", "Built your weekly schedule", "done",
         f"{n_study} study weeks + {n_rev} revision weeks" + (" · tight on time" if sched.get("warning") else ""))

    step("advice", "Writing your personal study advice", "running")
    advice, source = None, "template"
    if llm.online():
        brief = "; ".join(f"Ch {c['chapter']} {c['title']} ({c['status']}, practice {c['practice']['level']})"
                          for c in chapters)
        try:
            out = llm.generate_json(
                f"You are a study coach for {course_code} {course_name}. The student has {days} days until the exam "
                f"and {hours_per_week:g} hours a week. Plan: {n_study} study weeks then {n_rev} revision weeks. "
                f"Chapters: {brief}. {sched.get('warning') or ''}\n"
                "Write 3 or 4 short, specific, encouraging tips in simple English (max 25 words each) for following "
                "this plan. Mention chapters by number when useful. Only suggest what EduGreet offers: chapter notes, "
                "practice questions, chapter tests and the Exam Assistant (no past papers). Do not invent syllabus facts. "
                'Return JSON {"tips": ["...", "..."]}.',
                temperature=0.4,
            )
            tips = [str(t).strip() for t in (out.get("tips") or []) if str(t).strip()]
            if tips:
                advice, source = tips[:4], "ai"
        except llm.LLMUnavailable:
            pass
    if not advice:
        advice = _advice_fallback(course_code, chapters, sched)
    row.plan = {**(row.plan or {}), "advice": advice,
                "generated_at": datetime.now(timezone.utc).isoformat()}
    db.commit()
    step("advice", "Wrote your study advice", "done", "written by AI" if source == "ai" else "standard advice (AI offline)")

    step("first", "Choosing your first step", "running")
    result = overview(db, user, course_code)
    time.sleep(pace)
    ns = result["next_step"]
    step("first", "Your plan is ready", "done",
         ns["text"])
    return result


# ---------- Chapter detail ----------

def chapter_detail(db: Session, user: User, course_code: str, topic: Topic) -> dict:
    notes = db.scalars(select(Document).where(Document.store == course_code, Document.topic_id == topic.id)).all()
    state = next(c for c in chapter_states(db, user, course_code) if c["topic_id"] == topic.id)
    history = [t for t in _tests(db, user, course_code) if t.topic_id == topic.id]
    return {
        **state,
        "material": material.topic_material(course_code, topic.title),
        "notes": [{"title": d.title, "content": d.content, "source_type": d.source_type} for d in notes],
        "tests": [{"id": t.id, "score": t.score, "correct": t.correct, "total": t.total,
                   "submitted_at": t.submitted_at.isoformat()} for t in reversed(history)],
        "test_format": {"questions": TEST_SIZE, "minutes": TEST_SIZE * SECONDS_PER_QUESTION // 60 + 0.5},
    }


# ---------- Chapter tests ----------

def start_test(db: Session, user: User, course_code: str, topic: Topic) -> ChapterTest:
    pool = list(db.scalars(select(PracticeQuestion).where(PracticeQuestion.topic_id == topic.id)))
    last = db.scalar(select(ChapterTest).where(ChapterTest.user_id == user.id, ChapterTest.topic_id == topic.id)
                     .order_by(ChapterTest.id.desc()).limit(1))
    recent = set(last.question_ids) if last else set()
    fresh = [q for q in pool if q.id not in recent]
    random.shuffle(fresh)
    chosen = fresh[:TEST_SIZE]
    if len(chosen) < TEST_SIZE and llm.online():
        try:  # write new exam-style questions from this chapter's notes so each attempt is different
            chosen += exam._generate_questions(db, course_code, topic, TEST_SIZE - len(chosen))
        except llm.LLMUnavailable:
            pass
    if len(chosen) < TEST_SIZE:
        rest = [q for q in pool if q not in chosen]
        random.shuffle(rest)
        chosen += rest[: TEST_SIZE - len(chosen)]
    if not chosen:
        raise ValueError("There are no questions for this chapter yet.")
    test = ChapterTest(user_id=user.id, course_code=course_code, topic_id=topic.id,
                       question_ids=[q.id for q in chosen], total=len(chosen),
                       time_limit_sec=len(chosen) * SECONDS_PER_QUESTION)
    db.add(test)
    db.commit()
    return test


def test_questions(db: Session, test: ChapterTest) -> list[PracticeQuestion]:
    by_id = {q.id: q for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.id.in_(test.question_ids)))}
    return [by_id[i] for i in test.question_ids if i in by_id]


def submit_test(db: Session, user: User, test: ChapterTest, answers: list[int | None]) -> dict:
    if test.submitted_at:
        raise ValueError("This test has already been submitted.")
    questions = test_questions(db, test)
    answers = (list(answers) + [None] * len(questions))[: len(questions)]
    review, correct = [], 0
    for q, a in zip(questions, answers):
        ok = a == q.correct_index
        correct += ok
        review.append({"id": q.id, "question": q.question, "options": q.options, "chosen": a,
                       "correct_index": q.correct_index, "is_correct": ok, "explanation": q.explanation,
                       "origin": q.origin})
    now = datetime.now(timezone.utc)
    started = test.started_at if test.started_at.tzinfo else test.started_at.replace(tzinfo=timezone.utc)
    test.answers, test.correct, test.submitted_at = answers, correct, now
    test.score = round(correct / len(questions), 2) if questions else 0.0
    db.commit()
    state = next(c for c in chapter_states(db, user, test.course_code) if c["topic_id"] == test.topic_id)
    return {"score": test.score, "correct": correct, "total": len(questions),
            "overtime": (now - started).total_seconds() > test.time_limit_sec + 30,
            "review": review, "chapter": state}
