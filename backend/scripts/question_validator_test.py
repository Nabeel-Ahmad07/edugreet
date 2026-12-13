"""Offline checks for the question validator (app/questions.py: defects). No server or database needed.
Usage: .venv\\Scripts\\python scripts\\question_validator_test.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.questions import defects  # noqa: E402

fails = 0


def check(name, cond, info=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    fails += not cond


GOOD = ("A trader bought 2,000 units at Rs. 2,000 each and sold them for Rs. 5,400,000. Replacement cost is "
        "Rs. 2,300 per unit. What is profit under physical capital maintenance?",
        ["Rs. 800,000", "Rs. 1,400,000", "Rs. 1,160,000", "Rs. 560,000"], 0,
        "Physical capital to maintain = 2,000 × 2,300 = 4,600,000, so profit = 5,400,000 − 4,600,000 = Rs. 800,000. "
        "Rs. 1,400,000 is the money profit (5,400,000 − 4,000,000 = 1,400,000).")
check("a correct calculation question passes", not defects(*GOOD), defects(*GOOD))

q, o, a, e = GOOD
r = defects(q, o, a, e + " Wait, let's check numbers again.")
check("scratch text 'Wait, let's check' is caught", any("scratch" in x for x in r), r)
r = defects(q, o, a, e.replace("Physical", "Let's craft the question. Physical"))
check("'Let's craft' is caught", any("scratch" in x for x in r), r)
r = defects(q, o, a, e + " Use a lower rate if needed.")
check("'if needed' is caught", any("scratch" in x for x in r), r)
r = defects(q, o, a, e.replace("= Rs. 800,000.", "= Rs. 800,000?"))
check("a '?' inside the working is caught", any("question mark" in x for x in r), r)
r = defects(q, ["Rs. 800,000", "Rs. 0,000,000", "Rs. 1,160,000", "Rs. 560,000"], 0, e)
check("'Rs. 0,000,000' is caught", any("malformed" in x for x in r), r)
r = defects(q, o, 7, e)
check("a correct option that is not among the options is caught", any("not one of the options" in x for x in r), r)
r = defects(q, ["Rs. 900,000", "Rs. 1,400,000", "Rs. 1,160,000", "Rs. 560,000"], 0, e)
check("a working that arrives at a figure not in the correct option is caught", bool(r), r)
r = defects(q, ["Rs. 800,000", "Rs. 800,000", "Rs. 1,160,000", "Rs. 560,000"], 0, e)
check("two identical options are caught", any("same" in x for x in r), r)
r = defects(q, o, a, "Profit = 5,400,000 − 4,600,000 = Rs. 900,000.")
check("working that does not add up is caught", any("add up" in x for x in r), r)
concept = ("Which item is a liability under the Conceptual Framework?",
           ["A board decision to expand next year, budgeted at Rs. 15,000,000",
            "An advance of Rs. 1,200,000 received from a customer for goods due next month",
            "A non-cancellable contract to buy electricity at market rates", "A remote regulatory penalty"], 1,
           "A liability is a present obligation from a past event. The advance received creates one.")
check("a conceptual question with amounts in its options passes", not defects(*concept), defects(*concept))
print(f"\n{fails} FAILED" if fails else "\nALL PASSED")
sys.exit(1 if fails else 0)
