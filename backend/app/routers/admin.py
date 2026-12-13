"""System Administrator API (Modules 10 and 11): audit log viewer, users, roles, department permissions,
permission matrix, system configuration and monitoring alerts. Every change here is written to the audit log.

The audit log is read-only through the interface: there is no endpoint that edits or deletes an entry.
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import alerts as alerts_mod
from .. import settings_store
from ..audit import audit, verify_chain
from ..database import get_db
from ..models import AuditLog, DepartmentAccess, RolePermission, User
from ..timefmt import PKT
from ..security import student_has_access
from ..security import (ACTIONS, ADMIN_LOCKED, DEPARTMENTS, RESOURCES, ROLES, department_access, hash_password,
                        matrix, permissions_for, require)

router = APIRouter(prefix="/api/admin", tags=["admin"])


# ---------- Audit log viewer (Module 10) ----------

@router.get("/audit")
def audit_log(action: str | None = None, actor: str | None = None, outcome: str | None = None,
              date_from: date | None = None, date_to: date | None = None, paged: bool = False,
              offset: int = 0, limit: int = 50,
              user: User = Depends(require("audit:view")), db: Session = Depends(get_db)):
    """Newest first. Dates are days in Pakistan time. With paged=true: {items, total, offset, limit} for the
    staff screen's pages; without it, the latest 500 rows (older clients and exports)."""
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action == action)
    if actor:
        q = q.where(AuditLog.actor_name.contains(actor))
    if outcome:
        q = q.where(AuditLog.outcome == outcome)
    if date_from:
        q = q.where(AuditLog.created_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=PKT))
    if date_to:
        q = q.where(AuditLog.created_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=PKT))

    def row(r):
        return {"id": r.id, "actor": r.actor_name, "role": r.actor_role, "action": r.action, "resource": r.resource,
                "outcome": r.outcome, "detail": r.detail, "at": r.created_at.isoformat(), "hash": r.hash[:12]}

    if not paged:
        return [row(r) for r in db.scalars(q.order_by(AuditLog.id.desc()).limit(500))]
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    limit = min(max(limit, 10), 200)
    offset = max(offset, 0)
    return {"items": [row(r) for r in db.scalars(q.order_by(AuditLog.id.desc()).offset(offset).limit(limit))],
            "total": total, "offset": offset, "limit": limit}


@router.get("/audit/actions")
def audit_actions(user: User = Depends(require("audit:view")), db: Session = Depends(get_db)):
    return sorted(set(db.scalars(select(AuditLog.action))))


@router.get("/audit/verify")
def audit_verify(user: User = Depends(require("audit:view")), db: Session = Depends(get_db)):
    return verify_chain(db)


# ---------- Users and roles (FR11.1, FR11.2) ----------

def user_row(u: User) -> dict:
    withdrawn = u.role == "student" and not student_has_access(u)
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "email": u.email,
            "department": u.department, "active": u.is_active and not withdrawn, "student_id": u.iqsf_student_id,
            "status": "Withdrawn (no portal access)" if withdrawn and u.is_active else
                      "Active" if u.is_active else "Disabled",
            "last_login": u.last_login_at.isoformat() if u.last_login_at else None}


