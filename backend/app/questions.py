"""Question pools, difficulty and AI question writing (Module 5).

Two separate pools per chapter, so the mock exam never shows a question a student met in practice:
  practice - easy and medium questions (bank questions tagged easy or medium, and AI practice questions)
  mock     - exam-standard and hard questions (bank questions tagged hard, and AI mock questions)

Every AI question is checked before it is saved:
  - new scenario: no names or numbers from the chapter's worked examples, and not a near-copy of any existing
    question or worked example
  - exam style: no "according to the material", "x" written as "×", 4 options of similar length
  - correct key: a second AI pass solves the question without seeing the answer; a disagreement discards it
  - arithmetic: every "a − b = c" style step in the explanation is recomputed (check_arithmetic)
"""
import json
import random
import re
import warnings
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import llm, material
from .models import Chunk, PracticeQuestion, Topic

LEVELS = ("easy", "medium", "exam", "hard")
POOL_FOR = {"easy": "practice", "medium": "practice", "exam": "mock", "hard": "mock"}

# ---------- Tagging the bank ----------


def tag_bank(db: Session, code: str) -> dict:
    """Gives every question of a course a difficulty and a pool. Bank questions take the level written in the
    study material (hard ones go to the mock pool when their options are balanced); older AI questions without a
    level stay in practice as medium. Runs at every start, so fixed options move a question into the mock pool."""
    levels = {}
    for t in material.course_topics(code):
        for q in t.get("mcqs") or []:
            levels[q["question"].strip()] = q.get("difficulty") or "medium"
    changed = 0
    for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.course_code == code)):
        level = q.difficulty or levels.get(q.question.strip()) or "medium"
        if defects(q.question, q.options, q.correct_index, q.explanation):
            pool = "retired"  # broken questions never come back, whatever their level
        elif q.origin == "generated" and q.difficulty:
            pool = q.pool
        else:  # a hard bank question joins the mock pool only if its options don't give the answer away
            pool = POOL_FOR.get(level, "practice")
            if pool == "mock" and not balanced_options(q.options, q.correct_index):
                pool = "practice"
        if (q.difficulty, q.pool) != (level, pool):
            q.difficulty, q.pool = level, pool
            changed += 1
    db.commit()
    return {"changed": changed}


def _example_index(db: Session, code: str) -> dict:
    """Per chapter (topic id): the worked-example questions and the names used in them. A generated question only
    counts as a copy of a worked example from its own chapter, the same rule used when it is written."""
    by_title = {t["title"]: t.get("worked_examples") or [] for t in material.course_topics(code)}
    out = {}
    for tp in db.scalars(select(Topic).where(Topic.course_code == code)):
        ex = [e["question"] for e in by_title.get(tp.title, [])]
        out[tp.id] = (ex, set().union(*(names_in(e) for e in ex)) if ex else set())
    return out


def _copies_example(q, index: dict) -> bool:
    ex, names = index.get(q.topic_id, ([], set()))
    return bool(names_in(q.question) & names) or any(similar(q.question, e) > 0.55 for e in ex)


def tidy_generated(db: Session, code: str) -> dict:
    """Older AI questions (written before these checks existed): fix their style, and retire any that restate a
    worked example (its names) so practice no longer shows them. Retired questions stay for past attempts."""
    index = _example_index(db, code)
    fixed = retired = 0
    for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.course_code == code,
                                                       PracticeQuestion.origin == "generated",
                                                       PracticeQuestion.pool != "retired")):
        new_q, new_e = clean_style(q.question), clean_style(q.explanation)
        new_o = [clean_style(o) for o in q.options]
        if (new_q, new_e, new_o) != (q.question, q.explanation, q.options):
            q.question, q.explanation, q.options = new_q, new_e, new_o
            fixed += 1
        if _copies_example(q, index):
            q.pool = "retired"
            retired += 1
    db.commit()
    return {"fixed": fixed, "retired": retired}


# ---------- Duplicate and style checks ----------

_WORD = re.compile(r"[a-z0-9]+")
STOP = set("the a an of to and in on for is are was were be by with at as that this which what from it its or "
           "under using use has have had will would should".split())
