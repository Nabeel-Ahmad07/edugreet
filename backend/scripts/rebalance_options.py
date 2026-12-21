"""Rewrites the options of bank MCQs whose correct option gives itself away by being the longest or most detailed.

Run from the backend folder (uses the AI; safe to stop and run again, it skips questions already balanced):
    .venv\\Scripts\\python scripts\\rebalance_options.py
    .venv\\Scripts\\python scripts\\check_question_maths.py --fix-db      copies the new options into the database

For each unbalanced question the AI rewrites the four options to a similar length and style. The meaning of the
correct option and its position stay the same, wrong options stay wrong (built from typical student mistakes),
and the explanation is updated to match. A rewrite is kept only if:
  - the correct option is no longer the stand-out longest (questions.balanced_options),
  - an independent AI pass, which does not see the key, picks the same correct option,
  - the arithmetic in the explanation still reconciles (questions.check_arithmetic).
The study material JSON files are updated in place.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import llm, material  # noqa: E402
from app.questions import balanced_options, check_arithmetic, clean_style  # noqa: E402

CODES = [a for a in sys.argv[1:] if not a.startswith("--")] or material.course_codes()
BATCH = 6


def rewrite(code: str, title: str, batch: list[dict]) -> dict:
    items = [{"id": q["id"], "question": q["question"], "options": q["options"], "answer": q["answer"],
              "explanation": q["explanation"]} for q in batch]
    out = llm.generate_json(
        f"These {code} multiple-choice questions on '{title}' have a giveaway: the correct option is longer or more "
        "detailed than the wrong ones. Rewrite ALL FOUR options of each question so they are similar in length "
        "(within about 20% of each other), grammar and level of detail. Keep the correct option at the same "
        "position with the same meaning; you may shorten it. Lengthen the wrong options with plausible but wrong "
        "detail based on typical student mistakes; they must stay clearly wrong to an expert. Numeric options keep "
        "the same format (Rs. 1,234,000) and their values. Update the explanation so it still explains each "
        "option; keep every calculation correct, use '×' for multiplication, and never say 'the material'.\n"
        'Return JSON {"questions": [{"id": "Q1", "options": ["...","...","...","..."], "explanation": "..."}]}\n\n'
        + json.dumps(items, ensure_ascii=False), temperature=0.3)
    out = {"questions": out} if isinstance(out, list) else out
    return {q.get("id"): q for q in out.get("questions", []) if isinstance(q, dict)}


def solve(code: str, title: str, qs: list[dict]) -> dict:
    listing = [{"id": q["id"], "question": q["question"], "options": q["options"]} for q in qs]
    out = llm.generate_json(
        f"Answer these {code} exam questions on '{title}'. Work any calculation step by step. Give the index (0-3) "
        'of the single correct option, or -1 if none or several are correct. Return JSON {"answers": [{"id": "Q1", '
        '"answer": 2}]}\n\n' + json.dumps(listing, ensure_ascii=False), temperature=0.0)
    out = {"answers": out} if isinstance(out, list) else out
    return {a.get("id"): a.get("answer") for a in out.get("answers", []) if isinstance(a, dict)}


def main() -> None:
    fixed = kept = 0
    for code in CODES:
        for path in sorted((material.MATERIAL_DIR / code).glob(f"{code}-T*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            todo = [q for q in data["mcqs"] if not balanced_options(q["options"], q["answer"])]
            changed = False
            for i in range(0, len(todo), BATCH):
                batch = todo[i:i + BATCH]
                try:
                    new = rewrite(code, data["title"], batch)
                    candidates = []
                    for q in batch:
                        r = new.get(q["id"])
                        if not r or len(r.get("options") or []) != 4:
                            continue
                        cand = {**q, "options": [clean_style(str(o)) for o in r["options"]],
                                "explanation": clean_style(str(r.get("explanation") or q["explanation"]))}
                        if balanced_options(cand["options"], q["answer"]) and not check_arithmetic(cand["explanation"]):
                            candidates.append(cand)
                    solved = solve(code, data["title"], candidates) if candidates else {}
                except llm.LLMUnavailable:
                    print("AI busy, stopping here; run again later to continue.")
                    if changed:
                        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                    print(f"Rewrote {fixed} question(s); {kept} left as they were.")
                    return
                for cand in candidates:
                    if solved.get(cand["id"]) == cand["answer"]:
                        q = next(x for x in data["mcqs"] if x["id"] == cand["id"])
                        q["options"], q["explanation"] = cand["options"], cand["explanation"]
                        fixed += 1
                        changed = True
                kept += len(batch) - sum(solved.get(c["id"]) == c["answer"] for c in candidates)
            if changed:
                path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{path.name}: {len(todo)} unbalanced", flush=True)
    print(f"Rewrote {fixed} question(s); {kept} left as they were.")


if __name__ == "__main__":
    main()
