"""Payments and reconciliation API (Module 9): ledger, payment states, Neem mismatches, refunds, adjustments."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import payments as pay
from .. import settings_store
from ..audit import audit
from ..database import get_db
from ..models import Invoice, LedgerEntry, NeemTransaction, Payment, ReconMismatch, Record, SystemSetting, User, now
from ..security import has, require

router = APIRouter(prefix="/api/staff/payments", tags=["payments"])


def mismatch_out(m: ReconMismatch) -> dict:
    return {"id": m.id, "kind": m.kind, "txn_id": m.txn_id, "invoice_number": m.invoice_number,
            "ledger_value": m.ledger_value, "neem_value": m.neem_value, "detail": m.detail, "status": m.status,
            "resolution": m.resolution, "resolved_by": m.resolved_by, "created_at": m.created_at.isoformat(),
            "resolved_at": m.resolved_at.isoformat() if m.resolved_at else None}


def entry_out(db: Session, e: LedgerEntry) -> dict:
    inv = db.get(Invoice, e.invoice_id)
    rec = db.get(Record, inv.record_id) if inv else None
    return {"id": e.id, "invoice_id": e.invoice_id, "invoice_number": inv.number if inv else None,
            "name": rec.name if rec else "?", "kind": e.kind, "amount": e.amount, "reference": e.reference,
            "note": e.note, "actor": e.actor, "at": e.created_at.isoformat()}


@router.get("/summary")
def summary(user: User = Depends(require("payments:view")), db: Session = Depends(get_db)):
    invs = [pay.invoice_out(db, i) for i in db.scalars(select(Invoice))]
    pays = db.scalars(select(Payment)).all()
    billed = sum(i["billed"] + i["adjusted"] for i in invs)
    collected = sum(i["paid"] - i["refunded"] for i in invs)
    return {"billed": billed, "collected": collected, "outstanding": billed - collected,
            "by_state": {s: sum(p.state == s for p in pays) for s in pay.STATES},
            "open_mismatches": len(db.scalars(select(ReconMismatch.id).where(ReconMismatch.status == "open")).all()),
            "invoices": len(invs), "payments": len(pays),
            "neem": {"connected": False, "mode": "simulated",
                     "detail": "The Neem API is not connected yet: reconciliation compares the ledger with the "
                               "simulated Neem transaction table.",
                     "transactions": len(db.scalars(select(NeemTransaction.txn_id)).all()),
                     "last_reconciled": (db.get(SystemSetting, "neem_last_reconcile").value or {}).get("v")
                     if db.get(SystemSetting, "neem_last_reconcile") else None},
            "can_refund": has(db, user, "payments:approve"), "can_adjust": has(db, user, "payments:update"),
            "can_create": has(db, user, "payments:update")}


class NewInvoice(BaseModel):
    record_id: int
    description: str = Field(min_length=3, max_length=200)
    amount: int = Field(gt=0, le=5_000_000)
    due_date: date


@router.post("/invoices")
def new_invoice(body: NewInvoice, user: User = Depends(require("payments:update")), db: Session = Depends(get_db)):
    """Invoices are created in EduGreet by Accounts until IQSF's own fee system is connected."""
    rec = db.get(Record, body.record_id)
    if not rec:
        raise HTTPException(404, "Record not found")
    if rec.kind not in ("student", "applicant"):
        raise HTTPException(400, "Invoices are only for students and applicants, not for leads")
    if body.due_date < date.today():
        raise HTTPException(422, "The due date cannot be in the past")
    inv = pay.create_invoice(db, rec, " ".join(body.description.split()), body.amount, body.due_date.isoformat(),
                             user.username)
    db.commit()
    audit(db, user, "invoice_created", f"invoice:{inv.number}",
          detail={"record": rec.id, "amount": body.amount, "due": body.due_date.isoformat()})
    return pay.invoice_out(db, inv)


@router.get("/invoices")
def invoices(q: str | None = None, status: str | None = None, user: User = Depends(require("payments:view")),
             db: Session = Depends(get_db)):
    query = select(Invoice).join(Record, Record.id == Invoice.record_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Invoice.number.ilike(like), Record.name.ilike(like), Invoice.description.ilike(like)))
    rows = [pay.invoice_out(db, i) for i in db.scalars(query.order_by(Invoice.id.desc())).all()]
    return [r for r in rows if not status or r["status"] == status]


