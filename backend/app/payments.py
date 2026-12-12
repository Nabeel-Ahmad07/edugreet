"""Fee ledger, payment states, refunds, adjustments and reconciliation with Neem (Module 9).

The ledger is the source of truth inside EduGreet. Neem is the payment gateway; its transaction records are
compared with the ledger by the reconciliation process, and every difference is listed for staff to review.
Until the real Neem API is connected, Neem's records come from the mock table `neem_transactions`.
"""
import secrets
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Invoice, LedgerEntry, NeemTransaction, Payment, ReconMismatch, Record, now

STATES = ["pending", "successful", "failed", "expired", "partially_paid", "refunded"]
PAID_STATES = {"successful", "partially_paid", "refunded"}


def new_txn_id(prefix: str = "NM") -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def invoice_summary(db: Session, inv: Invoice) -> dict:
    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.invoice_id == inv.id)).all()
    billed = sum(e.amount for e in entries if e.kind == "invoice")
    adjusted = sum(e.amount for e in entries if e.kind == "adjustment")
    paid = -sum(e.amount for e in entries if e.kind == "payment")
    refunded = sum(e.amount for e in entries if e.kind == "refund")
    balance = billed + adjusted - paid + refunded
    if balance <= 0:
        status = "paid"
    elif paid - refunded > 0:
        status = "partially_paid"
    elif inv.due_date < date.today().isoformat():
        status = "overdue"
    else:
        status = "unpaid"
    return {"billed": billed, "adjusted": adjusted, "paid": paid, "refunded": refunded, "balance": balance,
            "status": status}


def invoice_out(db: Session, inv: Invoice) -> dict:
    rec = db.get(Record, inv.record_id)
    return {"id": inv.id, "number": inv.number, "description": inv.description, "amount": inv.amount,
            "due_date": inv.due_date, "record_id": inv.record_id, "name": rec.name if rec else "?",
            "record_kind": rec.kind if rec else None, "created_at": inv.created_at.isoformat(),
            **invoice_summary(db, inv)}


def payment_out(db: Session, p: Payment) -> dict:
    inv = db.get(Invoice, p.invoice_id)
    rec = db.get(Record, inv.record_id) if inv else None
    return {"id": p.id, "invoice_id": p.invoice_id, "invoice_number": inv.number if inv else None,
            "name": rec.name if rec else "?", "amount": p.amount, "state": p.state, "method": p.method,
            "txn_id": p.neem_txn_id, "refunded_amount": p.refunded_amount,
            "refundable": p.amount - p.refunded_amount if p.state in PAID_STATES else 0,
            "created_at": p.created_at.isoformat(), "updated_at": p.updated_at.isoformat()}


def create_invoice(db: Session, record: Record, description: str, amount: int, due: str, actor: str, at=None,
                   number: str | None = None) -> Invoice:
    n = number or f"INV-{date.today():%y%m}-{secrets.token_hex(2).upper()}"
    inv = Invoice(number=n, record_id=record.id, description=description, amount=amount, due_date=due,
                  created_at=at or now())
    db.add(inv)
    db.flush()
    db.add(LedgerEntry(invoice_id=inv.id, kind="invoice", amount=amount, note=description, actor=actor,
                       created_at=at or now()))
    db.flush()
    return inv


def record_payment(db: Session, inv: Invoice, amount: int, outcome: str, method: str, at=None,
                   txn_id: str | None = None, neem_amount: int | None = None, neem_status: str | None = None,
                   in_neem: bool = True) -> Payment:
    """outcome: success | failed | pending | expired (what the gateway reported)."""
    at = at or now()
    txn = txn_id or new_txn_id()
    balance = invoice_summary(db, inv)["balance"]
    state = {"failed": "failed", "pending": "pending", "expired": "expired"}.get(outcome)
    if not state:
        state = "partially_paid" if amount < balance else "successful"
    p = Payment(invoice_id=inv.id, amount=amount, state=state, method=method, neem_txn_id=txn,
                created_at=at, updated_at=at)
    db.add(p)
    if state in PAID_STATES:
        db.add(LedgerEntry(invoice_id=inv.id, kind="payment", amount=-amount, reference=txn,
                           note=f"Payment via {method}", actor="Neem", created_at=at))
    if in_neem:
        db.add(NeemTransaction(txn_id=txn, kind="payment", invoice_number=inv.number,
                               amount=neem_amount if neem_amount is not None else amount,
                               status=neem_status or outcome, created_at=at))
    db.flush()
    return p


