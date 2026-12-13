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
from .models import Chunk, ConversationMessage, Document, Escalation, KnowledgeGap, User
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


def store_label(store: str) -> str:
    return "IQSF institutional information" if store == "kb" else f"{store} study notes"


def kb_passages(db: Session, store: str, question: str, k: int = 4) -> list[dict]:
    hits, _ = rag.search(db, store, question, k=k)
    out = []
    for h in hits:
        c = db.get(Chunk, h["chunk_id"])
        out.append({"kind": "knowledge_base", "store": store, "title": c.document.title if c else "Knowledge base",
                    "text": h["text"].split("\n", 1)[-1].strip()[:1200]})
    return out


def other_stores(db: Session, store: str, question: str) -> list[tuple[str, float]]:
    """Every other knowledge store, best match first: a question logged under the wrong course (an old routing bug)
    may be answered in another course's notes or in the institutional store."""
    stores = [s for s in db.scalars(select(Document.store).distinct()) if s and s != store]
    out = []
    for s in stores:
        _, conf = rag.search(db, s, question, k=3)
        out.append((s, conf))
    return sorted(out, key=lambda x: -x[1])


def suggest(db: Session, gaps: list[KnowledgeGap]) -> dict:
    questions = list(dict.fromkeys(g.question for g in gaps))[:10]
    store = gaps[0].store
    staff = staff_answers(db, gaps)
    kb = kb_passages(db, store, questions[0])
    _, own_conf = rag.search(db, store, questions[0], k=3)
    # other stores that match nearly as well (a weak or wrong entry in the own store must not hide them)
    elsewhere = [(s, c) for s, c in other_stores(db, store, questions[0])[:2] if c >= 0.6 and c > own_conf - 0.15]
    for s, _ in elsewhere:
        kb += kb_passages(db, s, questions[0], k=3)
    sources = staff + kb
    block = "\n\n".join(
        f"[{n}] {s['title']}" + (f" (from {store_label(s['store'])})" if s.get("store") else "")
        + (f"\nThe person asked: {s['question']}" if s.get("question") else "") + f"\n{s['text']}"
        for n, s in enumerate(sources, 1)) or "(no sources found)"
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
        "- off_topic: true if the questions are not about IQSF, its courses, fees, enrolment, or studying the CA "
        "qualification (for example a cover letter, a poem, the weather, other businesses). Then leave answer empty.\n"
        "- answered_in: if passages from ONE knowledge store already answer the questions fully, give that store's "
        "name exactly as written after 'from' (for example 'CAF-01 study notes'); otherwise null.\n"
        "- title: a short, clean title for this answer in good English (fix typos; no personal details), "
        "for example 'Prerequisites for CAF-08'.\n"
        'Return JSON {"answer": "...", "used": [source numbers], "missing": "...", "off_topic": false, '
        '"answered_in": null, "title": "..."}.\n\n'
        "QUESTIONS:\n" + "\n".join(f"- {q}" for q in questions) + f"\n\nSOURCES:\n{block}",
        temperature=0.1)
    used = {int(n) for n in out.get("used") or [] if str(n).isdigit()}
    answer = str(out.get("answer") or "").strip()
    off_topic = bool(out.get("off_topic"))
    labels = {store_label(s): s for s in [store] + [s for s, _ in elsewhere]}
    answered_in = labels.get(str(out.get("answered_in") or "").strip())
    result = {"answer": "" if off_topic else answer, "missing": "" if off_topic else str(out.get("missing") or "").strip(),
              "title": str(out.get("title") or "").strip()[:120] or None,
              "sources": [{**s, "n": n, "used": n in used} for n, s in enumerate(sources, 1)],
              "recommend": None, "answered_in": None, "store": store}
    if off_topic:
        result["recommend"] = "reject_off_topic"
        result["missing"] = ("This question is not about IQSF or the CA course, so it does not belong in the "
                             "knowledge base. Reject it as off-topic.")
    elif answered_in and answered_in != store:
        result["recommend"] = "close_answered"
        result["answered_in"] = answered_in
        result["missing"] = (f"Already answered in the {store_label(answered_in)}. The question was filed under "
                             f"{store_label(store)}; close it as answered instead of writing new content.")
    elif answered_in == store and own_conf >= 0.8:
        result["recommend"] = "close_answered"
        result["answered_in"] = store
        result["missing"] = (f"The {store_label(store)} already answer this (it was probably added after the question "
                             "was asked). Close it as answered instead of writing new content.")
    return result
