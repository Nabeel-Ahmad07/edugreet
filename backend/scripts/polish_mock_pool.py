"""Polishes the existing mock exam questions (QA round 2): one defensible answer, options of similar length,
British spelling, current years, explanations without "Option 1". The correct option keeps its position, so past
attempts keep their marks. Every changed question's original text is saved to backups/ first.

Usage (from the backend folder):  .venv\\Scripts\\python scripts\\polish_mock_pool.py [CAF-01] [--only-needed]
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app import llm, questions as qb  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import PracticeQuestion, Topic  # noqa: E402

BATCH = 8


def needs_work(q: PracticeQuestion) -> bool:
    text = " ".join([q.question, *q.options, q.explanation or ""])
    longest = len(q.options[q.correct_index]) >= max(len(o) for o in q.options)
    return (longest or not qb.balanced_options(q.options, q.correct_index)
            or qb.british(text) != text or bool(re.search(r"\b20(1\d|2[0-4])\b", q.question)))


def main():
    codes = [a for a in sys.argv[1:] if not a.startswith("--")]
    only = "--only-needed" in sys.argv
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    backup = Path(__file__).resolve().parents[1] / "backups" / f"mock-questions-before-polish-{stamp}.json"
    backup.parent.mkdir(exist_ok=True)
    saved, totals = [], {"rewritten": 0, "kept": 0, "retired": 0}
    with SessionLocal() as db:
        topics = db.scalars(select(Topic).where(Topic.order < 100).order_by(Topic.course_code, Topic.order)).all()
        for t in topics:
            if codes and t.course_code not in codes:
                continue
            qs = db.scalars(select(PracticeQuestion).where(PracticeQuestion.topic_id == t.id,
                                                           PracticeQuestion.pool == "mock")
                            .order_by(PracticeQuestion.id)).all()
            if only:
                qs = [q for q in qs if needs_work(q)]
            if not qs:
                continue
            for i in range(0, len(qs), BATCH):
                try:
                    batch = qs[i:i + BATCH]
                    r = qb.polish(db, t.course_code, t, batch)
                    retry = [q for q in batch if q.pool == "mock" and needs_work(q)]
                    if retry and r["rewritten"] < len(batch):  # one more try for the ones a check rejected
                        r2 = qb.polish(db, t.course_code, t, retry)
                        r["originals"] += r2["originals"]
                        r["rewritten"] += r2["rewritten"]
                        r["retired"] += r2["retired"]
                        r["kept"] = max(0, len(batch) - len({o["id"] for o in r["originals"]}))
                except llm.LLMUnavailable as e:
                    print(f"  stopped: Gemini unavailable ({e})")
                    backup.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
                    print(totals, "backup:", backup)
                    return
                saved += r.pop("originals")
                for k in totals:
                    totals[k] += r[k]
                print(f"{t.course_code} ch {t.order}: {r}", flush=True)
                backup.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
    changed = len({o["id"] for o in saved})
    print("done:", changed, "questions changed,", totals["retired"], "retired (ambiguous); backup:", backup)


if __name__ == "__main__":
    main()