@router.get("/invoices/{invoice_id}")
def invoice_detail(invoice_id: int, user: User = Depends(require("payments:view")), db: Session = Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    audit(db, user, "invoice_viewed", f"invoice:{inv.number}")
    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.invoice_id == inv.id).order_by(LedgerEntry.created_at)).all()
    return {**pay.invoice_out(db, inv), "ledger": [entry_out(db, e) for e in entries],
            "payments": [pay.payment_out(db, p) for p in
                         db.scalars(select(Payment).where(Payment.invoice_id == inv.id).order_by(Payment.created_at))]}


@router.get("/list")
def payment_list(state: str | None = None, user: User = Depends(require("payments:view")), db: Session = Depends(get_db)):
    q = select(Payment).order_by(Payment.created_at.desc())
    if state:
        q = q.where(Payment.state == state)
    return [pay.payment_out(db, p) for p in db.scalars(q)]


@router.get("/ledger")
def ledger(kind: str | None = None, user: User = Depends(require("payments:view")), db: Session = Depends(get_db)):
    q = select(LedgerEntry).order_by(LedgerEntry.created_at.desc()).limit(300)
    if kind:
        q = q.where(LedgerEntry.kind == kind)
    return [entry_out(db, e) for e in db.scalars(q)]


@router.post("/reconcile")
def run_reconciliation(user: User = Depends(require("payments:update")), db: Session = Depends(get_db)):
    result = pay.reconcile(db, settings_store.get(db, "recon_tolerance_pkr"))
    row = db.get(SystemSetting, "neem_last_reconcile") or SystemSetting(key="neem_last_reconcile")
    row.value = {"v": now().isoformat()}
    db.merge(row)
    db.commit()
    audit(db, user, "reconciliation_run", "payments", detail=result)
    return result


@router.get("/mismatches")
def mismatches(status: str = "open", user: User = Depends(require("payments:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReconMismatch).where(ReconMismatch.status == status).order_by(ReconMismatch.id.desc()))
    return [mismatch_out(m) for m in rows]


class ResolveMismatch(BaseModel):
    note: str = Field(min_length=3, max_length=300)


@router.post("/mismatches/{mm_id}/resolve")
def resolve_mismatch(mm_id: int, body: ResolveMismatch, user: User = Depends(require("payments:update")),
                     db: Session = Depends(get_db)):
    m = db.get(ReconMismatch, mm_id)
    if not m or m.status != "open":
        raise HTTPException(404, "Open mismatch not found")
    m.status, m.resolution, m.resolved_by, m.resolved_at = "resolved", body.note, user.username, now()
    db.commit()
    audit(db, user, "mismatch_resolved", f"txn:{m.txn_id}", detail={"kind": m.kind, "note": body.note})
    return mismatch_out(m)


class RefundBody(BaseModel):
    amount: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=200)


@router.post("/{payment_id}/refund")
def refund(payment_id: int, body: RefundBody, user: User = Depends(require("payments:approve")),
           db: Session = Depends(get_db)):
    p = db.get(Payment, payment_id)
    if not p:
        raise HTTPException(404, "Payment not found")
    try:
        result = pay.refund(db, p, body.amount, body.reason, user.username)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user, "refund_processed", f"txn:{p.neem_txn_id}", detail={**result, "reason": body.reason})
    return {**result, "payment": pay.payment_out(db, p)}


class AdjustBody(BaseModel):
    amount: int = Field(description="Positive adds a charge, negative is a discount or waiver")
    reason: str = Field(min_length=3, max_length=200)


@router.post("/invoices/{invoice_id}/adjust")
def adjust(invoice_id: int, body: AdjustBody, user: User = Depends(require("payments:update")),
           db: Session = Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    try:
        pay.adjust(db, inv, body.amount, body.reason, user.username)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user, "fee_adjusted", f"invoice:{inv.number}", detail={"amount": body.amount, "reason": body.reason})
    return pay.invoice_out(db, inv)
