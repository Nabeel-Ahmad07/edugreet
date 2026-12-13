"""My Study Path (Module 5, FE-7 to FE-9): one place for the plan, chapter practice and chapter tests.

Everything here is per student AND per course. Nothing in one course reads or changes another course,
so a student with several courses keeps a separate, independent path for each.

How a chapter's status is decided (the chapter test is now the mock exam, see mock.py):
  - latest mock exam >= 75%   -> completed  (move on)
  - latest mock exam 50-74%   -> revise     (move on, added to revision)
  - latest mock exam  < 50%   -> redo       (redo the chapter)
  - practised but no exam yet -> in_progress
  - nothing yet               -> not_started
"needs_work" on each chapter is the ONE list of chapters that need attention (revise, redo, or weak in practice).
The dashboard, the study path, the Exam Assistant header and its "study record" answers all read it from here.

The weekly schedule is rebuilt from these statuses every time it is shown, so it updates itself:
  - weeks run from today up to the day BEFORE the exam; nothing is ever scheduled on or after exam day
  - a part week gets part of the weekly hours (weekly hours x days / 7), so the total never exceeds the time left
  - when the time is short, chapters are chosen by syllabus weight and the plan says which chapters it leaves out,
    instead of squeezing every chapter into a few minutes
  - revision weeks give weak chapters a fair share and always keep mixed revision of the whole course
"""
import hashlib
import json
import math
import threading
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .text import plural
from . import exam, llm, material, mock
from .database import SessionLocal
from .models import ChapterTest, Course, Document, StudyPlan, Topic, User

PASS = 0.75
REVISE = 0.50
FINISHED = ("submitted", "auto_submitted")

