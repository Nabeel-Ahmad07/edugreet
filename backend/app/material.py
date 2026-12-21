"""CAF study material (data/course_material/<course>/<topic>.json): the files behind the chapter notes,
the practice question bank and what the Exam Assistant searches.

`load_course` puts one course's files into the database. It can be run again at any time: it updates
topics in place, so students' attempts, tests and chats are kept.
"""
import hashlib
import json
from functools import lru_cache

import numpy as np
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import llm
from .config import DATA_DIR
from .models import Attempt, ChapterTest, Chunk, Course, Document, PracticeQuestion, StudyPlan, Topic
from .retrieval import engine as rag

MATERIAL_DIR = DATA_DIR / "course_material"
VECTOR_FILE = MATERIAL_DIR / "embeddings.npz"  # saved search vectors, so reloading costs no Gemini quota
NOTE = "EduGreet study notes, not yet checked by IQSF"
# new title -> title used by the first sample notes
OLD_TITLES = {"Quality management (ISA 220)": "Quality management (ISQM 1 and ISA 220)"}


def course_codes() -> list[str]:
    """Courses that have study material: one folder each, with an outline file."""
    return sorted(d.name for d in MATERIAL_DIR.iterdir() if (d / f"{d.name}.json").exists())


@lru_cache
def course_info(code: str) -> dict | None:
    f = MATERIAL_DIR / code / f"{code}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


@lru_cache
def course_topics(code: str) -> tuple[dict, ...]:
    files = sorted((MATERIAL_DIR / code).glob(f"{code}-T*.json"))
    return tuple(json.loads(f.read_text(encoding="utf-8")) for f in files)


def topic_material(code: str, title: str) -> dict | None:
    """The study material shown on a chapter page."""
    t = next((t for t in course_topics(code) if t["title"] == title), None)
    if not t:
        return None
    keys = ("topic_id", "summary", "learning_outcomes", "sections", "key_terms", "formulas_and_formats", "worked_examples",
            "common_mistakes", "exam_tips", "written_questions", "sources")
    return {k: t[k] for k in keys}


# ---------- What the Exam Assistant searches ----------

def _topic_docs(t: dict) -> list[tuple[str, str, str | None]]:
    """(title, text, source link). One searchable passage each, so a table or calculation is never cut in half."""
    urls = {s["id"]: s["url"] for s in t["sources"]}
    name = t["title"]
    docs = [(f"{name}: {s['heading']}", s["content"], urls.get(s["source_ids"][0]) if s["source_ids"] else None)
            for s in t["sections"]]
    docs.append((f"{name}: key terms", "\n".join(f"- **{k['term']}**: {k['definition']}" for k in t["key_terms"]), None))
    if t["formulas_and_formats"]:
        docs.append((f"{name}: formulas and formats", "\n\n".join(
            f"**{f['name']}** ({f['when_to_use']})\n{f['content']}" for f in t["formulas_and_formats"]), None))
    for n, e in enumerate(t["worked_examples"], 1):
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(e["solution_steps"], 1))
        docs.append((f"{name}: worked example {n}",
                     f"Question: {e['question']}\n\nSolution:\n{steps}\n\nAnswer: {e['final_answer']}", None))
    docs.append((f"{name}: common mistakes and exam tips", "Common mistakes:\n" + "\n".join(
        f"- Mistake: {m['mistake']} Correct: {m['correct_way']}" for m in t["common_mistakes"])
        + "\n\nExam tips:\n" + "\n".join(f"- {x}" for x in t["exam_tips"]), None))
    for n, w in enumerate(t["written_questions"], 1):
        docs.append((f"{name}: exam-style question {n}",
                     f"Question ({w['marks']} marks): {w['question']}\n\nModel answer:\n{w['model_answer']}", None))
    return docs


def _course_doc(code: str, info: dict) -> tuple[str, str, str]:
    fmt = info["exam_format"]
    sections = "\n".join(f"- Section {s['section']}: {s['title']} ({s['weight_percent']}% of marks)"
                         for s in info["syllabus_sections"])
    text = (f"{code} {info['course_name']}, {info['education_scheme']}.\n\nSyllabus sections and marks weighting:\n"
            f"{sections}\n\nExam format: {fmt['total_marks']} marks, {fmt['duration_minutes']} minutes. "
            "This is how the Spring 2026 and Autumn 2026 papers were set; later papers may differ.\n"
            + "\n".join(f"- {q}" for q in fmt["question_types"])
            + "\n\nChapters:\n" + "\n".join(f"- {t['title']} (Section {t['section']})" for t in course_topics(code)))
    return f"{code} syllabus and exam format", text, info["syllabus_url"]


def _extra_notes(code: str) -> list[tuple[str, str]]:
    """Earlier sample notes on topics the new syllabus leaves out. They have no chapter, but stay searchable."""
    f = DATA_DIR / "pilot" / f"{code}.json"
    if not f.exists():
        return []
    covered = {t["title"] for t in course_topics(code)} | set(OLD_TITLES.values())
    return [(t["title"], t["note"]) for t in json.loads(f.read_text(encoding="utf-8"))["topics"]
            if t["title"] not in covered]


# ---------- Search vectors ----------

