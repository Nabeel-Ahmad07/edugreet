"""Mock IQSF / Empirica student system.

This stands in for Empirica's API until the real one is available (Phase 1 request, item 11b).
It serves TEST students only, read from data/mock_iqsf_students.csv.

Run:  uvicorn mock_iqsf.app:app --port 8001
"""
import csv
import hmac
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

import os

DATA = Path(__file__).resolve().parent.parent / "data" / "mock_iqsf_students.csv"
API_KEY = os.environ.get("IQSF_API_KEY", "dev-empirica-key")

app = FastAPI(title="Mock IQSF / Empirica API", version="0.1")
state = {"outage": False}


def load_students() -> dict[str, dict]:
    students = {}
    with open(DATA, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            enrollments = []
            for item in filter(None, (row.get("enrollments") or "").split(";")):
                code, status = item.split(":")
                enrollments.append({"course_code": code.strip(), "status": status.strip()})
            students[row["student_id"]] = {
                "student_id": row["student_id"], "password": row["password"], "full_name": row["full_name"],
                "email": row["email"], "mobile": row["mobile"], "account_status": row["account_status"],
                "enrollments": enrollments,
            }
    return students


def check_key(x_api_key: str = Header(default="")):
    if state["outage"]:
        raise HTTPException(503, "IQSF system temporarily unavailable (simulated outage)")
    if not hmac.compare_digest(x_api_key, API_KEY):
        raise HTTPException(401, "Invalid API key")


def public(s: dict) -> dict:
    return {k: v for k, v in s.items() if k != "password"}


class Credentials(BaseModel):
    student_id: str
    password: str


@app.post("/v1/auth/verify", dependencies=[Depends(check_key)])
def verify(c: Credentials):
    s = load_students().get(c.student_id.strip().upper())
    ok = bool(s) and hmac.compare_digest(s["password"], c.password) and s["account_status"] == "active"
    return {"valid": ok, "student_id": s["student_id"] if ok else None}


@app.get("/v1/students/{student_id}", dependencies=[Depends(check_key)])
def get_student(student_id: str):
    s = load_students().get(student_id.upper())
    if not s:
        raise HTTPException(404, "Student not found")
    return public(s)


@app.get("/v1/students", dependencies=[Depends(check_key)])
def list_students():
    return {"students": [public(s) for s in load_students().values()],
            "generated_at": datetime.now(timezone.utc).isoformat()}


@app.post("/admin/outage/{on}")
def toggle_outage(on: bool):
    """Demo helper: simulate the IQSF system going down, to show EduGreet's fallback."""
    state["outage"] = on
    return state


@app.get("/health")
def health():
    return {"ok": not state["outage"]}