def refund(db: Session, p: Payment, amount: int, reason: str, actor: str) -> dict:
    if p.state not in PAID_STATES:
        raise ValueError("Only a successful or partly paid payment can be refunded")
    left = p.amount - p.refunded_amount
    if amount <= 0 or amount > left:
        raise ValueError(f"Refund must be between 1 and {left} PKR")
    inv = db.get(Invoice, p.invoice_id)
    rtxn = new_txn_id("NR")
    db.add(NeemTransaction(txn_id=rtxn, kind="refund", invoice_number=inv.number, amount=amount, status="success"))
    db.add(LedgerEntry(invoice_id=inv.id, kind="refund", amount=amount, reference=rtxn,
                       note=f"Refund of {p.neem_txn_id}: {reason}", actor=actor))
    p.refunded_amount += amount
    if p.refunded_amount >= p.amount:
        p.state = "refunded"
    p.updated_at = now()
    db.commit()
    return {"refund_txn": rtxn, "original_txn": p.neem_txn_id, "amount": amount, "state": p.state}


def adjust(db: Session, inv: Invoice, amount: int, reason: str, actor: str) -> LedgerEntry:
    if amount == 0:
        raise ValueError("Adjustment cannot be zero")
    if amount < 0 and -amount > invoice_summary(db, inv)["balance"] + 0:
        raise ValueError("A discount cannot be larger than the balance due")
    e = LedgerEntry(invoice_id=inv.id, kind="adjustment", amount=amount, note=reason, actor=actor)
    db.add(e)
    db.commit()
    return e


def reconcile(db: Session, tolerance: float = 0) -> dict:
    """Compares the ledger with Neem's transaction records and flags every mismatch once."""
    known = {(m.kind, m.txn_id) for m in db.scalars(select(ReconMismatch))}
    neem = {t.txn_id: t for t in db.scalars(select(NeemTransaction))}
    found = []

    def flag(kind, txn, inv_no, ledger_v, neem_v, detail):
        if (kind, txn) in known:
            return
        known.add((kind, txn))
        m = ReconMismatch(kind=kind, txn_id=txn, invoice_number=inv_no, ledger_value=ledger_v, neem_value=neem_v,
                          detail=detail)
        db.add(m)
        found.append(m)

    payments = db.scalars(select(Payment)).all()
    for p in payments:
        inv = db.get(Invoice, p.invoice_id)
        t = neem.get(p.neem_txn_id)
        if not t:
            flag("missing_in_neem", p.neem_txn_id, inv.number, f"{p.amount} PKR, {p.state}", None,
                 "The ledger has this payment but Neem has no matching transaction.")
            continue
        ledger_ok = p.state in PAID_STATES
        neem_ok = t.status == "success"
        if ledger_ok != neem_ok:
            flag("status", p.neem_txn_id, inv.number, p.state, t.status,
                 f"Ledger says {p.state.replace('_', ' ')} but Neem says {t.status}.")
        elif abs(t.amount - p.amount) > tolerance:
            flag("amount", p.neem_txn_id, inv.number, f"{p.amount} PKR", f"{t.amount} PKR",
                 f"Amounts differ by {abs(t.amount - p.amount):,} PKR.")
    ledger_refs = {p.neem_txn_id for p in payments} | {
        e.reference for e in db.scalars(select(LedgerEntry).where(LedgerEntry.kind == "refund"))}
    for t in neem.values():
        if t.txn_id not in ledger_refs:
            flag("missing_in_ledger", t.txn_id, t.invoice_number, None, f"{t.amount} PKR, {t.status}",
                 f"Neem has a {t.kind} the ledger does not show.")
    db.commit()
    return {"checked_payments": len(payments), "checked_neem": len(neem), "new_mismatches": len(found),
            "open_mismatches": len([m for m in db.scalars(select(ReconMismatch).where(ReconMismatch.status == "open"))])}