MATERIAL_PHRASES = re.compile(r"\b(according to|as (stated|described|explained|given) in|based on) (the )?"
                              r"(material|notes|text|passage|study notes)\b[,:]?\s*|\bthe (material|notes|text) "
                              r"(states?|says?|explains?|describes?)( that)?[,:]?\s*", re.I)
TIMES_X = re.compile(r"(?<=\d)\s*[xX]\s*(?=[\d(])")


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in STOP and len(w) > 2}


def similar(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def names_in(text: str) -> set[str]:
    """Proper names used as people or businesses in a scenario ('Zarnab Traders', 'Haris')."""
    found = set(re.findall(r"\b([A-Z][a-z]{2,}(?:\s+(?:Traders|Limited|Ltd|Industries|Enterprises|"
                           r"Company|& Co|Textiles|Chemicals|Motors|Foods|Steel|Mills|Associates|Bank))?)\b", text))
    common = {"The", "This", "That", "When", "What", "Which", "Under", "Company", "Limited", "Rs", "Calculate",
              "Explain", "During", "After", "Before", "Year", "January", "February", "March", "April", "June",
              "July", "August", "September", "October", "November", "December", "Framework", "Conceptual",
              "Standard", "Statement", "Profit", "Loss", "Financial", "Board", "IASB", "ICAP", "IFRS", "IAS", "ISA",
              "Pakistan", "Karachi", "Lahore", "Islamabad", "Assets", "Equity", "Income", "Expenses", "Cash",
              "Total", "Answer", "Option", "Both", "Neither", "Only", "None", "All", "Each", "Its", "Their", "There",
              "These", "Those", "For", "From", "With", "Without", "And", "But", "Also", "Note", "Step", "Working"}
    vocab = _common_words()
    return {n for n in found if n.split()[0] not in common and n.split()[0].lower() not in vocab}


@lru_cache(maxsize=1)
def _common_words() -> frozenset:
    """Words written in lower case anywhere in the study notes ('management', 'fair', 'closing'): a capitalised
    one at the start of a sentence is an ordinary word, not a person's or business's name."""
    words: set[str] = set()
    for code in sorted(p.name for p in material.MATERIAL_DIR.iterdir() if p.is_dir()):
        for t in material.course_topics(code):
            words |= set(re.findall(r"(?<![A-Za-z])([a-z]{3,})(?![A-Za-z])", json.dumps(t)))
    return frozenset(words)


def untire_false_matches(db: Session, code: str) -> int:
    """Questions retired by the old name check (which took 'Management' or 'Fair' for a business name) go back to
    their pool when they do not really copy a worked example."""
    index = _example_index(db, code)
    back = 0
    for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.course_code == code,
                                                       PracticeQuestion.origin == "generated",
                                                       PracticeQuestion.pool == "retired",
                                                       PracticeQuestion.retired_by_staff.is_(False))):
        if _copies_example(q, index):
            continue
        if defects(q.question, q.options, q.correct_index, q.explanation):
            continue  # retired by the validator: stays retired
        level = q.difficulty or "medium"
        if POOL_FOR.get(level) == "mock" and any(similar(q.question, p) > 0.6 for p in db.scalars(
                select(PracticeQuestion.question).where(PracticeQuestion.topic_id == q.topic_id,
                                                        PracticeQuestion.pool == "practice"))):
            continue  # a copy of a practice question stays out of the mock pool
        pool = POOL_FOR.get(level, "practice")
        if pool == "mock" and not balanced_options(q.options, q.correct_index):
            pool = "practice"
        q.pool = pool
        back += 1
    db.commit()
    return back


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]{3,}(?:\.\d+)?", text)}


# US -> British (ICAP) spelling. Stems ending in -ize/-yze; plus a few whole words.
_IZE = re.compile(r"\b(recogn|organ|capital|amort|real|categor|summar|minim|maxim|util|author|standard|character|"
                  r"prior|emphas|apolog|special|central|internal|final|equal|subsid|monet|critic|jeopard)iz(e|es|ed|ing|"
                  r"ation|ations|er|ers|able)\b", re.I)
_UK_WORDS = {"analyze": "analyse", "analyzed": "analysed", "analyzes": "analyses", "analyzing": "analysing",
             "favor": "favour", "favorable": "favourable", "unfavorable": "unfavourable", "labor": "labour",
             "behavior": "behaviour", "center": "centre", "centers": "centres", "fulfill": "fulfil",
             "fulfillment": "fulfilment", "judgment": "judgement", "judgments": "judgements",
             "honor": "honour", "endeavor": "endeavour", "color": "colour", "defense": "defence",
             "license": "licence", "catalog": "catalogue", "enroll": "enrol", "enrollment": "enrolment"}
