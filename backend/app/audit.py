"""Tamper-evident audit log (Module 7, FE-9).

Every row stores a SHA-256 hash of its own content plus the previous row's hash.
If someone edits or deletes a row directly in the database, verify_chain() finds the break.
"""
import hashlib
import json
import threading
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AuditLog, User, now

GENESIS = "0" * 64
_lock = threading.Lock()  # one writer at a time, so two requests can never chain onto the same row


def _row_hash(prev_hash: str, actor_id, action, resource, outcome, detail, created_at) -> str:
    raw = json.dumps(
        # Timestamp without timezone suffix: SQLite returns naive datetimes, PostgreSQL aware ones.
        [prev_hash, actor_id, action, resource, outcome, detail, created_at.strftime("%Y-%m-%dT%H:%M:%S")],
        sort_keys=True, default=str,
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def audit(db: Session, user: User | None, action: str, resource: str, outcome: str = "allowed",
          detail: dict | None = None, actor_name: str | None = None) -> None:
    detail = detail or {}
    resource = resource[:120]
    with _lock:
        _append(db, user, action, resource, outcome, detail, actor_name)


VIEW_DEDUP_SECONDS = 2


def _is_view(action: str) -> bool:
    return action.endswith("_viewed") or action.endswith("_view")


def _append(db: Session, user: User | None, action: str, resource: str, outcome: str, detail: dict,
            actor_name: str | None) -> None:
    last = db.scalar(select(AuditLog).order_by(AuditLog.id.desc()).limit(1))
    prev_hash = last.hash if last else GENESIS
    exact = now()
    created = exact.replace(microsecond=0)
    if _is_view(action) and outcome == "allowed" and user is not None:
        # The same person opening the same screen twice within 2 seconds (a double request) is one view.
        # New rows are simply not written; existing rows and the hash chain are untouched. Stored times are whole
        # seconds, so the window is measured from the exact time: at most 2 seconds, never more.
        since = exact - timedelta(seconds=VIEW_DEDUP_SECONDS)
        twin = db.scalar(select(AuditLog.id).where(AuditLog.actor_id == user.id, AuditLog.action == action,
                                                   AuditLog.resource == resource, AuditLog.outcome == outcome,
                                                   AuditLog.created_at > since).limit(1))
        if twin:
            return
    actor_id = user.id if user else None
    row = AuditLog(
        actor_id=actor_id,
        actor_name=(actor_name or (user.username if user else "system"))[:80],
        actor_role=user.role if user else "system",
        action=action, resource=resource, outcome=outcome, detail=detail,
        created_at=created, prev_hash=prev_hash,
        hash=_row_hash(prev_hash, actor_id, action, resource, outcome, detail, created),
    )
    db.add(row)
    db.commit()


def verify_chain(db: Session) -> dict:
    prev = GENESIS
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    for r in rows:
        created = r.created_at.replace(microsecond=0)
        expected = _row_hash(prev, r.actor_id, r.action, r.resource, r.outcome, r.detail, created)
        if r.prev_hash != prev or r.hash != expected:
            return {"valid": False, "broken_at_id": r.id, "checked": len(rows)}
        prev = r.hash
    return {"valid": True, "broken_at_id": None, "checked": len(rows)}