RECOMMENDATION = {
    "completed": "Well done. Move on to the next chapter.",
    "revise": "Move on, and come back to this chapter in revision.",
    "redo": "Redo this chapter: re-read the notes, practise, then take a new mock exam.",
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
    """Finished attempts that count (not voided or reset; flagged ones only once accepted, when that setting is on)."""
    flag_rule = mock.need_accept(db)
    return [t for t in db.scalars(
        select(ChapterTest).where(ChapterTest.user_id == user.id, ChapterTest.course_code == course_code,
                                  ChapterTest.status.in_(FINISHED), ChapterTest.submitted_at.is_not(None))
        .order_by(ChapterTest.submitted_at)) if mock.counts(t, flag_rule)]


def needs_work(status: str, practice_level: str, latest: float | None) -> str | None:
    """Why a chapter needs attention, or None. The single rule every screen uses."""
    if status == "redo":
        return f"mock exam {latest:.0%}: redo the chapter"
    if status == "revise":
        return f"mock exam {latest:.0%}: revise"
    if practice_level == "weak":
        return "weak in practice"
    return None


def chapter_states(db: Session, user: User, course_code: str) -> list[dict]:
    mock.expire_due(db, user.id)  # an exam whose time ran out counts straight away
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
            rec = ("Practice shows this chapter is weak. Re-read the notes and practise more before the mock exam."
                   if p["status"] == "weak" else "Practise a little more, or take the mock exam when ready.")
        else:
            status, rec = "not_started", RECOMMENDATION["not_started"]
        out.append({
            "topic_id": p["topic_id"], "chapter": no, "section": p["chapter"], "title": p["title"],
            "est_hours": p["est_hours"],
            "status": status, "recommendation": rec,
            "needs_work": needs_work(status, p["status"], latest),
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
        ("redo", "Redo chapter {ch}: {title}. Your last mock exam was below 50%."),
        ("in_progress", "Finish chapter {ch}: {title}. Practise, then take the mock exam."),
        ("not_started", "Start chapter {ch}: {title}."),
        ("revise", "Revise chapter {ch}: {title}, then retake its mock exam."),
    ]:
        c = pick(status)
        if c:
            return {"topic_id": c["topic_id"], "text": text.format(ch=c["chapter"], title=c["title"]),
                    "status": status}
    return {"topic_id": None, "status": "done",
            "text": "Every chapter is complete. Keep retaking mock exams to stay exam-ready."}


# ---------- Live schedule ----------

def _section_weights(code: str) -> dict[str, float]:
    """Midpoint of each syllabus section's exam weight, e.g. "30-40" -> 35."""
    try:
        data = json.loads((material.MATERIAL_DIR / code / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for sec in data.get("syllabus_sections") or []:
        nums = [float(x) for x in str(sec.get("weight_percent") or "").replace("%", "").split("-") if x.strip()]
        if nums:
            out[sec["section"]] = sum(nums) / len(nums)
    return out


def half(h: float) -> float:
    """Hours to the nearest half hour (plans never show 9.9 h or 0.2 h)."""
    return round(h * 2) / 2


def half_up(h: float) -> float:
    return max(0.5, math.ceil(h * 2 - 1e-9) / 2)


def _weeks(today: date, exam_day: date, hpw: float) -> list[dict]:
    """Calendar weeks from today to the day before the exam, each with its share of the weekly hours."""
    out, start = [], today
    while start < exam_day:
        end = min(start + timedelta(days=6), exam_day - timedelta(days=1))
        days = (end - start).days + 1
        out.append({"starts": start, "ends": end, "days": days, "cap": math.floor(hpw * days / 7 * 2) / 2})
        start = end + timedelta(days=1)
    return out


ACTIVITY = {"not_started": "Notes, practice, then mock exam", "in_progress": "Practice, then mock exam",
            "redo": "Re-read notes, practise, retake mock exam"}


def build_schedule(chapters: list[dict], settings: StudyPlan | None, code: str | None = None) -> dict | None:
    if not settings:
        return None
    today = date.today()
    exam_day = date.fromisoformat(settings.exam_date)
    hpw = settings.hours_per_week
    days_left = (exam_day - today).days  # study days: today up to the day before the exam
    base = {"exam_date": settings.exam_date, "hours_per_week": hpw, "days_left": days_left}
    if days_left <= 0:
        return {**base, "weeks": [], "available_hours": 0, "planned_hours": 0, "not_covered": [],
                "warning": "Your exam date has passed. Set a new date to get a plan."}

    weeks = _weeks(today, exam_day, hpw)
    available = round(sum(w["cap"] for w in weeks), 1)
    full_weeks = sum(w["days"] >= 4 for w in weeks)
    n_rev = 0 if full_weeks <= 1 else 1 if full_weeks <= 4 else 2  # revision weeks at the end
    # a short last week is joined to the revision time before it
    rev_idx = set(range(len(weeks) - n_rev - (1 if n_rev and weeks[-1]["days"] < 4 else 0), len(weeks))) if n_rev else set()
    study = [w for i, w in enumerate(weeks) if i not in rev_idx]
    revision = [w for i, w in enumerate(weeks) if i in rev_idx]
    capacity = round(sum(w["cap"] for w in study), 1)

    # what each unfinished chapter needs
    factor = {"not_started": 1.0, "redo": 0.8, "in_progress": 0.6}
    todo = []
    for c in chapters:
        if c["status"] in factor:
            need = c["est_hours"] * factor[c["status"]] * (1.3 if c["practice"]["level"] == "weak" else 1.0)
            todo.append({"c": c, "need": round(need, 1)})
    needed = round(sum(x["need"] for x in todo), 1)

    # Enough time: everything at full length. Slightly short (85%+): trim evenly. Shorter: choose by syllabus weight.
    not_covered, warning, note = [], None, None
    if needed and needed > capacity:
        if capacity >= 0.85 * needed:
            for x in todo:
                x["hours"] = round(x["need"] * capacity / needed, 1)
            warning = (f"Your chapters need about {needed:g} h but you have {capacity:g} h of study time before revision, "
                       "so each chapter's time is trimmed a little.")
        else:
            weights = _section_weights(code) if code else {}
            sec_hours: dict[str, float] = {}
            for c in chapters:
                sec_hours[c["section"]] = sec_hours.get(c["section"], 0) + c["est_hours"]
            for x in todo:  # exam marks each hour of this chapter is worth (higher first)
                sec = x["c"]["section"]
                x["value"] = weights.get(sec, 100 / max(1, len(sec_hours))) / max(1, sec_hours.get(sec, 1))
                x["value"] *= {"redo": 1.15, "in_progress": 1.1}.get(x["c"]["status"], 1.0)  # already started
            left = capacity
            for x in sorted(todo, key=lambda x: (-x["value"], x["c"]["chapter"])):
                if x["need"] <= left + 0.05:
                    x["hours"], left = x["need"], round(left - x["need"], 1)
                elif left >= 1.0:  # start the next most valuable chapter with the time that is left
                    x["hours"], left, x["partial"] = round(left, 1), 0.0, True
                else:
                    x["hours"] = 0
            not_covered = [{"topic_id": x["c"]["topic_id"], "chapter": x["c"]["chapter"], "title": x["c"]["title"],
                            "hours_needed": x["need"]} for x in todo if not x["hours"]]
            warning = (f"You have {available:g} h before the exam ({capacity:g} h for chapters, the rest for revision), "
                       f"but your chapters need about {needed:g} h. The plan covers the chapters worth the most marks"
                       + (f" and leaves out {plural(len(not_covered), 'chapter')}, listed below" if not_covered else "")
                       + ". Add hours per week or move the exam date to cover everything.")
    else:
        for x in todo:
            x["hours"] = x["need"]

    # every chapter in half-hour steps, never more than the study time
    for x in todo:
        if x.get("hours"):
            x["hours"] = max(0.5, half(x["hours"]))
    while sum(x.get("hours", 0) for x in todo) > capacity + 1e-9:
        big = max((x for x in todo if x.get("hours", 0) > 0.5), key=lambda x: x["hours"], default=None)
        if not big:
            break
        big["hours"] -= 0.5

    # fill the study weeks in syllabus order, spreading the work evenly over the weeks
    planned = sum(x.get("hours", 0) for x in todo)
    targets = [half(w["cap"] * planned / capacity) if capacity else 0 for w in study]
    if planned and planned < capacity - 0.5 * len(study) and not not_covered:
        note = (f"Your chapters need about {planned:g} h, less than your {capacity:g} h of study time, so the plan is "
                "spread evenly. Use the spare time for extra practice and mock exams.")
    plan_weeks = [{"w": w, "items": [], "used": 0.0} for w in study]
    wi = 0
    for x in todo:
        remaining, part = x.get("hours", 0), 0
        while remaining > 0 and plan_weeks:
            pw = plan_weeks[wi]
            room = min(targets[wi], pw["w"]["cap"]) - pw["used"]
            hard_room = pw["w"]["cap"] - pw["used"]
            if remaining <= hard_room and remaining - room <= 0.5:
                take = remaining  # finish a chapter in this week instead of leaving a small piece
            elif room >= 0.5:
                take = min(remaining, room)
            elif wi < len(plan_weeks) - 1:
                wi += 1
                continue
            else:
                take = min(remaining, hard_room)
                if take < 0.5:
                    break
            take = half(take)
            if take < 0.5:
                if wi < len(plan_weeks) - 1:
                    wi += 1
                    continue
                break
            if remaining - take == 0.5 and take + 0.5 <= hard_room:
                take = remaining  # no 0.5 h leftover carried into next week
            part += 1
            pw["items"].append({"topic_id": x["c"]["topic_id"], "chapter": x["c"]["chapter"], "title": x["c"]["title"],
                                "hours": take, "status": x["c"]["status"], "continued": part > 1,
                                "partial": bool(x.get("partial")), "activity": ACTIVITY[x["c"]["status"]]})
            pw["used"] += take
            remaining -= take

    # revision: weak chapters get a fair share; mixed revision of every chapter always stays
    weak = [c for c in chapters if c["status"] in ("revise", "redo") or c["practice"]["level"] == "weak"]
    weak.sort(key=lambda c: c["test"]["latest"] if c["test"]["latest"] is not None else 0.5)
    sev = {c["topic_id"]: 2.0 if c["status"] == "redo" else 1.0 for c in weak}
    weak_share = min(0.5, 0.15 * sum(sev.values()))  # e.g. one "revise" chapter: 15% of revision time

    def revision_items(cap: float) -> list[dict]:
        items, total_sev = [], sum(sev.values())
        for c in weak:
            h = half(cap * weak_share * sev[c["topic_id"]] / total_sev)
            if h >= 0.5:
                items.append({"topic_id": c["topic_id"], "chapter": c["chapter"], "title": c["title"], "hours": h,
                              "status": c["status"], "continued": False, "partial": False,
                              "activity": "Revise notes, practise, retake the mock exam"})
        mixed = round(cap - sum(i["hours"] for i in items), 1)
        if mixed > 0.05:
            items.append({"topic_id": None, "chapter": "", "title": "Mixed revision of all chapters", "hours": mixed,
                          "status": "revision", "continued": False, "partial": False,
                          "activity": "Mock exams and practice across the whole course"})
        return items

    schedule, n = [], 0
    for pw in plan_weeks:
        if not pw["items"] and pw["w"]["cap"] > 0:  # nothing left to study: use the week for revision
            pw["items"] = revision_items(pw["w"]["cap"])
            phase = "revision"
        else:
            phase = "study"
        if pw["items"]:
            n += 1
            schedule.append({"week": n, "phase": phase, "starts": pw["w"]["starts"].isoformat(),
                             "ends": pw["w"]["ends"].isoformat(), "days": pw["w"]["days"],
                             "items": pw["items"], "hours": round(sum(i["hours"] for i in pw["items"]), 1)})
    for w in revision:
        n += 1
        items = revision_items(w["cap"])
        schedule.append({"week": n, "phase": "revision", "starts": w["starts"].isoformat(), "ends": w["ends"].isoformat(),
                         "days": w["days"], "items": items, "hours": round(sum(i["hours"] for i in items), 1)})
    return {**base, "weeks": schedule, "warning": warning, "note": note, "available_hours": available,
            "planned_hours": round(sum(w["hours"] for w in schedule), 1), "not_covered": not_covered}


def progress_key(chapters: list[dict], settings: StudyPlan) -> str:
    """Changes whenever the advice would change: a chapter's status or weak flag, the exam date, or the hours."""
    raw = json.dumps([[c["topic_id"], c["status"], c["needs_work"]] for c in chapters]
                     + [settings.exam_date, settings.hours_per_week])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def overview(db: Session, user: User, course_code: str) -> dict:
    chapters = chapter_states(db, user, course_code)
    settings = get_settings(db, user, course_code)
    scores = [c["test"]["latest"] for c in chapters if c["test"]["latest"] is not None]
    schedule = build_schedule(chapters, settings, course_code)
    nxt = next_step(chapters)
    if schedule and schedule.get("not_covered") and any(c["topic_id"] == nxt["topic_id"] for c in schedule["not_covered"]):
        first = next((i for w in schedule["weeks"] for i in w["items"] if i["topic_id"]), None)
        if first:  # short on time: the next step follows the plan, not syllabus order
            st = next(c for c in chapters if c["topic_id"] == first["topic_id"])
            verb = {"redo": "Redo", "in_progress": "Finish", "revise": "Revise"}.get(st["status"], "Start")
            nxt = {"topic_id": st["topic_id"], "status": st["status"],
                   "text": f"{verb} chapter {st['chapter']}: {st['title']}. It is first in your plan because it is worth "
                           "the most marks for the time you have."}
    advice = advice_from_plan(course_code, chapters, schedule) if settings else None  # always matches the plan
    return {
        "course_code": course_code,
        "settings": {"exam_date": settings.exam_date, "hours_per_week": settings.hours_per_week,
                     "advice": advice,
                     "generated_at": (settings.plan or {}).get("generated_at")} if settings else None,
        "chapters": chapters,
        "next_step": nxt,
        "progress": {
            "total": len(chapters),
            "completed": sum(c["status"] == "completed" for c in chapters),
            "to_revise": sum(c["status"] == "revise" for c in chapters),
            "to_redo": sum(c["status"] == "redo" for c in chapters),
            "average_test": round(sum(scores) / len(scores), 2) if scores else None,
        },
        "schedule": schedule,
    }


# ---------- Plan generation (shown live on screen, step by step) ----------

def _span(days: int) -> str:
    weeks, rest = divmod(days, 7)
    parts = ([plural(weeks, "week")] if weeks else []) + ([plural(rest, "day")] if rest else [])
    return " and ".join(parts) or "0 days"


def advice_from_plan(code: str, chapters: list[dict], sched: dict | None) -> list[str]:
    """Study advice written from the computed plan itself, so every number and chapter it names matches the plan
    on screen (no separate AI text that could contradict it)."""
    if not sched or not sched.get("weeks"):
        return [sched["warning"]] if sched and sched.get("warning") else []
    weeks = sched["weeks"]
    study = [w for w in weeks if w["phase"] == "study"]
    revision = [w for w in weeks if w["phase"] == "revision"]
    d = date.fromisoformat(sched["exam_date"])
    exam_day = f"{d.day} {d:%b %Y}"
    tips = []
    span = f"{plural(len(study), 'study week')}" if study else "no study weeks"
    rev_days = sum(w["days"] for w in revision)
    tips.append(f"You have {sched['days_left']} days and {sched['planned_hours']:g} h planned before your {code} exam on "
                f"{exam_day}: {span}" + (f", then {_span(rev_days)} of revision." if revision else "."))
    rev_hours: dict[int, float] = {}
    for w in revision:
        for i in w["items"]:
            if i["topic_id"]:
                rev_hours[i["topic_id"]] = rev_hours.get(i["topic_id"], 0) + i["hours"]
    for c in [c for c in chapters if c["needs_work"]][:2]:
        h = rev_hours.get(c["topic_id"], 0)
        latest = c["test"]["latest"]
        goal = " (aim for 75% or more)" if latest is not None and latest < PASS else ""
        if h:
            tips.append(f"Ch {c['chapter']} {c['title']} needs work ({c['needs_work']}): {h:g} h in revision to re-read "
                        f"the notes, practise and retake the mock exam{goal}.")
        elif any(i["topic_id"] == c["topic_id"] for w in study for i in w["items"]):
            tips.append(f"Ch {c['chapter']} {c['title']} needs work ({c['needs_work']}): it is in your study weeks, "
                        f"so redo it there{goal}.")
        else:
            tips.append(f"Ch {c['chapter']} {c['title']} needs work ({c['needs_work']}), but there is no time left "
                        "for it in this plan. Add hours per week to fit it in.")
    if study:
        first = [i for i in study[0]["items"] if i["topic_id"]]
        if first:
            tips.append("This week: " + ", ".join(f"Ch {i['chapter']} {i['title']} ({i['hours']:g} h)" for i in first[:3])
                        + ". For each chapter read the notes, practise, then take the mock exam.")
    elif not any(c["status"] in ("not_started", "in_progress", "redo") for c in chapters):
        tips.append("Every chapter has been studied: use the revision time for mock exams and mixed practice.")
    if sched.get("not_covered"):
        tips.append("Not enough time for every chapter: the plan leaves out " +
                    ", ".join(f"Ch {c['chapter']}" for c in sched["not_covered"][:5]) + ".")
    return tips[:4]


def write_advice(code: str, course_name: str, chapters: list[dict], sched: dict, hours_per_week: float) -> tuple[list[str], str]:
    return advice_from_plan(code, chapters, sched), "plan"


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
    weeks_n = math.ceil(days / 7)
    step("time", "Worked out your time", "done",
         f"{days} days to the exam · about {weeks_n} week{'s' if weeks_n != 1 else ''} · {hours_per_week:g} h a week")

    step("schedule", "Building your weekly schedule", "running")
    sched = build_schedule(chapters, row, course_code)
    time.sleep(pace)
    n_study = sum(w["phase"] == "study" for w in sched["weeks"])
    n_rev = sum(w["phase"] == "revision" for w in sched["weeks"])
    step("schedule", "Built your weekly schedule", "done",
         f"{n_study} study weeks + {n_rev} revision weeks" + (" · tight on time" if sched.get("warning") else ""))

    step("advice", "Writing your personal study advice", "running")
    advice, source = write_advice(course_code, course_name, chapters, sched, hours_per_week)
    row.plan = {**(row.plan or {}), "advice": advice, "advice_key": progress_key(chapters, row),
                "generated_at": datetime.now(timezone.utc).isoformat()}
    db.commit()
    step("advice", "Wrote your study advice", "done", "built from your plan")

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
    flag_rule = mock.need_accept(db)
    history = db.scalars(select(ChapterTest).where(
        ChapterTest.user_id == user.id, ChapterTest.topic_id == topic.id, ChapterTest.status.in_(FINISHED),
        ChapterTest.submitted_at.is_not(None)).order_by(ChapterTest.submitted_at)).all()
    active = mock.active_for_user(db, user)
    return {
        **state,
        "material": material.topic_material(course_code, topic.title),
        "notes": [{"title": d.title, "content": d.content, "source_type": d.source_type} for d in notes],
        "tests": [{"id": t.id, "score": t.score, "correct": t.correct, "total": t.total, "flagged": bool(t.flagged),
                   "submit_reason": t.submit_reason, "submitted_at": t.submitted_at.isoformat(),
                   **mock.student_review_state(t, flag_rule)}
                  for t in reversed(history)],
        "test_format": {**mock.exam_format(topic), "max_violations": mock.max_violations(db)},
        "active_mock": {"id": active.id, "topic_id": active.topic_id, "course_code": active.course_code,
                        "deadline": mock.utc(active.deadline).isoformat()} if active else None,
    }