_UK_RE = re.compile(r"\b(" + "|".join(_UK_WORDS) + r")\b", re.I)


def british(text: str) -> str:
    def keep_case(src: str, out: str) -> str:
        return out[:1].upper() + out[1:] if src[:1].isupper() else out

    text = _IZE.sub(lambda m: m.group(1) + "is" + m.group(2), text)
    return _UK_RE.sub(lambda m: keep_case(m.group(0), _UK_WORDS[m.group(0).lower()]), text)


def clean_style(text: str) -> str:
    text = MATERIAL_PHRASES.sub("", text or "").strip()
    text = TIMES_X.sub(" × ", text)
    text = british(text)
    return text[:1].upper() + text[1:] if text else text


def balanced_options(options: list[str], answer: int) -> bool:
    """The correct option must not stand out as the longest, most detailed one: at most 10% (plus a few
    characters) longer than the longest wrong option, and not far above their average."""
    lens = [len(o) for o in options]
    others = [n for i, n in enumerate(lens) if i != answer]
    return lens[answer] <= 1.10 * max(others) + 4 and lens[answer] <= 1.45 * (sum(others) / len(others)) + 8


LETTERS = "ABCDEFGH"
# "Option 1", "option (b)", "Option B" (a bare lower-case letter is ordinary text: "an option a student...")
_OPT_REF = re.compile(r"\b([Oo]ption)\s*(?:\(([0-9A-Ha-h])\)|([0-9]|[A-H]))(?![\w])")


_OPT_WORD = re.compile(r"\b(?:the\s+)?(?:(first|second|third|fourth|last)\s+option|option\s+(one|two|three|four))\b", re.I)


def explanation_for(q, order: list[int] | None = None) -> str:
    """The explanation with any 'Option 1' / 'option (b)' reference rewritten to the letter the student actually
    saw (options are shuffled per mock attempt). Numbers written 0-based or 1-based are both understood."""
    text = q.explanation or ""
    n = len(q.options)
    order = order or list(range(n))
    refs = list(_OPT_REF.finditer(text))
    if not refs and not _OPT_WORD.search(text):
        return text
    def val(m):
        return m.group(2) or m.group(3)

    digits = [int(val(m)) for m in refs if val(m).isdigit()]
    base = 0
    if digits and 0 not in digits:
        if max(digits) >= n:
            base = 1
        else:
            said = re.search(r"\b[Oo]ption\s*\(?([0-9])\)?\s*(?:is|was)\s*(?:the\s*)?correct", text)
            if said and int(said.group(1)) == q.correct_index + 1 and q.correct_index + 1 < n + 1:
                base = 1

    def swap(m: re.Match) -> str:
        v = val(m)
        i = int(v) - base if v.isdigit() else ord(v.upper()) - 65
        if not 0 <= i < n or i not in order:
            return m.group(0)
        return f"{m.group(1)} {LETTERS[order.index(i)]}"

    words = {"first": 0, "second": 1, "third": 2, "fourth": 3, "one": 0, "two": 1, "three": 2, "four": 3,
             "last": n - 1}

    def swap_word(m: re.Match) -> str:
        i = words[(m.group(1) or m.group(2)).lower()]
        return f"option {LETTERS[order.index(i)]}" if i in order else m.group(0)

    text = _OPT_REF.sub(swap, text)
    text = _OPT_WORD.sub(swap_word, text)
    return re.sub(r"(^|[.!?]\s+)option ([A-H])", lambda m: f"{m.group(1)}Option {m.group(2)}", text)


def is_calculation(q) -> bool:
    """A question that needs working with figures (at least two amounts in the question)."""
    return len(re.findall(r"\d[\d,]*(?:\.\d+)?\s*(?:%|m\b|million)?", q.question)) >= 2 and bool(
        re.search(r"\d[\d,]{2,}|\d+(?:\.\d+)?\s*%", q.question))


# ---------- Arithmetic check ----------

