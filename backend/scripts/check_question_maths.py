"""Checks the maths in every practice and mock question, and in the worked examples of the study material.

Run from the backend folder:
    .venv\\Scripts\\python scripts\\check_question_maths.py          recompute every written step (free, offline)
    .venv\\Scripts\\python scripts\\check_question_maths.py --ai     also ask the AI to re-solve calculation
                                                                   questions and check each wrong option's reason
    .venv\\Scripts\\python scripts\\check_question_maths.py --fix-db copy corrected bank questions from the study
                                                                   material files into the database

1. Recompute: every 'a − b = c', 'a × b = c' step in explanations and solutions is recalculated.
2. AI check (--ai): for questions with figures, an independent pass works out the answer and the figure each
   wrong option should come from, and flags any explanation whose numbers do not reconcile.
Exit code 1 if anything is flagged, so it can run in tests.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app import llm, material  # noqa: E402
from app.database import SessionLocal, upgrade_schema  # noqa: E402
from app.models import PracticeQuestion  # noqa: E402
from app.questions import check_arithmetic  # noqa: E402

CODES = [a for a in sys.argv[1:] if not a.startswith("--")] or material.course_codes()


def recompute() -> list[str]:
    flags = []
    for code in CODES:
        for t in material.course_topics(code):
            for q in t.get("mcqs") or []:
                for bad in check_arithmetic(q.get("explanation", "")):
                    flags.append(f"{t['topic_id']}/{q['id']} explanation: {bad}")
            for e in t.get("worked_examples") or []:
                for bad in check_arithmetic(json.dumps(e, ensure_ascii=False)):
                    flags.append(f"{t['topic_id']}/{e['id']} worked example: {bad}")
    with SessionLocal() as db:
        for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.origin == "generated")):
            for bad in check_arithmetic(q.explanation):
                flags.append(f"question #{q.id} ({q.course_code}, AI): {bad}")
    return flags


def ai_check() -> list[str]:
    flags = []
    for code in CODES:
        for t in material.course_topics(code):
            calc = [q for q in t.get("mcqs") or [] if re.search(r"\d[\d,]{3,}", q["question"])]
            for i in range(0, len(calc), 4):
                batch = [{"id": q["id"], "q": q["question"], "options": q["options"], "key": q["answer"],
                          "explanation": q["explanation"]} for q in calc[i:i + 4]]
                try:
                    out = llm.generate_json(
                        "Check these accounting exam questions. For each: solve it yourself step by step; say if the "
                        "keyed answer is right; and check that every figure the explanation gives for each WRONG "
                        "option really comes out of the calculation it describes. Report only real problems.\n"
                        'Return JSON {"results": [{"id": "Q1", "key_correct": true, "problems": ["..."]}]}\n\n'
                        + json.dumps(batch, ensure_ascii=False), temperature=0.0)
                except llm.LLMUnavailable:
                    flags.append(f"{t['topic_id']}: AI check skipped (AI busy)")
                    continue
                for r in out.get("results", []):
                    probs = [p for p in r.get("problems") or [] if p]
                    if r.get("key_correct") is False:
                        probs.insert(0, "keyed answer looks wrong")
                    if probs:
                        flags.append(f"{t['topic_id']}/{r.get('id')}: " + "; ".join(probs))
    return flags


def fix_db() -> int:
    """Bank questions are matched by their question text; options and explanation are copied from the files."""
    n = 0
    with SessionLocal() as db:
        for code in CODES:
            by_text = {q["question"].strip(): q for t in material.course_topics(code) for q in t.get("mcqs") or []}
            for row in db.scalars(select(PracticeQuestion).where(PracticeQuestion.course_code == code,
                                                                 PracticeQuestion.origin == "bank")):
                src = by_text.get(row.question.strip())
                if src and (row.options != src["options"] or row.explanation != src["explanation"]
                            or row.correct_index != src["answer"]):
                    row.options, row.explanation, row.correct_index = src["options"], src["explanation"], src["answer"]
                    n += 1
        db.commit()
    return n


def main() -> None:
    upgrade_schema()
    if "--fix-db" in sys.argv:
        print(f"Updated {fix_db()} bank question(s) in the database from the study material files.")
    flags = recompute()
    if "--ai" in sys.argv:
        flags += ai_check()
    for f in flags:
        print("FLAG", f)
    print(f"{len(flags)} problem(s) found.")
    sys.exit(1 if flags else 0)


if __name__ == "__main__":
    main()
