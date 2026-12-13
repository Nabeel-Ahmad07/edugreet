"""Authentication and access control (Module 7 FE-2 to FE-5, Module 11).

Access is decided in two layers, both editable by the System Administrator:
  1. Role-permission matrix: which role may view / create / update / approve / export each resource.
  2. Department access (staff only): which resources each department works with. Staff also see only
     the records and conversations that belong to their own department (record-level rule).
A staff member's rights are the matrix rights of the "staff" role, limited to their department's resources.
Students have a fixed set of rights for their own portal.
"""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import DepartmentAccess, RolePermission, User

bearer = HTTPBearer(auto_error=False)

RESOURCES = {
    "conversations": "Conversations (voice, WhatsApp)",
    "records": "Lead, applicant and student records",
    "escalations": "Escalations and pending actions",
    "knowledge": "Knowledge base and knowledge gaps",
    "analytics": "Analytics dashboard",
    "reports": "Reports and scheduled reports",
    "payments": "Payments, refunds and reconciliation",
    "audit": "Audit log",
    "users": "Users, roles and permissions",
    "settings": "System configuration and alerts",
    "mock_exams": "Mock exams (attempts, integrity log, exam questions and settings)",
}
ACTIONS = ["view", "create", "update", "approve", "export"]
ROLES = {"admin": "System Administrator", "staff": "Staff", "student": "Student or Applicant"}
DEPARTMENTS = ["Admissions", "Accounts", "Academics", "Student Support"]

# Starting matrix. The administrator can change it on the Users & Permissions screen.
DEFAULT_MATRIX: dict[str, dict[str, list[str]]] = {
    "admin": {r: list(ACTIONS) for r in RESOURCES},
    "staff": {
        "conversations": ["view", "create"],
        "records": ["view", "create", "update", "export"],
        "escalations": ["view", "update"],
        "knowledge": ["view", "update"],          # staff propose updates; approval stays with the admin
        "analytics": ["view"],
        "reports": ["view", "export"],
        "payments": ["view", "update"],           # fee adjustments; refunds need "approve"
        "mock_exams": ["view"],                   # accept/void/reset ("approve") and settings ("update"): admin
    },
    "student": {},
}
DEFAULT_DEPARTMENTS: dict[str, list[str]] = {
    "Admissions": ["conversations", "records", "escalations", "knowledge", "analytics", "reports", "mock_exams"],
    "Accounts": ["conversations", "escalations", "payments", "analytics", "reports"],
    "Academics": ["conversations", "escalations", "knowledge", "analytics", "reports", "mock_exams"],
    "Student Support": ["conversations", "records", "escalations", "knowledge", "analytics", "mock_exams"],
}
STUDENT_RIGHTS = {"exam:use", "own:view"}
# The administrator can never remove these from the admin role (prevents locking everyone out).
ADMIN_LOCKED = {"users:view", "users:update", "settings:view", "settings:update", "audit:view"}


def ensure_access_defaults(db: Session) -> None:
    if not db.scalar(select(RolePermission).limit(1)):
        for role, res in DEFAULT_MATRIX.items():
            for r, acts in res.items():
                db.add_all(RolePermission(role=role, resource=r, action=a) for a in acts)
    if not db.scalar(select(DepartmentAccess).limit(1)):
        for dept, res in DEFAULT_DEPARTMENTS.items():
            db.add_all(DepartmentAccess(department=dept, resource=r) for r in res)
    # Resources added later get their starting rows once, matching who could already use that screen
    # (mock exams were open to anyone with records or knowledge view; settings and actions to the admin).
    for resource in ("mock_exams",):
        if not db.scalar(select(RolePermission).where(RolePermission.resource == resource).limit(1)):
            for role, res in DEFAULT_MATRIX.items():
                db.add_all(RolePermission(role=role, resource=resource, action=a) for a in res.get(resource, []))
        if not db.scalar(select(DepartmentAccess).where(DepartmentAccess.resource == resource).limit(1)):
            have = department_access(db)
            for dept in DEPARTMENTS:
                if {"records", "knowledge"} & set(have.get(dept, [])):
                    db.add(DepartmentAccess(department=dept, resource=resource))
    db.commit()


def matrix(db: Session) -> dict[str, dict[str, list[str]]]:
    out = {role: {r: [] for r in RESOURCES} for role in ROLES}
    for p in db.scalars(select(RolePermission)):
        if p.role in out and p.resource in RESOURCES:
            out[p.role][p.resource].append(p.action)
    for role in out:
        for r in out[role]:
            out[role][r] = [a for a in ACTIONS if a in out[role][r]]
    return out


def department_access(db: Session) -> dict[str, list[str]]:
    out = {d: [] for d in DEPARTMENTS}
    for row in db.scalars(select(DepartmentAccess)):
        out.setdefault(row.department, []).append(row.resource)
    return out


def permissions_for(db: Session, user: User) -> set[str]:
    if user.role == "student":
        return set(STUDENT_RIGHTS)
    rows = db.scalars(select(RolePermission).where(RolePermission.role == user.role)).all()
    perms = {f"{p.resource}:{p.action}" for p in rows}
    if user.role == "admin":
        return perms | ADMIN_LOCKED
    allowed = set(department_access(db).get(user.department or "", []))
    return {p for p in perms if p.split(":")[0] in allowed}


def is_scoped(user: User) -> bool:
    """Staff see only their own department's records and conversations; the administrator sees all."""
    return user.role != "admin"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str | None) -> bool:
    if not hashed:
        return False
    return bcrypt.checkpw(password.encode(), hashed.encode())


def create_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")
    if user.role == "student" and not student_has_access(user):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WITHDRAWN_MESSAGE)
    return user


WITHDRAWN_MESSAGE = ("Your IQSF enrolment is no longer active, so the EduGreet student portal is closed for this "
                     "account. Please contact IQSF if this is a mistake.")


def student_has_access(user: User) -> bool:
    """An IQSF student keeps portal access while IQSF lists at least one active enrolment. Withdrawn (or expired)
    on every course closes the portal, the same as the Withdrawn stage on their record. Accounts the administrator
    created in EduGreet (applicants, no IQSF enrolment yet) are not affected."""
    if user.role != "student" or user.password_hash:
        return True
    return not user.enrollments or any(e.status == "active" for e in user.enrollments)


def has(db: Session, user: User, permission: str) -> bool:
    return permission in permissions_for(db, user)


def require(permission: str):
    """Dependency that checks the permission matrix (and department) and audit-logs denials."""

    def checker(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if not has(db, user, permission):
            from .audit import audit

            audit(db, user, "permission_check", permission, "denied")
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this")
        return user

    return checker
