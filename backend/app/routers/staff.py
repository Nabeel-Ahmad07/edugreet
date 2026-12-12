"""Staff portal API: analytics (M7), knowledge-gap review (M6), escalations and pending actions (M5),
IQSF sync, and the knowledge-base test console."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import llm, settings_store
from ..audit import audit
from ..conversations import add_message, conv_out
from ..database import get_db
from ..integrations import iqsf_client, whatsapp
from .. import kb_fixes, lifecycle
from ..models import (Conversation, ConversationMessage, Course, Document, Escalation, IntegrationLog,
                      Invoice, KnowledgeGap, Payment, QueryLog, ReconMismatch, Record, User, now)
from ..payments import invoice_summary
from ..records import FUNNEL, furthest_rank
from ..retrieval import engine as rag
from ..security import has, is_scoped, require

router = APIRouter(prefix="/api/staff", tags=["staff"])


def _naive(days: int) -> datetime:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(tzinfo=None)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@router.get("/overview")
def overview(user: User = Depends(require("analytics:view")), db: Session = Depends(get_db)):
    since = _naive(7)
    q7 = db.scalars(select(QueryLog).where(QueryLog.created_at >= since)).all()
    low = sum(1 for q in q7 if q.confidence < 0.4)
    return {
        "open_gaps": db.scalar(select(func.count()).where(KnowledgeGap.status.in_(["open", "proposed"]))),
        "open_escalations": db.scalar(select(func.count()).where(Escalation.status != "resolved")),
        "students": db.scalar(select(func.count()).where(User.role == "student")),
        "kb_documents": db.scalar(select(func.count()).where(Document.store == "kb")),
        "questions_7d": len(q7),
        "avg_confidence_7d": round(sum(q.confidence for q in q7) / len(q7), 2) if q7 else None,
        "unanswered_rate_7d": round(low / len(q7), 2) if q7 else None,
        "ai_mode": "online" if llm.online() else "offline",
    }


# ---------- Analytics (Module 7) ----------

@router.get("/analytics")
def analytics(days: int = 30, user: User = Depends(require("analytics:view")), db: Session = Depends(get_db)):
    days = max(7, min(days, 180))
    since = _naive(days)
    convs = db.scalars(select(Conversation).where(Conversation.started_at >= since)).all()
    portal = db.scalars(select(QueryLog).where(QueryLog.created_at >= since, QueryLog.channel == "portal")).all()

    # FR7.1 inquiry volume over time
    start = date.today() - timedelta(days=days - 1)
    series = {(start + timedelta(days=i)).isoformat(): {"whatsapp": 0, "voice": 0, "portal": 0} for i in range(days)}
    for c in convs:
        d = c.started_at.date().isoformat()
        if d in series:
            series[d][c.channel] = series[d].get(c.channel, 0) + 1
    for q in portal:
        d = q.created_at.date().isoformat()
        if d in series:
            series[d]["portal"] += 1
    volume = [{"date": d, **v, "total": sum(v.values())} for d, v in series.items()]

    # FR7.2 admission funnel (furthest stage each record has reached)
    reached = [0] * len(FUNNEL)
    lost_at = defaultdict(int)
    # Students synced from IQSF never inquired through EduGreet, so they are not part of the funnel
    for r in db.scalars(select(Record).where(Record.source != "iqsf")).all():
        rank = furthest_rank(db, r)
        for i in range(rank + 1):
            reached[i] += 1
        if r.stage in ("lost", "dropped", "not_eligible"):
            lost_at[r.stage] += 1
    funnel = []
    for i, name in enumerate(FUNNEL):
        prev = reached[i - 1] if i else reached[0]
        funnel.append({"stage": name, "count": reached[i],
                       "drop_off": round(1 - reached[i] / prev, 3) if i and prev else 0.0,
                       "of_total": round(reached[i] / reached[0], 3) if reached[0] else 0.0})

    # FR7.3 channel usage and FR7.4 response performance
    msgs = defaultdict(list)
    ids = [c.id for c in convs]
    if ids:
        for m in db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id.in_(ids))
                            .order_by(ConversationMessage.created_at)):
            msgs[m.conversation_id].append(m)
    channels = {}
    ai_times, staff_times = [], []
    for ch in ("whatsapp", "voice"):
        cs = [c for c in convs if c.channel == ch]
        escalated = [c for c in cs if any(m.sender == "system" and "Escalated" in m.text for m in msgs[c.id])]
        handled_by_ai = [c for c in cs if not any(m.sender == "staff" for m in msgs[c.id]) and c not in escalated]
        channels[ch] = {"conversations": len(cs), "messages": sum(len(msgs[c.id]) for c in cs),
                        "contacts": len({c.contact for c in cs}),
                        "minutes": round(sum(c.duration_sec or 0 for c in cs) / 60, 1) if ch == "voice" else None,
                        "escalated": len(escalated), "resolved_by_ai": len(handled_by_ai)}
        for c in cs:
            seq = msgs[c.id]
            for i, m in enumerate(seq):
                if m.sender != "user":
                    continue
                nxt = next((n for n in seq[i + 1:] if n.sender in ("ai", "staff")), None)
                if nxt and nxt.sender == "ai":
                    ai_times.append((nxt.created_at - m.created_at).total_seconds())
            esc = next((m for m in seq if m.sender == "system" and "Escalated" in m.text), None)
            st = next((m for m in seq if m.sender == "staff" and esc and m.created_at > esc.created_at), None)
            if esc and st:
                staff_times.append((st.created_at - esc.created_at).total_seconds())
    channels["portal"] = {"conversations": len({q.user_id for q in portal}), "messages": len(portal),
                          "contacts": len({q.user_id for q in portal}), "minutes": None, "escalated": 0,
                          "resolved_by_ai": len(portal)}
    logs = db.scalars(select(QueryLog).where(QueryLog.created_at >= since)).all()
    resolved = db.scalars(select(Escalation).where(Escalation.resolved_at.is_not(None),
                                                   Escalation.created_at >= since)).all()
    total_conv = len(convs)
    performance = {
        "ai_first_response_sec": round(sum(ai_times) / len(ai_times), 1) if ai_times else None,
        "staff_response_min": round(sum(staff_times) / len(staff_times) / 60, 1) if staff_times else None,
        "avg_confidence": round(sum(q.confidence for q in logs) / len(logs), 2) if logs else None,
        "answered_rate": round(sum(q.confidence >= 0.4 for q in logs) / len(logs), 2) if logs else None,
        "escalation_rate": round(sum(v["escalated"] for k, v in channels.items() if k != "portal") / total_conv, 2) if total_conv else None,
        "ai_resolution_rate": round(sum(v["resolved_by_ai"] for k, v in channels.items() if k != "portal") / total_conv, 2) if total_conv else None,
        "avg_resolution_hours": round(sum((_aware(e.resolved_at) - _aware(e.created_at)).total_seconds()
                                          for e in resolved) / len(resolved) / 3600, 1) if resolved else None,
        "open_escalations": db.scalar(select(func.count()).where(Escalation.status != "resolved")),
        "answers": len(logs),
    }
    return {"days": days, "volume": volume, "funnel": funnel, "lost": dict(lost_at), "channels": channels,
            "performance": performance, "total_inquiries": sum(v["total"] for v in volume)}


@router.get("/queries")
def queries(user: User = Depends(require("analytics:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(QueryLog).order_by(QueryLog.id.desc()).limit(50)).all()
    return [{"id": q.id, "channel": q.channel, "store": q.store, "question": q.question, "answer": q.answer,
             "confidence": q.confidence, "removed_claims": q.removed_claims,
             "at": q.created_at.isoformat()} for q in rows]


# ---------- Knowledge gaps (Module 6): report -> proposal -> approval ----------

def gap_out(db: Session, g: KnowledgeGap) -> dict:
    who = db.get(User, g.reviewed_by) if g.reviewed_by else None
    return {"id": g.id, "store": g.store, "question": g.question, "confidence": g.confidence, "channel": g.channel,
            "status": g.status, "answer": g.approved_answer, "by": who.username if who else None,
            "reviewed_at": g.reviewed_at.isoformat() if g.reviewed_at else None, "at": g.created_at.isoformat()}


@router.get("/gaps")
def gaps(status: str = "open", user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(KnowledgeGap).where(KnowledgeGap.status == status).order_by(KnowledgeGap.id.desc())).all()
    return {"items": [gap_out(db, g) for g in rows],
            "can_propose": has(db, user, "knowledge:update"), "can_approve": has(db, user, "knowledge:approve"),
            "counts": {s: db.scalar(select(func.count()).where(KnowledgeGap.status == s))
                       for s in ("open", "proposed", "approved", "rejected")}}


@router.get("/gaps/report")
def gap_report(user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    """Clusters of unresolved queries by meaning, with frequency and a representative query (FR6.1)."""
    rows = db.scalars(select(KnowledgeGap).where(KnowledgeGap.status.in_(["open", "proposed"]))
                      .order_by(KnowledgeGap.id)).all()
    if not rows:
        return {"clusters": [], "total": 0}
    try:
        vecs, model = llm.embed([g.question for g in rows], is_query=True)
    except Exception:  # rate limit: fall back to the local vectors so the report still loads
        vecs, model = [llm._local_embed(g.question) for g in rows], llm.LOCAL_EMBED_MODEL
    m = np.array(vecs, dtype=np.float32)
    threshold = 0.75 if model != llm.LOCAL_EMBED_MODEL else 0.35
    clusters: list[dict] = []
    for i, g in enumerate(rows):
        for c in clusters:
            if float(m[i] @ c["centroid"]) >= threshold:
                c["items"].append((g, m[i]))
                c["centroid"] = c["centroid"] + (m[i] - c["centroid"]) / len(c["items"])
                c["centroid"] /= np.linalg.norm(c["centroid"]) or 1
                break
        else:
            clusters.append({"centroid": m[i].copy(), "items": [(g, m[i])]})
    clusters.sort(key=lambda c: -len(c["items"]))
    out = []
    for c in clusters:
        rep = max(c["items"], key=lambda it: float(it[1] @ c["centroid"]))[0]  # closest to the theme's centre
        items = [g for g, _ in c["items"]]
        out.append({"size": len(items), "stores": sorted({g.store for g in items}),
                    "channels": sorted({g.channel for g in items}),
                    "representative": rep.question, "first_seen": min(g.created_at for g in items).isoformat(),
                    "last_seen": max(g.created_at for g in items).isoformat(),
                    "proposed": sum(g.status == "proposed" for g in items),
                    "questions": [gap_out(db, g) for g in items]})
    audit(db, user, "gap_report_viewed", "knowledge", detail={"clusters": len(out), "queries": len(rows)})
    return {"total": len(rows), "clusters": out}


class ProposeBody(BaseModel):
    gap_ids: list[int] = Field(min_length=1)
    answer: str = Field(min_length=5, max_length=4000)


@router.post("/gaps/propose")
def propose(body: ProposeBody, user: User = Depends(require("knowledge:update")), db: Session = Depends(get_db)):
    gs = [db.get(KnowledgeGap, i) for i in body.gap_ids]
    if not gs or any(g is None or g.status not in ("open", "proposed") for g in gs):
        raise HTTPException(404, "Only open questions can get a proposed update")
    for g in gs:
        g.status, g.approved_answer, g.reviewed_by, g.reviewed_at = "proposed", body.answer, user.id, now()
    db.commit()
    audit(db, user, "kb_update_proposed", "gaps:" + ",".join(map(str, body.gap_ids)), detail={"store": gs[0].store})
    return {"proposed": len(gs)}


class SuggestBody(BaseModel):
    gap_ids: list[int] = Field(min_length=1, max_length=50)


@router.post("/gaps/suggest")
def suggest_fix(body: SuggestBody, user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    """AI draft of a knowledge base answer for a group of gaps, from staff replies and the knowledge base."""
    if not (has(db, user, "knowledge:update") or has(db, user, "knowledge:approve")):
        raise HTTPException(403, "You cannot propose knowledge base updates")
    gs = [db.get(KnowledgeGap, i) for i in body.gap_ids]
    if any(g is None or g.status not in ("open", "proposed") for g in gs):
        raise HTTPException(404, "Open question not found")
    if len({g.store for g in gs}) > 1:
        raise HTTPException(400, "Suggest fixes for one knowledge store at a time")
    try:
        out = kb_fixes.suggest(db, gs)
    except llm.LLMUnavailable:
        raise HTTPException(503, "The AI is busy right now. Try again in a minute, or write the answer yourself.")
    audit(db, user, "kb_fix_suggested", "gaps:" + ",".join(map(str, body.gap_ids)),
          detail={"drafted": bool(out["answer"]), "staff_replies": sum(s["kind"] == "staff_reply" for s in out["sources"])})
    return out


class DecideBody(BaseModel):
    gap_ids: list[int] = Field(min_length=1)
    answer: str | None = Field(default=None, max_length=4000)


def _approve(db: Session, user: User, gs: list[KnowledgeGap], answer: str | None):
    text = (answer or gs[0].approved_answer or "").strip()
    if len(text) < 5:
        raise HTTPException(400, "Write the answer to add to the knowledge base")
    stores = {g.store for g in gs}
    if len(stores) > 1:
        raise HTTPException(400, "Approve questions from one knowledge store at a time")
    qs = "\n".join(f"Question: {g.question}" for g in gs)
    try:
        rag.add_document(db, gs[0].store, f"Staff-approved answer: {gs[0].question[:120]}", f"{qs}\nAnswer: {text}",
                         "staff_approved", None, verified=True, verification_note=f"Approved by {user.username}")
    except Exception as e:  # knowledge base stays unchanged if the update fails (REL-10)
        audit(db, user, "kb_update", "gaps", "failed", {"error": str(e)[:200]})
        raise HTTPException(500, "Knowledge base update failed; nothing was changed")
    for g in gs:
        g.status, g.approved_answer, g.reviewed_by, g.reviewed_at = "approved", text, user.id, now()
    db.commit()
    audit(db, user, "kb_update_approved", "gaps:" + ",".join(str(g.id) for g in gs), detail={"store": gs[0].store})


@router.post("/gaps/approve")
def approve_many(body: DecideBody, user: User = Depends(require("knowledge:approve")), db: Session = Depends(get_db)):
    gs = [db.get(KnowledgeGap, i) for i in body.gap_ids]
    if any(g is None or g.status not in ("open", "proposed") for g in gs):
        raise HTTPException(404, "Open or proposed question not found")
    _approve(db, user, gs, body.answer)
    return {"approved": len(gs)}


@router.post("/gaps/reject")
def reject_many(body: DecideBody, user: User = Depends(require("knowledge:approve")), db: Session = Depends(get_db)):
    gs = [db.get(KnowledgeGap, i) for i in body.gap_ids]
    if any(g is None or g.status not in ("open", "proposed") for g in gs):
        raise HTTPException(404, "Open or proposed question not found")
    for g in gs:
        g.status, g.reviewed_by, g.reviewed_at = "rejected", user.id, now()
    db.commit()
    audit(db, user, "kb_update_rejected", "gaps:" + ",".join(map(str, body.gap_ids)), detail={"note": body.answer})
    return {"rejected": len(gs)}


class ApproveBody(BaseModel):
    answer: str = Field(min_length=5, max_length=4000)


@router.post("/gaps/{gap_id}/approve")
def approve_gap(gap_id: int, body: ApproveBody, user: User = Depends(require("knowledge:approve")),
                db: Session = Depends(get_db)):
    g = db.get(KnowledgeGap, gap_id)
    if not g or g.status not in ("open", "proposed"):
        raise HTTPException(404, "Open gap not found")
    _approve(db, user, [g], body.answer)
    return {"ok": True}


@router.post("/gaps/{gap_id}/reject")
def reject_gap(gap_id: int, user: User = Depends(require("knowledge:approve")), db: Session = Depends(get_db)):
    return reject_many(DecideBody(gap_ids=[gap_id]), user, db)


# ---------- Escalations (Module 5) ----------

def _esc_conv(db: Session, e: Escalation) -> Conversation | None:
    cid = (e.context or {}).get("conversation_id")
    return db.get(Conversation, cid) if cid else None


def _esc_visible(db: Session, user: User, e: Escalation) -> bool:
    if not is_scoped(user):
        return True
    c = _esc_conv(db, e)
    return c is None or c.department == user.department


def esc_out(db: Session, e: Escalation, full: bool = True) -> dict:
    c = _esc_conv(db, e)
    who = db.get(User, e.resolved_by) if e.resolved_by else None
    return {"id": e.id, "channel": e.channel, "contact": e.contact, "reason": e.reason, "message": e.message,
            "context": e.context, "status": e.status, "staff_reply": e.staff_reply, "at": e.created_at.isoformat(),
            "resolved_by": who.username if who else None,
            "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None,
            "department": c.department if c else None,
            "conversation": conv_out(db, c, full=True) if c and full else None}


@router.get("/escalations")
def escalations(status: str = "open", user: User = Depends(require("escalations:view")),
                db: Session = Depends(get_db)):
    wanted = ["open", "in_progress"] if status == "open" else [status]
    rows = db.scalars(select(Escalation).where(Escalation.status.in_(wanted)).order_by(Escalation.id.desc())).all()
    return [esc_out(db, e) for e in rows if _esc_visible(db, user, e)]


def _open_esc(db: Session, user: User, esc_id: int) -> Escalation:
    e = db.get(Escalation, esc_id)
    if not e or e.status == "resolved":
        raise HTTPException(404, "Open escalation not found")
    if not _esc_visible(db, user, e):
        audit(db, user, "escalation_access", f"escalation:{esc_id}", "denied")
        raise HTTPException(403, "This escalation belongs to another department")
    return e


class ReplyBody(BaseModel):
    reply: str = Field(min_length=2, max_length=2000)


@router.post("/escalations/{esc_id}/reply")
def reply(esc_id: int, body: ReplyBody, user: User = Depends(require("escalations:update")),
          db: Session = Depends(get_db)):
    e = _open_esc(db, user, esc_id)
    c = _esc_conv(db, e)
    if c:
        add_message(db, c, "staff", body.reply, user.full_name)
        c.status = "staff"
    e.status, e.staff_reply = "in_progress", body.reply
    delivery = _deliver(db, e, c, body.reply, user)
    db.commit()
    audit(db, user, "escalation_replied", f"escalation:{esc_id}", detail={"channel": e.channel, "delivery": delivery})
    return {"ok": True, "delivered_via": e.channel, "delivery": delivery, "escalation": esc_out(db, e)}


def _deliver(db: Session, e: Escalation, c: Conversation | None, text: str, user: User) -> str | None:
    """Sends a staff reply to the person on WhatsApp (shown in the simulator until Meta is connected)."""
    if e.channel != "whatsapp":
        return None
    lifecycle.on_staff_reply(db, c.record_id if c else (e.context or {}).get("record_id"), user.full_name)
    return whatsapp.send(db, e.contact, text, simulated=bool(c.simulated) if c else True)["status"]


@router.post("/escalations/{esc_id}/takeover")
def takeover(esc_id: int, user: User = Depends(require("escalations:update")), db: Session = Depends(get_db)):
    e = _open_esc(db, user, esc_id)
    if e.channel != "voice":
        raise HTTPException(400, "Take-over is for voice calls. Reply to WhatsApp conversations instead.")
    c = _esc_conv(db, e)
    if c:
        add_message(db, c, "ai", f"Thank you for waiting. I am connecting you to {user.full_name} from IQSF now.")
        add_message(db, c, "system", f"{user.full_name} took over the call from the AI agent.")
        c.status = "staff"
    e.status = "in_progress"
    db.commit()
    audit(db, user, "call_taken_over", f"escalation:{esc_id}", detail={"contact": e.contact})
    return {"ok": True, "escalation": esc_out(db, e)}


class ResolveBody(BaseModel):
    reply: str | None = Field(default=None, max_length=2000)


@router.post("/escalations/{esc_id}/resolve")
def resolve(esc_id: int, body: ResolveBody, user: User = Depends(require("escalations:update")),
            db: Session = Depends(get_db)):
    e = _open_esc(db, user, esc_id)
    c = _esc_conv(db, e)
    delivery = None
    if body.reply and body.reply.strip():
        e.staff_reply = body.reply.strip()
        if c:
            add_message(db, c, "staff", body.reply.strip(), user.full_name)
        delivery = _deliver(db, e, c, body.reply.strip(), user)
    if not e.staff_reply and e.channel != "voice":
        raise HTTPException(400, "Reply to the user before resolving")
    if c:
        add_message(db, c, "system", f"Marked as resolved by {user.full_name}.")
        c.status = "closed"
    e.status, e.resolved_by, e.resolved_at = "resolved", user.id, now()
    db.commit()
    audit(db, user, "escalation_resolved", f"escalation:{esc_id}", detail={"channel": e.channel})
    return {"ok": True, "delivered_via": e.channel, "delivery": delivery}


# ---------- Pending actions (Module 5 FR5.2) ----------

@router.get("/pending-actions")
def pending_actions(user: User = Depends(require("escalations:view")), db: Session = Depends(get_db)):
    items = []

    def add(kind, priority, title, detail, link, at):
        items.append({"kind": kind, "priority": priority, "title": title, "detail": detail, "link": link,
                      "at": at.isoformat() if at else None})

    for e in db.scalars(select(Escalation).where(Escalation.status != "resolved")):
        if not _esc_visible(db, user, e):
            continue
        if e.status == "open":
            verb = "Take over the call from" if e.channel == "voice" else "Reply on WhatsApp to"
            add("escalation", "high", f"{verb} {e.contact}", e.reason, "/staff/escalations", e.created_at)
        else:
            add("escalation", "medium", f"Close the conversation with {e.contact}",
                "Replied or taken over, not yet marked resolved", "/staff/escalations", e.created_at)
    if has(db, user, "knowledge:approve"):
        n = db.scalar(select(func.count()).where(KnowledgeGap.status == "proposed"))
        if n:
            add("knowledge", "medium", f"Approve or reject {n} proposed knowledge update(s)",
                "The knowledge base changes only after approval", "/staff/gaps", None)
    if has(db, user, "knowledge:update"):
        n = db.scalar(select(func.count()).where(KnowledgeGap.status == "open"))
        if n:
            add("knowledge", "low", f"Review {n} unanswered question(s)", "Propose answers for the knowledge base",
                "/staff/gaps", None)
    if has(db, user, "payments:update"):
        for m in db.scalars(select(ReconMismatch).where(ReconMismatch.status == "open")):
            add("payment", "high", f"Check reconciliation mismatch {m.txn_id}", m.detail, "/staff/payments", m.created_at)
    if has(db, user, "payments:view"):
        for p in db.scalars(select(Payment).where(Payment.state == "pending")):
            add("payment", "medium", f"Follow up pending payment {p.neem_txn_id}", f"{p.amount:,} PKR not confirmed",
                "/staff/payments", p.created_at)
        for inv in db.scalars(select(Invoice)):
            s = invoice_summary(db, inv)
            if s["status"] == "overdue":
                add("payment", "low", f"Overdue invoice {inv.number}", f"{s['balance']:,} PKR due since {inv.due_date}",
                    "/staff/payments", None)
    if has(db, user, "records:update"):
        q = select(Record).where(Record.stage.in_(["new", "documents_pending", "applied"]))
        if is_scoped(user):
            q = q.where(Record.department == user.department)
        for r in db.scalars(q):
            what = {"new": "Contact new lead", "documents_pending": "Chase documents from",
                    "applied": "Decide eligibility for"}[r.stage]
            add("record", "medium" if r.stage != "new" else "high", f"{what} {r.name}", r.course_interest or "",
                f"/staff/records/{r.id}", r.updated_at)
        fail = db.scalar(select(IntegrationLog).where(IntegrationLog.operation == "students.sync")
                         .order_by(IntegrationLog.id.desc()).limit(1))
        if fail and fail.status == "failed":
            add("system", "high", "IQSF sync failed", "Run the sync again from Records", "/staff/records", fail.created_at)
    order = {"high": 0, "medium": 1, "low": 2}
    items.sort(key=lambda i: (order[i["priority"]], i["at"] or ""))
    return items


# ---------- Students and IQSF sync (Module 8) ----------

@router.get("/students")
def students(user: User = Depends(require("records:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.role == "student").order_by(User.username)).all()
    audit(db, user, "records_viewed", "students", detail={"count": len(rows)})
    return [{"id": s.id, "student_id": s.iqsf_student_id, "name": s.full_name, "active": s.is_active,
             "last_login": s.last_login_at.isoformat() if s.last_login_at else None,
             "enrollments": [{"course": e.course_code, "status": e.status,
                              "synced_at": e.synced_at.isoformat()} for e in s.enrollments]} for s in rows]


@router.post("/sync")
def sync(user: User = Depends(require("records:update")), db: Session = Depends(get_db)):
    result = iqsf_client.sync_all(db)
    audit(db, user, "iqsf_sync", "students", "allowed" if result["status"] == "success" else "failed", result)
    return result


@router.get("/integration-logs")
def integration_logs(user: User = Depends(require("records:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(IntegrationLog).order_by(IntegrationLog.id.desc()).limit(50)).all()
    return [{"id": r.id, "operation": r.operation, "status": r.status, "records": r.records, "detail": r.detail,
             "at": r.created_at.isoformat()} for r in rows]


# ---------- Knowledge base test console ----------

class KBAsk(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    store: str = "kb"


@router.post("/kb/ask")
def kb_ask(body: KBAsk, user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    if body.store != "kb" and not db.get(Course, body.store):
        raise HTTPException(404, "Unknown store")
    label = "IQSF institutional information" if body.store == "kb" else f"{body.store} study material"
    return rag.answer(db, body.store, body.question, channel="staff_console", user=user, store_label=label,
                      audience="student enquiry")


@router.get("/kb/documents")
def kb_documents(store: str = "kb", user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Document).where(Document.store == store).order_by(Document.id)).all()
    return [{"id": d.id, "title": d.title, "source_type": d.source_type, "source_url": d.source_url,
             "verified": d.verified, "note": d.verification_note} for d in rows]
