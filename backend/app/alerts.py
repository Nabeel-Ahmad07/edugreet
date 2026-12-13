"""Monitoring alerts for the System Administrator (Module 11 FR11.6): failures and suspicious activity.

Alerts are worked out live from the audit log, integration log, payments and queues, so they always reflect
the current state. Thresholds come from System Configuration.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .text import plural
from . import llm, settings_store
from .audit import verify_chain
from .models import AuditLog, Escalation, IntegrationLog, Payment, ReconMismatch


def _since(hours: int) -> datetime:
    # SQLite stores naive UTC; compare naive
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(tzinfo=None)


def compute(db: Session) -> list[dict]:
    out: list[dict] = []

    def add(severity, kind, title, detail):
        out.append({"severity": severity, "kind": kind, "title": title, "detail": detail})

    chain = verify_chain(db)
    if not chain["valid"]:
        add("critical", "suspicious", "Audit log integrity check failed",
            f"Entry #{chain['broken_at_id']} does not match its hash. Someone may have edited the log directly.")

    day = db.scalars(select(AuditLog).where(AuditLog.created_at >= _since(24))).all()
    failed = [r for r in day if r.action == "login_failed"]
    limit = settings_store.get(db, "failed_login_alert")
    per_name = Counter(r.resource for r in failed)
    for name, n in per_name.items():
        if n >= 3:
            add("warning", "suspicious", f"Repeated failed sign-ins for {name.split(':', 1)[-1]}",
                f"{n} failed attempts in the last 24 hours. Possible password guessing.")
    if len(failed) >= limit:
        add("warning", "suspicious", "Many failed sign-ins", f"{len(failed)} failed sign-ins in 24 hours (alert at {limit}).")

    denied = [r for r in day if r.outcome == "denied" and r.action != "login_failed"]
    dlimit = settings_store.get(db, "denied_access_alert")
    for name, n in Counter(r.actor_name for r in denied).items():
        if n >= 3:
            add("warning", "suspicious", f"{name} was refused access {n} times",
                "Repeated attempts to open data or actions outside their permissions in the last 24 hours.")
    if len(denied) >= dlimit:
        add("warning", "suspicious", "Many denied actions", f"{len(denied)} denied actions in 24 hours (alert at {dlimit}).")

    sync_fail = db.scalars(select(IntegrationLog).where(IntegrationLog.created_at >= _since(24),
                                                        IntegrationLog.status == "failed")).all()
    if sync_fail:
        add("critical" if len(sync_fail) > 2 else "warning", "failure", "IQSF integration failures",
            f"{plural(len(sync_fail), 'failed call')} to IQSF in 24 hours. Latest: {sync_fail[-1].detail or sync_fail[-1].operation}")

    if not llm.online():
        add("warning", "failure", "AI service offline", "Gemini is not available. Answers use offline fallbacks.")

    mm = db.scalars(select(ReconMismatch).where(ReconMismatch.status == "open")).all()
    if mm:
        add("warning", "failure", f"{len(mm)} payment reconciliation mismatch(es)",
            "The ledger and Neem disagree. Review them on the Payments screen.")

    fails = db.scalars(select(Payment).where(Payment.state == "failed", Payment.created_at >= _since(24 * 7))).all()
    if len(fails) >= 2:
        add("info", "failure", f"{len(fails)} failed payments this week", "Check whether the gateway is having problems.")

    stale = db.scalars(select(Escalation).where(Escalation.status != "resolved",
                                                Escalation.created_at <= _since(24))).all()
    if stale:
        add("info", "failure", f"{plural(len(stale), 'escalation')} waiting over 24 hours",
            "Users are waiting for a staff reply.")
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(out, key=lambda a: order[a["severity"]])
