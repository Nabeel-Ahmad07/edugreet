"""Sign-in for staff/admin (EduGreet accounts) and students (IQSF credentials)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..database import get_db
from ..integrations import iqsf_client
from ..models import User, now
from ..security import (WITHDRAWN_MESSAGE, create_token, get_current_user, permissions_for, student_has_access,
                        verify_password)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class StaffLogin(BaseModel):
    username: str
    password: str


class StudentLogin(BaseModel):
    student_id: str
    password: str


def user_out(db: Session, u: User) -> dict:
    return {
        "id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role,
        "department": u.department, "iqsf_student_id": u.iqsf_student_id,
        "permissions": sorted(permissions_for(db, u)),
    }


@router.post("/staff-login")
def staff_login(body: StaffLogin, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username.strip()))
    if not user or user.role not in ("staff", "admin") or not verify_password(body.password, user.password_hash):
        audit(db, None, "login_failed", f"staff:{body.username[:40]}", "denied", actor_name=body.username[:40])
        raise HTTPException(401, "Wrong username or password")
    if not user.is_active:
        audit(db, user, "login_failed", "staff", "denied", {"reason": "inactive"})
        raise HTTPException(403, "This account is disabled")
    user.last_login_at = now()
    db.commit()
    audit(db, user, "login", "staff_portal")
    return {"token": create_token(user), "user": user_out(db, user)}


@router.post("/student-login")
def student_login(body: StudentLogin, db: Session = Depends(get_db)):
    sid = body.student_id.strip().upper()
    # Student or applicant accounts created by the administrator in EduGreet (not in IQSF)
    local = db.scalar(select(User).where(User.iqsf_student_id == sid, User.role == "student",
                                         User.password_hash.is_not(None)))
    if local:
        if not verify_password(body.password, local.password_hash):
            audit(db, None, "login_failed", f"student:{sid}", "denied", actor_name=sid)
            raise HTTPException(401, "Wrong student ID or password")
        if not local.is_active:
            raise HTTPException(403, "This account is disabled")
        local.last_login_at = now()
        db.commit()
        audit(db, local, "login", "student_portal", detail={"account": "edugreet"})
        return {"token": create_token(local), "user": user_out(db, local)}
    try:
        valid = iqsf_client.verify_credentials(db, sid, body.password)
    except iqsf_client.IQSFUnavailable:
        audit(db, None, "login_failed", f"student:{sid}", "failed", {"reason": "IQSF unavailable"}, actor_name=sid)
        raise HTTPException(503, "IQSF sign-in is temporarily unavailable. Please try again shortly.")
    if not valid:
        audit(db, None, "login_failed", f"student:{sid}", "denied", actor_name=sid)
        raise HTTPException(401, "Wrong student ID or password")
    user, from_cache = iqsf_client.fetch_student(db, sid)
    if not user or not user.is_active:
        raise HTTPException(403, "Your IQSF account is not active")
    if not student_has_access(user):
        audit(db, user, "login_failed", "student_portal", "denied", {"reason": "enrolment withdrawn"})
        raise HTTPException(403, WITHDRAWN_MESSAGE)
    user.last_login_at = now()
    db.commit()
    audit(db, user, "login", "student_portal", detail={"enrollment_from_cache": from_cache})
    return {"token": create_token(user), "user": user_out(db, user)}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_out(db, user)
