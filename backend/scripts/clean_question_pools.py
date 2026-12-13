"""Scans every mock exam and practice question and retires the broken ones:
  - scratch text left in by the AI ("Wait", "Let's", "if needed", a "?" inside the working)
  - a correct option that is not one of the options, or not exactly 4 distinct options
  - malformed amounts ("Rs. 0,000,000", "3,50,000", "13,5m")
  - working that does not add up, or arrives at a different figure from the correct option
  - mock exam questions that are copies of a practice question (the mock pool must never repeat practice)
Retired questions are kept (pool = "retired") so past attempts still show; they are never served again.
A full list with the original text is saved to backups/.

Usage (from the backend folder):
  .venv\\Scripts\\python scripts\\clean_question_pools.py --dry-run     report only
  .venv\\Scripts\\python scripts\\clean_question_pools.py               retire the hits
  .venv\\Scripts\\python scripts\\clean_question_pools.py --top-up 12   also write new mock questions for any chapter
                                                                     with fewer than 10 usable (validated first)
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app import llm, questions as qb  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import PracticeQuestion, Topic  # noqa: E402

MIN_MOCK = 10


def usable(db, topic_id: int, pool: str) -> int:
    return sum(1 for q in db.scalars(select(PracticeQuestion).where(
        PracticeQuestion.topic_id == topic_id, PracticeQuestion.pool == pool,
        PracticeQuestion.retired_by_staff.is_(False))))


def main():
    dry = "--dry-run" in sys.argv
    target = int(sys.argv[sys.argv.index("--top-up") + 1]) if "--top-up" in sys.argv else None
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    hits = []
    with SessionLocal() as db:
        topics = db.scalars(select(Topic).where(Topic.order < 100).order_by(Topic.course_code, Topic.order)).all()
        rows = []
        for t in topics:
            qs = db.scalars(select(PracticeQuestion).where(PracticeQuestion.topic_id == t.id,
                                                           PracticeQuestion.pool.in_(("mock", "practice")))
                            .order_by(PracticeQuestion.id)).all()
            practice = [q for q in qs if q.pool == "practice"]
            row = {"chapter": f"{t.course_code} ch {t.order}", "title": t.title, "broken_mock": 0, "broken_practice": 0,
                   "practice_copies": 0}
            for q in qs:
                why = qb.defects(q.question, q.options, q.correct_index, q.explanation)
                if not why and q.pool == "mock":
                    twin = next((p for p in practice if qb.similar(q.question, p.question) > 0.6), None)
                    if twin:
                        why = [f"copy of practice question #{twin.id}"]
                        row["practice_copies"] += 1
                if not why:
                    continue
                if not why[0].startswith("copy of"):
                    row[f"broken_{q.pool}"] += 1
                hits.append({"id": q.id, "chapter": row["chapter"], "pool": q.pool, "reasons": why,
                             "question": q.question, "options": q.options, "correct_index": q.correct_index,
                             "explanation": q.explanation})
                if not dry:
                    q.pool = "retired"
            if not dry:
                db.commit()
            rows.append((t, row))

        if target and not dry:
            for t, row in rows:
                have = usable(db, t.id, "mock")
                tries = 0
                while have < max(target, MIN_MOCK) and tries < 3:
                    tries += 1
                    try:
                        qb.generate(db, t.course_code, t, min(10, max(target, MIN_MOCK) - have), pool="mock")
                    except llm.LLMUnavailable as e:
                        print(f"  {row['chapter']}: AI unavailable ({e}); stopped topping up")
                        target = None
                        break
                    have = usable(db, t.id, "mock")
                if not target:
                    break

        print(f"{'Chapter':<12} {'Broken mock':>11} {'Broken practice':>15} {'Practice copies':>15} "
              f"{'Mock usable':>11} {'Practice usable':>15}")
        short = []
        for t, row in rows:
            m, p = usable(db, t.id, "mock"), usable(db, t.id, "practice")
            if dry:  # what would remain after retiring
                m -= row["broken_mock"] + row["practice_copies"]
                p -= row["broken_practice"]
            if m < MIN_MOCK:
                short.append(row["chapter"])
            print(f"{row['chapter']:<12} {row['broken_mock']:>11} {row['broken_practice']:>15} "
                  f"{row['practice_copies']:>15} {m:>11} {p:>15}")
    out = Path(__file__).resolve().parents[1] / "backups" / f"question-cleanup-{'dry-' if dry else ''}{stamp}.json"
    out.write_text(json.dumps(hits, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(hits)} question(s) {'would be' if dry else 'were'} retired. Full list: {out}")
    print("Every chapter has 10+ usable mock questions." if not short
          else f"Chapters below {MIN_MOCK} usable mock questions: {', '.join(short)}")


if __name__ == "__main__":
    main()
