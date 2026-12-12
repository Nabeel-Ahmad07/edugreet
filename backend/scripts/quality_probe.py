"""Ask a set of real questions and print full answers, to judge answer quality by eye.

Usage (servers running): .venv/Scripts/python scripts/quality_probe.py
"""
import time

import httpx

API = "http://127.0.0.1:8000"
c = httpx.Client(base_url=API, timeout=180)
student = c.post("/api/auth/student-login", json={"student_id": "IQSF-24-1001", "password": "Test@1001"}).json()
staff = c.post("/api/auth/staff-login", json={"username": "staff1", "password": "Staff@12345"}).json()
hs = {"Authorization": "Bearer " + student["token"]}
hf = {"Authorization": "Bearer " + staff["token"]}

STUDENT_QS = [
    ("CAF-01", "Can I use LIFO to value my inventory?"),
    ("CAF-01", "A machine costs 100k, FVLCD is 70k and VIU 85k. What is the impairment loss?"),
    ("auto", "What is the difference between a qualified opinion and an adverse opinion?"),
    ("CAF-08", "Who is responsible for detecting fraud?"),
    ("CAF-08", "What is the treatment of deferred tax under IAS 12?"),  # not in CAF-08 material
]
KB_QS = [
    "How much is the CAF Group A bundle?",
    "Can I sit CAF Group B without passing any Group A paper?",
    "Do you offer a free trial?",
    "What are your class timings?",  # not published
]


def show(label, r, secs):
    print(f"\n=== {label}  ({secs:.1f}s)")
    print(f"level={r['level']} conf={r['confidence']} retrieval={r.get('retrieval_confidence')} "
          f"course={r.get('course_code')} route={r.get('route_reason')}")
    if r.get("corrected_query"):
        print("rewritten query:", r["corrected_query"])
    print(r["answer"])
    if r.get("removed_claims"):
        print("REMOVED:", r["removed_claims"])
    print("cited:", [s["title"] for s in r.get("sources", []) if s["cited"]])


for course, q in STUDENT_QS:
    t = time.time()
    r = c.post("/api/student/ask", headers=hs, json={"course_code": course, "question": q}).json()
    show(f"[student {course}] {q}", r, time.time() - t)
for q in KB_QS:
    t = time.time()
    r = c.post("/api/staff/kb/ask", headers=hf, json={"question": q}).json()
    show(f"[KB] {q}", r, time.time() - t)

t = time.time()
p = c.post("/api/student/practice", headers=hs, json={"course_code": "CAF-08", "count": 2, "generate_new": True}).json()
print(f"\n=== Generated practice ({time.time() - t:.1f}s): {p['reason']}")
for q in p["questions"]:
    print(f"- [{q['origin']}] {q['topic']}: {q['question']}")
    for i, o in enumerate(q["options"]):
        print(f"     {chr(65 + i)}. {o}")