@router.get("/users")
def users(user: User = Depends(require("users:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).order_by(User.role, User.id)).all()
    return {"users": [user_row(u) for u in rows], "roles": ROLES, "departments": DEPARTMENTS}


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=120)
    role: str = Field(pattern="^(staff|admin|student)$")
    department: str | None = None
    password: str = Field(min_length=8, max_length=100)


@router.post("/users")
def create_user(body: NewUser, user: User = Depends(require("users:create")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(409, "Username already exists")
    if body.role == "staff" and body.department not in DEPARTMENTS:
        raise HTTPException(400, "Choose a department for a staff member")
    u = User(username=body.username, full_name=body.full_name, email=body.email, role=body.role,
             department=body.department if body.role == "staff" else None, password_hash=hash_password(body.password),
             iqsf_student_id=body.username.upper() if body.role == "student" else None)
    db.add(u)
    db.commit()
    audit(db, user, "user_created", f"user:{u.username}", detail={"role": u.role, "department": u.department})
    return user_row(u)


class UpdateUser(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, pattern="^(staff|admin|student)$")
    department: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=100)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UpdateUser, user: User = Depends(require("users:update")),
                db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    changes = {}
    if body.role and body.role != u.role:
        if u.id == user.id:
            raise HTTPException(400, "You cannot change your own role")
        if (u.role == "student") != (body.role == "student"):
            raise HTTPException(400, "Students and staff accounts sign in differently; create a new account instead")
        changes["role"] = [u.role, body.role]
        u.role = body.role
        if body.role == "admin":
            u.department = None
    if body.department is not None and u.role == "staff" and body.department != u.department:
        if body.department not in DEPARTMENTS:
            raise HTTPException(400, "Unknown department")
        changes["department"] = [u.department, body.department]
        u.department = body.department
    if u.role == "staff" and not u.department:
        raise HTTPException(400, "A staff member needs a department")
    for f in ("full_name", "email"):
        v = getattr(body, f)
        if v is not None and v != getattr(u, f):
            changes[f] = [getattr(u, f), v]
            setattr(u, f, v)
    if body.password:
        u.password_hash = hash_password(body.password)
        changes["password"] = ["***", "reset"]
    db.commit()
    if changes:
        action = "role_changed" if "role" in changes else "department_changed" if "department" in changes else "user_updated"
        audit(db, user, action, f"user:{u.username}", detail={k: [str(a), str(b)] for k, (a, b) in changes.items()})
    return user_row(u)


@router.post("/users/{user_id}/toggle")
def toggle_user(user_id: int, user: User = Depends(require("users:update")), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == user.id:
        raise HTTPException(400, "You cannot disable your own account")
    u.is_active = not u.is_active
    db.commit()
    audit(db, user, "user_enabled" if u.is_active else "user_deactivated", f"user:{u.username}")
    return {"active": u.is_active}


@router.get("/users/{user_id}/effective")
def effective(user_id: int, user: User = Depends(require("users:view")), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    return sorted(permissions_for(db, u))


# ---------- Permission matrix (FR11.4) and department permissions (FR11.3) ----------

@router.get("/permissions")
def get_permissions(user: User = Depends(require("users:view")), db: Session = Depends(get_db)):
    return {"matrix": matrix(db), "resources": RESOURCES, "actions": ACTIONS, "roles": ROLES,
            "departments": department_access(db), "locked": sorted(ADMIN_LOCKED)}


class MatrixBody(BaseModel):
    role: str = Field(pattern="^(admin|staff)$")
    resource: str
    action: str
    allowed: bool


@router.put("/permissions")
def set_permission(body: MatrixBody, user: User = Depends(require("users:update")), db: Session = Depends(get_db)):
    if body.resource not in RESOURCES or body.action not in ACTIONS:
        raise HTTPException(400, "Unknown resource or action")
    key = f"{body.resource}:{body.action}"
    if body.role == "admin" and key in ADMIN_LOCKED and not body.allowed:
        raise HTTPException(400, "This right is locked for the System Administrator so nobody gets locked out")
    row = db.scalar(select(RolePermission).where(RolePermission.role == body.role, RolePermission.resource == body.resource,
                                                 RolePermission.action == body.action))
    if body.allowed and not row:
        db.add(RolePermission(role=body.role, resource=body.resource, action=body.action))
    elif not body.allowed and row:
        db.delete(row)
    else:
        return {"matrix": matrix(db)}
    db.commit()
    audit(db, user, "permission_granted" if body.allowed else "permission_revoked", f"role:{body.role}",
          detail={"right": key})
    return {"matrix": matrix(db)}


class DeptBody(BaseModel):
    department: str
    resources: list[str]


@router.put("/departments")
def set_department(body: DeptBody, user: User = Depends(require("users:update")), db: Session = Depends(get_db)):
    if body.department not in DEPARTMENTS:
        raise HTTPException(400, "Unknown department")
    res = sorted({r for r in body.resources if r in RESOURCES and r not in ("users", "audit", "settings")})
    before = department_access(db).get(body.department, [])
    db.execute(delete(DepartmentAccess).where(DepartmentAccess.department == body.department))
    db.add_all(DepartmentAccess(department=body.department, resource=r) for r in res)
    db.commit()
    audit(db, user, "department_permissions_changed", f"department:{body.department}",
          detail={"added": sorted(set(res) - set(before)), "removed": sorted(set(before) - set(res))})
    return department_access(db)


# ---------- System configuration (FR11.5) and monitoring alerts (FR11.6) ----------

@router.get("/settings")
def get_settings(user: User = Depends(require("settings:view")), db: Session = Depends(get_db)):
    return settings_store.all_settings(db)


class SettingBody(BaseModel):
    key: str
    value: str | float | bool | int


@router.put("/settings")
def put_setting(body: SettingBody, user: User = Depends(require("settings:update")), db: Session = Depends(get_db)):
    try:
        old, new = settings_store.put(db, body.key, body.value, user.username)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user, "setting_changed", f"setting:{body.key}", detail={"from": old, "to": new})
    return settings_store.all_settings(db)


@router.get("/alerts")
def get_alerts(user: User = Depends(require("settings:view")), db: Session = Depends(get_db)):
    return alerts_mod.compute(db)
