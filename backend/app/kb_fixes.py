"""AI-suggested fixes for knowledge gaps (Module 6).

For a group of questions the assistant could not answer, the AI drafts one answer for the knowledge base from:
  - what staff replied to those people in escalations (the escalation that logged the gap, and similar ones)
  - existing knowledge base passages on the topic
Staff edit the draft, then propose or approve it as before. The AI never changes the knowledge base itself.
"""
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import llm
from .models import Chunk, ConversationMessage, Escalation, KnowledgeGap, User
from .retrieval import engine as rag

MAX_STAFF = 6


def _staff_text(db: Session, e: Escalation) -> str:
    cid = (e.context or {}).get("conversation_id")
    msgs = []
    if cid:
        msgs = [m.text for m in db.scalars(select(ConversationMessage).where(
            ConversationMessage.conversation_id == cid, ConversationMessage.sender == "staff")
            .order_by(ConversationMessage.id))]
    return "\n".join(msgs) or (e.staff_reply or "")


def staff_answers(db: Session, gaps: list[KnowledgeGap]) -> list[dict]:
    """Staff replies to the escalations linked to these gaps, then to escalations that ask the same thing."""
    ids = {g.id for g in gaps}
    escs = db.scalars(select(Escalation).where(Escalation.staff_reply.is_not(None))
                      .order_by(Escalation.id.desc()).limit(300)).all()
    linked = [e for e in escs if (e.context or {}).get("gap_id") in ids]
    others = [e for e in escs if e not in linked and e.message]
    similar = []
    if others:
        texts = [g.question for g in gaps] + [e.message for e in others]
        try:
            vecs, model = llm.embed(texts, is_query=True)
        except Exception:  # rate limit: fall back to local vectors
            vecs, model = [llm._local_embed(t) for t in texts], llm.LOCAL_EMBED_MODEL
        m = np.array(vecs, dtype=np.float32)
        m /= np.linalg.norm(m, axis=1, keepdims=True) + 1e-9
        sims = (m[len(gaps):] @ m[:len(gaps)].T).max(axis=1)
        threshold = 0.78 if model != llm.LOCAL_EMBED_MODEL else 0.45
        similar = [others[i] for i in np.argsort(-sims) if sims[i] >= threshold]
    out = []
    for e in (linked + similar)[:MAX_STAFF]:
        text = _staff_text(db, e).strip()
        if not text:
            continue
        who = db.get(User, e.resolved_by) if e.resolved_by else None
        out.append({"kind": "staff_reply", "title": f"Staff reply to escalation #{e.id}",
                    "question": e.message, "text": text, "by": who.full_name if who else "IQSF staff",
                    "linked": e in linked, "at": e.created_at.isoformat()})
    return out


def kb_passages(db: Session, store: str, question: str, k: int = 4) -> list[dict]:
    hits, _ = rag.search(db, store, question, k=k)
    out = []
    for h in hits:
        c = db.get(Chunk, h["chunk_id"])
        out.append({"kind": "knowledge_base", "title": c.document.title if c else "Knowledge base",
                    "text": h["text"].split("\n", 1)[-1].strip()[:1200]})
    return out


def suggest(db: Session, gaps: list[KnowledgeGap]) -> dict:
    questions = list(dict.fromkeys(g.question for g in gaps))[:10]
    staff = staff_answers(db, gaps)
    kb = kb_passages(db, gaps[0].store, questions[0])
    sources = staff + kb
    if not sources:
        return {"answer": "", "missing": "There is nothing on this in the knowledge base or in staff replies yet.",
                "sources": []}
    block = "\n\n".join(
        f"[{n}] {s['title']}" + (f"\nThe person asked: {s['question']}" if s.get("question") else "") + f"\n{s['text']}"
        for n, s in enumerate(sources, 1))
    out = llm.generate_json(
        "You help IQ School of Finance (IQSF) staff fix a gap in the knowledge base of their AI assistant. "
        "People asked the QUESTIONS below and the assistant could not answer them with confidence. Draft ONE "
        "answer to add to the knowledge base that answers them.\n"
        "Rules:\n"
        "- Use only facts stated in the SOURCES. Staff replies are the most reliable source.\n"
        "- Never invent fees, dates, timings, names, phone numbers or policies.\n"
        "- Write it for anyone who asks: no greetings, no names, and nothing personal from a staff reply "
        "(such as one person's fee status). Ignore a staff reply that is only personal.\n"
        "- Plain sentences, under 120 words.\n"
        "- If the SOURCES do not answer the questions, return an empty answer and say in 'missing' exactly "
        "what information staff need to provide. If they answer only part, draft that part and say what is missing.\n"
        'Return JSON {"answer": "...", "used": [source numbers], "missing": "..."}.\n\n'
        "QUESTIONS:\n" + "\n".join(f"- {q}" for q in questions) + f"\n\nSOURCES:\n{block}",
        temperature=0.1)
    used = {int(n) for n in out.get("used") or [] if str(n).isdigit()}
    answer = str(out.get("answer") or "").strip()
    return {"answer": answer, "missing": str(out.get("missing") or "").strip(),
            "sources": [{**s, "n": n, "used": n in used} for n, s in enumerate(sources, 1)]}
