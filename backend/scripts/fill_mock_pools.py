"""Prepares mock exam questions ahead of time, so a student's first mock exam opens at once.

Each chapter's mock pool is filled up to two full exams (2 × the chapter's question count). Every new question
goes through the same checks as on-demand ones (new scenario, balanced options, arithmetic, independent solve),
so a chapter can end a little short; the exam then writes the rest when it starts.

    .venv\\Scripts\\python scripts\\fill_mock_pools.py            all courses
    .venv\\Scripts\\python scripts\\fill_mock_pools.py CAF-08     one course
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select  # noqa: E402

from app import llm, mock, questions as qbank  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import PracticeQuestion, Topic  # noqa: E402


def pool_size(db, topic_id: int) -> int:
    return db.scalar(select(func.count(PracticeQuestion.id)).where(PracticeQuestion.topic_id == topic_id,
                                                                    PracticeQuestion.pool == "mock")) or 0


def main() -> None:
    only = sys.argv[1] if len(sys.argv) > 1 else None
    with SessionLocal() as db:
        q = select(Topic).order_by(Topic.course_code, Topic.id)
        if only:
            q = q.where(Topic.course_code == only)
        topics = db.scalars(q).all()
        added = 0
        for t in topics:
            target = 2 * mock.exam_format(t)["questions"]
            have = pool_size(db, t.id)
            for _ in range(4):
                if have >= target:
                    break
                try:
                    qbank.generate(db, t.course_code, t, min(12, target - have + 2), pool="mock")
                except llm.LLMUnavailable as e:
                    print("AI not available, stopping:", e)
                    return
                except Exception as e:  # noqa: BLE001  one bad chapter should not stop the rest
                    db.rollback()
                    print(f"  {t.course_code} {t.title[:40]}: {e}")
                    break
                new = pool_size(db, t.id)
                added += new - have
                have = new
                time.sleep(1)
            print(f"{t.course_code} {t.title[:50]:50} {have}/{target}", flush=True)
        print(f"Done: {added} new mock exam questions.")


if __name__ == "__main__":
    main()