_CHARS = set("0123456789,.%() +-−×x*/÷")
_OPS = "+-−×x*/÷"
_SCALE = {"million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "thousand": 1e3, "'000": 1e3}


def _evaluate(expr: str) -> float | None:
    py = expr.replace("−", "-").replace("×", "*").replace("x", "*").replace("÷", "/").replace(",", "")
    py = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", py)
    if not re.fullmatch(r"[\d.\s()+\-*/]+", py) or not re.search(r"\d", py):
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # "2 (3)" style text is not a calculation
            return float(eval(py, {"__builtins__": {}}))  # noqa: S307  digits and operators only
    except Exception:  # noqa: BLE001
        return None


def check_arithmetic(text: str) -> list[str]:
    """Recomputes every written calculation step ('a − b = c', 'a × b + c = d = e') and returns those that do not
    reconcile. Chains are checked link by link; 'Rs.' is ignored and 'Rs. 1,092 million' is read as 1,092,000,000."""
    text = re.sub(r"Rs\.?\s*", "", text or "")
    bad = []
    parts = text.split("=")
    for i in range(len(parts) - 1):
        left, right = parts[i], parts[i + 1]
        j = len(left)
        while j > 0 and left[j - 1] in _CHARS:
            j -= 1
        lhs = left[j:].strip()
        k = 0
        while k < len(right) and right[k] in _CHARS and right[k:k + 2] != ", ":  # ', ' ends a figure
            k += 1
        rhs, after = right[:k].strip(), right[k:].lstrip().lower()
        if not lhs or not rhs or not any(o in lhs.lstrip("-−") for o in _OPS):
            continue
        before = left[:j].rstrip()
        if lhs[0] in _OPS and before and before[-1].isalnum():
            continue  # the sum continues from words ('40,000 + additions − 4,500 = ...'): not a full calculation
        if lhs.count("(") != lhs.count(")") or rhs.count("(") != rhs.count(")"):
            continue
        rhs = rhs.rstrip(",.").rstrip()
        bracketed = bool(re.fullmatch(r"\([\d,.]+\)", rhs))  # (9,900): an outflow, shown either sign
        a, b = _evaluate(lhs), _evaluate(rhs[1:-1] if bracketed else rhs)
        if a is None or b is None:
            continue
        if bracketed:
            a = abs(a)
        unit = re.match(r"(million|mn|m|billion|thousand|'000)\b", after)
        targets = [b] + ([b * _SCALE[unit.group(1)]] if unit else [])  # '41m' may already be in millions

        def close(x, y):
            return abs(x - y) <= max(0.01 if abs(y) < 10 else 1.0, abs(y) * 0.005)

        if not any(close(a, t) for t in targets):
            bad.append(f"{lhs} = {rhs} (works out to {a:,.2f})")
    return bad


# ---------- Writing questions ----------

STYLE = {
    "practice": ("easy and medium practice questions that check understanding of one idea at a time: short "
                 "scenarios, applying a rule, or a one- or two-step calculation"),
    "mock": ("exam-standard and hard ICAP CAF objective questions, at or above the real exam: at least half are "
             "multi-step calculations and at least 40% are hard, scenario-based application rather than "
             "definition recall, each on a different concept, and where it suits the "
             "topic 'Which TWO of the following statements are correct?' items (options then list pairs, e.g. "
             "'(i) and (iii)'). Build the wrong options from the COMMON MISTAKES so each distractor is a mistake a "
             "real student makes"),
}


def _material_for(db: Session, code: str, topic: Topic) -> tuple[str, dict]:
    chunks = db.scalars(select(Chunk).where(Chunk.store == code, Chunk.topic_id == topic.id)).all()
    chunks = random.sample(chunks, len(chunks))  # a different part of the chapter each time
    notes = "\n\n".join(c.text for c in chunks)[:7000]
    t = next((x for x in material.course_topics(code) if x["title"] == topic.title), {}) or {}
    return notes, t


def generate(db: Session, code: str, topic: Topic, count: int, pool: str = "practice") -> list[PracticeQuestion]:
    """Writes, checks and saves up to `count` new questions for one chapter and pool. Questions that fail any check
    are discarded and never stored; if too many fail, one more batch is written."""
    saved = _generate_once(db, code, topic, count, pool)
    if len(saved) < count:
        saved += _generate_once(db, code, topic, count - len(saved), pool)
    return saved


def _generate_once(db: Session, code: str, topic: Topic, count: int, pool: str = "practice") -> list[PracticeQuestion]:
    if not llm.online():
        return []
    notes, t = _material_for(db, code, topic)
    if not notes:
        return []
    examples = t.get("worked_examples") or []
    mistakes = "\n".join(f"- {m['mistake']} (correct: {m['correct_way']})" for m in t.get("common_mistakes") or [])
    existing = list(db.scalars(select(PracticeQuestion.question).where(PracticeQuestion.topic_id == topic.id)))
    practice_texts = list(db.scalars(select(PracticeQuestion.question).where(
        PracticeQuestion.topic_id == topic.id, PracticeQuestion.pool == "practice")))
    avoid_names = set().union(*(names_in(e["question"]) for e in examples)) if examples else set()
    avoid_numbers = set().union(*(numbers_in(e["question"]) for e in examples)) if examples else set()
    levels = "easy or medium" if pool == "practice" else "exam or hard"
    ask = max(count + 2, int(count * 1.6))  # some are discarded by the checks
    out = llm.generate_json(
        f"You are an ICAP examiner writing {code} objective questions for the chapter '{topic.title}'.\n"
        f"Write {ask} multiple-choice questions: {STYLE[pool]}.\n"
        "Rules:\n"
        "- Test only rules and facts in the NOTES, but write NEW scenarios with NEW names, businesses and numbers. "
        f"Never use these names: {', '.join(sorted(avoid_names)) or 'none'}. Never reuse these figures: "
        f"{', '.join(sorted(avoid_numbers)) or 'none'}. Do not restate a worked example.\n"
        "- Write like a real exam paper or tutor. Never say 'according to the material', 'the notes', or 'the text'.\n"
        "- Exactly 4 options of similar length and style (within about 15% of each other). The correct option must "
        "not be the longest or the most detailed one. Numbers in options use the same format (Rs. 1,234,000).\n"
        "- Every question has exactly ONE defensible answer: state every fact needed to decide it (e.g. which "
        "measurement model, policy or date applies). Do not test anything the notes leave open.\n"
        "- British/ICAP spelling (recognise, organisation, judgement). Scenario dates use 2025-2027.\n"
        "- Use '×' for multiplication, never 'x'.\n"
        "- In the explanation refer to options by their wording or value, never as 'Option 1' or 'option B' "
        "(options are shuffled for each student).\n"
        "- The explanation shows the working step by step (e.g. '2,000 × 2,300 = 4,600,000') and says, for each "
        "wrong option, which mistake produces it; every figure in it must be arithmetically correct.\n"
        f'- difficulty is one of: {levels}.\n'
        'Return JSON {"questions": [{"q": "...", "options": ["...","...","...","..."], "answer": 0, '
        '"difficulty": "...", "explanation": "..."}]}\n\n'
        f"COMMON MISTAKES:\n{mistakes or '(none listed)'}\n\nEXISTING QUESTIONS (do not repeat):\n"
        + "\n".join(f"- {q[:160]}" for q in existing[:40]) + f"\n\nNOTES:\n{notes}",
        temperature=0.8,
    )
    out = {"questions": out} if isinstance(out, list) else out
    candidates = []
    for q in out.get("questions", []):
        if not isinstance(q, dict):
            continue
        opts, ans = q.get("options") or [], q.get("answer")
        if not q.get("q") or len(opts) != 4 or not isinstance(ans, int) or not 0 <= ans < 4:
            continue
        text = clean_style(str(q["q"]))
        options = [clean_style(str(o)) for o in opts]
        expl = clean_style(str(q.get("explanation", "")))
        level = q.get("difficulty") if q.get("difficulty") in LEVELS else ("medium" if pool == "practice" else "exam")
        if POOL_FOR[level] != pool:
            level = "medium" if pool == "practice" else "exam"
        reasons = []
        if names_in(text) & avoid_names:
            reasons.append("reuses a worked-example name")
        if len(numbers_in(text) & avoid_numbers) >= 2:
            reasons.append("reuses worked-example figures")
        if any(similar(text, e) > 0.55 for e in existing + [c["q"] for c in candidates]
               + [e["question"] for e in examples]):
            reasons.append("too close to an existing question")
        if not balanced_options(options, ans):
            reasons.append("correct option stands out by length")
        if check_arithmetic(expl):
            reasons.append("arithmetic in the explanation does not reconcile")
        reasons += defects(text, options, ans, expl)
        if pool == "mock" and any(similar(text, p) > 0.6 for p in practice_texts):
            reasons.append("too close to a practice question")
        if not reasons:
            candidates.append({"q": text, "options": options, "answer": ans, "explanation": expl, "level": level})
    candidates = [c for c in _verify(code, topic.title, notes, candidates)
                  if not defects(c["q"], c["options"], c["answer"], c["explanation"])]
    saved = []
    for c in candidates[:count]:
        pq = PracticeQuestion(course_code=code, topic_id=topic.id, question=c["q"], options=c["options"],
                              correct_index=c["answer"], explanation=c["explanation"], origin="generated",
                              difficulty=c["level"], pool=pool, source_chunk_ids=[])
        db.add(pq)
        saved.append(pq)
    db.commit()
    return saved


def _verify(code: str, title: str, notes: str, cands: list[dict]) -> list[dict]:
    """A second, independent pass answers each question without seeing the key. Disagreements are dropped."""
    if not cands:
        return []
    listing = [{"n": i, "q": c["q"], "options": c["options"]} for i, c in enumerate(cands)]
    try:
        out = llm.generate_json(
            f"You are checking {code} exam questions on '{title}'. Solve each question yourself, working any "
            "calculation step by step, and give the index (0-3) of the single correct option, or -1 if no option "
            "is correct, more than one is defensible, or the question leaves out a fact needed to decide (for example "
            "it does not say whether the cost or revaluation model is used). Use the NOTES for the rules.\n"
            'Return JSON {"answers": [{"n": 0, "answer": 2}]}\n\n'
            f"QUESTIONS:\n{json.dumps(listing, ensure_ascii=False)}\n\nNOTES:\n{notes[:5000]}",
            temperature=0.0)
    except llm.LLMUnavailable:
        return []  # unchecked questions are never saved
    out = {"answers": out} if isinstance(out, list) else out
    solved = {a.get("n"): a.get("answer") for a in out.get("answers", []) if isinstance(a, dict)}
    return [c for i, c in enumerate(cands) if solved.get(i) == c["answer"]]


# ---------- Polishing existing exam questions (QA round 2) ----------

def polish(db: Session, code: str, topic: Topic, qs: list[PracticeQuestion]) -> dict:
    """Rewrites a batch of existing questions in place so that: exactly one answer is defensible (a missing fact
    is added to the stem), the four options are of similar length and style, spelling is British, scenario years
    are current, and the explanation names options by their wording, not 'Option 1'. The correct option stays in
    the same position, so past attempts keep their marks. Each rewrite must pass the style, balance and arithmetic
    checks and an independent solver; otherwise the original is kept (or retired when the solver finds it
    ambiguous and no valid rewrite exists). Returns counts and the originals, for a backup."""
    if not qs or not llm.online():
        return {"rewritten": 0, "kept": len(qs), "retired": 0, "originals": []}
    notes, _ = _material_for(db, code, topic)
    listing = [{"n": i, "q": q.question, "options": q.options, "answer": q.correct_index,
                "explanation": q.explanation} for i, q in enumerate(qs)]
    out = llm.generate_json(
        f"You are an ICAP examiner reviewing {code} exam questions on '{topic.title}'. For EACH question return a "
        "corrected version:\n"
        "- Make sure exactly ONE option is defensible. If the stem leaves out a fact needed to decide (e.g. whether "
        "the cost or revaluation model is used, the reporting date, the policy), add that fact to the stem.\n"
        "- Rewrite the options so all four are similar in length (within about 15%) and style; the correct option "
        "must not be the longest or most detailed. Keep the correct option at the SAME index (\"answer\") and keep "
        "its meaning; wrong options stay wrong and should reflect real student mistakes.\n"
        "- British/ICAP spelling. Change scenario years before 2025 to 2025-2027, consistently in the stem, options "
        "and explanation (do not change dates of standards, e.g. 'effective 1 January 2019').\n"
        "- The explanation shows the working and explains each wrong option by its wording or value, never as "
        "'Option 1', 'option B', 'option one' or 'the first option' (options are shuffled for each student). Every "
        "figure must be arithmetically correct.\n"
        "- Do not use 'according to the material' or 'the notes'.\n"
        'Return JSON {"questions": [{"n": 0, "q": "...", "options": ["...","...","...","..."], "answer": 0, '
        '"explanation": "...", "ambiguous_originally": false}]}\n\n'
        f"QUESTIONS:\n{json.dumps(listing, ensure_ascii=False)}\n\nNOTES:\n{notes[:5000]}",
        temperature=0.3)
    out = {"questions": out} if isinstance(out, list) else out
    fixed, rejected = {}, {}
    for r in out.get("questions", []):
        if not isinstance(r, dict) or not isinstance(r.get("n"), int) or not 0 <= r["n"] < len(qs):
            continue
        q = qs[r["n"]]
        opts = [clean_style(str(o)) for o in (r.get("options") or [])]
        text, expl = clean_style(str(r.get("q") or "")), clean_style(str(r.get("explanation") or ""))
        why = ("shape" if len(opts) != 4 or r.get("answer") != q.correct_index or len(text) < 20 or not expl
               else "balance" if not balanced_options(opts, q.correct_index)
               else "arithmetic" if check_arithmetic(expl)
               else "validator" if defects(text, opts, q.correct_index, expl)
               else None)
        if why:
            rejected[why] = rejected.get(why, 0) + 1
            continue
        fixed[r["n"]] = {"q": text, "options": opts, "answer": q.correct_index, "explanation": expl,
                         "ambiguous": bool(r.get("ambiguous_originally"))}
    checked = _verify(code, topic.title, notes, [dict(c, n=i) for i, c in fixed.items()])
    ok = {c["n"] for c in checked}
    if len(ok) < len(fixed):
        rejected["solver disagreed"] = len(fixed) - len(ok)
    rewritten = kept = retired = 0
    originals = []
    for i, q in enumerate(qs):
        c = fixed.get(i)
        if c and i in ok:
            originals.append({"id": q.id, "question": q.question, "options": q.options,
                              "explanation": q.explanation, "pool": q.pool})
            q.question, q.options, q.explanation = c["q"], c["options"], c["explanation"]
            rewritten += 1
        elif c and c["ambiguous"] and q.pool == "mock":
            originals.append({"id": q.id, "question": q.question, "options": q.options,
                              "explanation": q.explanation, "pool": q.pool})
            q.pool = "retired"  # flagged ambiguous and no rewrite survived the solver
            retired += 1
        else:
            kept += 1
    db.commit()
    return {"rewritten": rewritten, "kept": kept, "retired": retired, "rejected": rejected, "originals": originals}


# ---------- Validator: every question is checked before it is saved or shown ----------

# The model's own scratch reasoning left in a question ("Wait, let's check", "Let's fix the correct option")
SCRATCH = re.compile(
    r"\b(wait(?=\s*[,.!:;]|\s*$)|hmm+|oops|let['’]s|lets (?:check|see|try|say|re)|let us|if needed|re-?check(?:ing)?|double[- ]check|"
    r"on second thought|i think|we need to|the prompt|as instructed|craft(?:ing)? the|fix(?:ing)? (?:the )?correct|"
    r"correct(?:ed)? option should|actually,|placeholder|tbd|todo)\b", re.I)
# "I will" and "scratch" count only in the working: a question may say "I will pay Asad" or "built from scratch"
SCRATCH_WORKING = re.compile(r"\b(i will|scratch)\b", re.I)
# Amounts that cannot be real: "0,000,000", "1,00", "12345,000", "Rs. ,500"
BAD_AMOUNT = re.compile(r"(?<![\d.,])0,\d{3}|\d,\d{1,2}(?![\d])(?!\s*\))|\d{4,},\d{3}|Rs\.?\s*,|,\d{4,}")
_RESULT = re.compile(r"=\s*(?:Rs\.?\s*)?\(?(\d[\d,]*(?:\.\d+)?)\)?")


def _amounts(text: str) -> list[str]:
    """Figures of 1,000 or more, and percentages, as plain digit strings in order of appearance ('68m' and
    'Rs. 6.8 million' count as 68,000,000 and 6,800,000)."""
    out = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?(?:\s*(?:million|mn|m)\b|%)?", text or ""):
        v = m.group(0).rstrip(".,")
        pct = v.endswith("%")
        mult = 1_000_000 if re.search(r"(million|mn|m)$", v) else 1
        n = re.sub(r"[^\d.]", "", v.rstrip("%"))
        try:
            x = float(n) * mult
        except ValueError:
            continue
        if pct:
            out.append(f"{n}%")
        elif mult == 1 and "," not in v and 1900 <= x <= 2100 and x == int(x):
            continue  # a year, not an amount
        elif x >= 1000:
            out.append(str(int(x)) if x == int(x) else str(x))
    return out


def _short_figures(option: str) -> set[tuple[float, int]]:
    """(value, decimals) of the figures an option writes in a short form: 'Rs. 4.0 million' or '18.0%'."""
    return {(float(n.replace(",", "")), len(n.partition(".")[2]))
            for n in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(?:(?:million|mn|m|billion)\b|%)", option)}


def _results(text: str) -> list[float]:
    """The figures a working arrives at: what follows each '=' sign."""
    return [float(n.replace(",", "")) for n in
            re.findall(r"=\s*(?:Rs\.?\s*|DT[AL]\s*)?[(−-]?\s*(\d[\d,]*(?:\.\d+)?)", text)]


def _reaches(option: str, question: str, working: str) -> bool:
    """True when a working in millions or percent arrives at the option's figure without repeating its unit or
    final zeros ('... = 4' for 'Rs. 4.0 million', '= 18%' for '18.0%', '= 34.87' for 'Rs. 34.9 million')."""
    figures = {v for v in _short_figures(option)} - _short_figures(question)
    return any(abs(round(r, d) - v) < 1e-9 for v, d in figures for r in _results(working))


def defects(question: str, options: list, correct_index, explanation: str) -> list[str]:
    """Why a question must not be used (empty list = fine)."""
    out = []
    opts = [str(o or "").strip() for o in (options or [])]
    if len(opts) != 4 or any(not o for o in opts):
        out.append("not exactly 4 options")
    if not isinstance(correct_index, int) or not 0 <= correct_index < len(opts):
        return out + ["correct option is not one of the options"]
    if len({o.lower() for o in opts}) < len(opts):
        out.append("two options are the same")
    expl = explanation or ""
    texts = [question or "", *opts, expl]
    hit = next((m.group(0) for t in texts for m in [SCRATCH.search(t)] if m), None) or \
        next((m.group(0) for m in [SCRATCH_WORKING.search(expl)] if m), None)
    if hit:
        out.append(f"scratch text left in ('{hit}')")
    if "?" in expl:
        out.append("question mark inside the working")
    bad = next((m.group(0) for t in texts for m in [BAD_AMOUNT.search(t)] if m), None)
    if bad:
        out.append(f"malformed amount ('{bad.strip()}')")
    if check_arithmetic(expl):
        out.append("working does not add up")
    # In a calculation (the explanation shows working with '='), the correct option's figure must be what the main
    # working arrives at. The main working is the explanation up to where it starts on the wrong options.
    given = set(_amounts(question))
    right = set(_amounts(opts[correct_index])) - given
    if right and "=" in expl:
        wrong = set().union(*(set(_amounts(o)) for i, o in enumerate(opts) if i != correct_index)) - right - given
        # the main working ends at the first sentence about a wrong option ("Rs. 360,000 charges the full...",
        # "Option 2 ignores...", "The other options...")
        sentences = re.split(r"(?<=[.;])\s+(?=[A-Z(])", expl)
        main_parts = []
        for sen in sentences:
            lead = set(_amounts(sen[:40]))
            if re.match(r"(?i)(the )?(other|wrong|incorrect|remaining|first|second|third|fourth|last)? ?options?\b", sen) \
                    or (lead & wrong and not lead & right and re.match(r"(?:Rs\.?\s*)?\(?\d", sen)):
                break
            main_parts.append(sen)
        main = " ".join(main_parts)
        chosen = opts[correct_index]
        if not right & set(_amounts(expl)) and not _reaches(chosen, question, expl):
            out.append("correct option's figure does not appear in the working")
        elif "=" in main and not right & set(_amounts(main)) and not _reaches(chosen, question, main):
            out.append("the working arrives at a different figure from the correct option")
    return out
