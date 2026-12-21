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
short = ("Goods bought from a subsidiary for Rs. 50 million at 25% mark-up are 40% unsold. What is the URP?",
         ["Rs. 5.0 million", "Rs. 4.0 million", "Rs. 2.5 million", "Rs. 10.0 million"], 1,
         "Goods held = 50 × 40% = 20; URP = 20 × 25/125 = 4. Rs. 5 million wrongly applies 25% to the selling price.")
check("a working in millions that leaves the unit out passes", not defects(*short), defects(*short))
check("the same question with the wrong option marked correct is caught", bool(defects(short[0], short[1], 2, short[3])))
check("'lets' as an ordinary verb passes", not defects("A manager lets a supplier pay for a holiday. What is at risk?",
                                                       ["Objectivity", "Integrity", "Secrecy", "Skill"], 0, "Objectivity."))
check("'wait' and 'I will' inside law options pass", not defects(
    "Which is a valid promissory note?", ["I owe Asad Rs. 50,000", "I promise to pay Asad Rs. 50,000",
    "I will pay Asad Rs. 50,000 if I win", "Must wait for the due date"], 1, "Only the second is an unconditional promise."))
r = defects(q, o, a, e + " I will now check the figures.")
check("'I will' in the working is caught", any("scratch" in x for x in r), r)
check("'from scratch' in a question passes", not defects("A budget built by justifying every activity from scratch is:",
    ["Incremental", "Rolling", "Zero-based", "Flexible"], 2, "Zero-based budgeting."))
r = defects(q, o, a, e + " Scratch: recheck later.")
check("'scratch' in the working is caught", any("scratch" in x for x in r), r)
print(f"\n{fails} FAILED" if fails else "\nALL PASSED")
sys.exit(1 if fails else 0)