def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _vectors(texts: list[str]) -> dict[str, list[float]]:
    """Gemini vectors for these texts, from the saved file where possible. Empty when offline."""
    saved: dict[str, np.ndarray] = {}
    if VECTOR_FILE.exists():
        with np.load(VECTOR_FILE) as f:
            saved = dict(zip(f["keys"].tolist(), f["vectors"]))
    todo = [t for t in dict.fromkeys(texts) if _key(t) not in saved]
    if todo and not llm.online():
        return {}
    for i in range(0, len(todo), 25):
        batch = todo[i:i + 25]
        for t, v in zip(batch, llm.embed(batch, background=True)[0]):
            saved[_key(t)] = np.array(v, dtype=np.float32)
        np.savez(VECTOR_FILE, keys=np.array(list(saved)), vectors=np.array(list(saved.values()), dtype=np.float32))
        print(f"  search vectors: {i + len(batch)}/{len(todo)}", flush=True)
    return {t: saved[_key(t)].tolist() for t in texts}


# ---------- Loading ----------

def load_course(db: Session, code: str) -> dict:
    info, files = course_info(code), course_topics(code)
    if not info or not files:
        raise ValueError(f"No study material found for {code}.")

    def passage(title, text):
        return f"{title}\n{text}"

    # Work out everything (including the slow vectors) first, then change the database in one step.
    per_topic = [(t, _topic_docs(t)) for t in files]
    course_doc, extras = _course_doc(code, info), _extra_notes(code)
    vec = _vectors([passage(a, b) for _, docs in per_topic for a, b, _ in docs]
                   + [passage(*course_doc[:2])] + [passage(*x) for x in extras])

    def add(title, text, url, kind, note, topic_id):
        doc = Document(store=code, title=title[:300], content=text, source_type=kind,
                       source_url=url if url and len(url) <= 300 else None, verified=False,
                       verification_note=note, topic_id=topic_id)
        db.add(doc)
        db.flush()
        p = passage(title, text)
        db.add(Chunk(document_id=doc.id, store=code, topic_id=topic_id, text=p, embedding=vec.get(p),
                     embed_model=llm.embed_model_name() if p in vec else None))

    # Topics: update the ones that exist, add the new ones
    existing = {t.title: t for t in db.scalars(select(Topic).where(Topic.course_code == code).order_by(Topic.order))}
    before = list(existing)
    topics = {}
    for t in files:
        row = existing.pop(t["title"], None) or existing.pop(OLD_TITLES.get(t["title"], ""), None)
        if not row:
            row = Topic(course_code=code)
            db.add(row)
        row.title, row.chapter, row.order, row.est_hours = t["title"], t["section"], t["order"], t["est_hours"]
        db.flush()
        topics[t["topic_id"]] = row

    # Remove the old notes
    old = select(Document.id).where(Document.store == code, Document.source_type.in_(["sample_note", "study_note"]))
    db.execute(delete(Chunk).where(Chunk.document_id.in_(old)))
    db.execute(delete(Document).where(Document.store == code,
                                      Document.source_type.in_(["sample_note", "study_note"])))

    # Remove old bank questions, except ones a student has already answered
    used = {a for a in db.scalars(select(Attempt.question_id).where(Attempt.course_code == code))}
    for ids in db.scalars(select(ChapterTest.question_ids).where(ChapterTest.course_code == code)):
        used |= set(ids or [])
    for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.course_code == code)).all():
        gone = any(t.id == q.topic_id for t in existing.values())
        if q.id not in used and (q.origin == "bank" or gone):
            db.delete(q)
    db.flush()

    # Remove topics that are no longer in the syllabus, unless a student has work in them
    removed = []
    for t in existing.values():
        busy = (db.scalar(select(Attempt.id).where(Attempt.topic_id == t.id).limit(1))
                or db.scalar(select(ChapterTest.id).where(ChapterTest.topic_id == t.id).limit(1))
                or db.scalar(select(PracticeQuestion.id).where(PracticeQuestion.topic_id == t.id).limit(1)))
        if busy:
            t.order = 100 + t.id
            continue
        db.execute(update(Document).where(Document.topic_id == t.id).values(topic_id=None))
        db.execute(update(Chunk).where(Chunk.topic_id == t.id).values(topic_id=None))
        removed.append(t.title)
        db.delete(t)
    db.flush()

    # Add the new notes and questions
    n_docs = n_q = 0
    for t, docs in per_topic:
        topic = topics[t["topic_id"]]
        for title, text, url in docs:
            add(title, text, url, "study_note", NOTE, topic.id)
            n_docs += 1
        have = set(db.scalars(select(PracticeQuestion.question).where(PracticeQuestion.topic_id == topic.id)))
        from .questions import defects as qbank_defects
        for q in t["mcqs"]:
            if q["question"] not in have and not qbank_defects(q["question"], q["options"], q["answer"], q["explanation"]):
                db.add(PracticeQuestion(course_code=code, topic_id=topic.id, question=q["question"],
                                        options=q["options"], correct_index=q["answer"],
                                        explanation=q["explanation"], origin="bank"))
                n_q += 1
    add(*course_doc, "study_note", NOTE, None)
    for title, text in extras:
        add(title, text, None, "study_note", "Extra note: not in the Spring 2027 syllabus", None)

    # Saved study advice names chapters by number, which may have changed
    if before != [t["title"] for t in files]:
        for p in db.scalars(select(StudyPlan).where(StudyPlan.course_code == code)):
            if (p.plan or {}).get("advice"):
                p.plan = {k: v for k, v in p.plan.items() if k != "advice"}
    course = db.get(Course, code)
    if course:
        course.has_material = True  # opens the course in the Exam Assistant
    db.commit()
    rag.invalidate(code)
    return {"topics": len(topics), "notes": n_docs + 1 + len(extras), "questions": n_q, "removed_topics": removed}
