"""IQSF integration adapter (Module 8).

All calls to IQSF/Empirica go through this file. Today it talks to the mock API;
when Empirica provides the real API, only this adapter changes.

- Authenticated API calls with an API key            (FE-1)
- Retry, then fall back to cached data if IQSF is down (FE-6)
- Mapping IQSF fields to EduGreet models               (FE-9)
- Every exchange written to the integration log        (FE-11)
"""
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Course, Enrollment, IntegrationLog, User, now


class IQSFUnavailable(Exception):
    pass


def _log(db: Session, operation: str, status: str, records: int = 0, detail: str | None = None):
    db.add(IntegrationLog(operation=operation, status=status, records=records, detail=detail))
    db.commit()


def _request(method: str, path: str, **kw) -> httpx.Response:
    last = None
    for attempt in range(3):
        try:
            r = httpx.request(method, settings.iqsf_api_url + path,
                              headers={"X-API-Key": settings.iqsf_api_key}, timeout=5.0, **kw)
            if r.status_code >= 500:
                raise IQSFUnavailable(f"IQSF returned {r.status_code}")
            return r
        except (httpx.HTTPError, IQSFUnavailable) as e:
            last = e
            time.sleep(0.4 * (attempt + 1))
    raise IQSFUnavailable(str(last))


def verify_credentials(db: Session, student_id: str, password: str) -> bool:
    try:
        r = _request("POST", "/v1/auth/verify", json={"student_id": student_id, "password": password})
        ok = r.status_code == 200 and r.json().get("valid") is True
        _log(db, "auth.verify", "success", 1, f"{student_id}: {'valid' if ok else 'invalid'}")
        return ok
    except IQSFUnavailable as e:
        _log(db, "auth.verify", "failed", 0, str(e))
        raise


def _apply_student(db: Session, data: dict) -> User:
    """Map an IQSF student record onto EduGreet's user and enrollment cache."""
    sid = data["student_id"]
    user = db.scalar(select(User).where(User.iqsf_student_id == sid))
    if not user:
        user = User(username=sid, iqsf_student_id=sid, role="student", full_name=data["full_name"])
        db.add(user)
    user.full_name = data["full_name"]
    user.email = data.get("email")  # data minimisation: we keep only what the portal needs
    user.is_active = data.get("account_status") == "active"
    db.flush()
    known_courses = {c for c in db.scalars(select(Course.code))}
    current = {e.course_code: e for e in user.enrollments}
    seen = set()
    for item in data.get("enrollments", []):
        code = item["course_code"]
        if code not in known_courses:
            continue
        seen.add(code)
        if code in current:
            current[code].status = item["status"]
            current[code].synced_at = now()
        else:
            user.enrollments.append(Enrollment(course_code=code, status=item["status"]))
    for code, e in current.items():
        if code not in seen:
            db.delete(e)  # no longer in IQSF's record
    db.flush()
    db.refresh(user)
    from ..records import upsert_student  # keep the student record (Module 4) in step with IQSF

    upsert_student(db, user, data.get("mobile"))
    db.commit()
    return user


def fetch_student(db: Session, student_id: str) -> tuple[User | None, bool]:
    """Returns (user, from_cache). Falls back to the cached copy if IQSF is unavailable."""
    try:
        r = _request("GET", f"/v1/students/{student_id}")
        if r.status_code == 404:
            return None, False
        r.raise_for_status()
        user = _apply_student(db, r.json())
        _log(db, "student.fetch", "success", 1, student_id)
        return user, False
    except IQSFUnavailable as e:
        _log(db, "student.fetch", "fallback", 0, f"{student_id}: using cached record ({e})")
        return db.scalar(select(User).where(User.iqsf_student_id == student_id)), True


def sync_all(db: Session) -> dict:
    """Scheduled / manual sync of all students (FE-4, FE-7)."""
    try:
        r = _request("GET", "/v1/students")
        r.raise_for_status()
        students = r.json()["students"]
        for s in students:
            _apply_student(db, s)
        _log(db, "students.sync", "success", len(students))
        return {"status": "success", "records": len(students)}
    except IQSFUnavailable as e:
        _log(db, "students.sync", "failed", 0, f"IQSF unavailable, cached data kept: {e}")
        return {"status": "failed", "records": 0, "detail": "IQSF is unavailable. Cached data is still being used."}
