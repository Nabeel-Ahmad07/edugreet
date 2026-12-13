"""Knowledge Base browser (Module 6): see everything the assistants answer from, and manage staff answers.

Three stores: "kb" (website data + staff-approved answers, used by WhatsApp and the website assistant) and one per
course ("CAF-01", "CAF-08": study notes, used by the Exam Assistant).

Only staff-approved entries can be added, edited or removed here. Website data and study notes come from files
(backend/data/website, backend/data/course_material) and their loaders; an edit here would be lost on the next
reload, so those entries are read-only. Every change is written to the audit log and takes effect at once.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..database import get_db
from ..models import Chunk, Course, Document, User, now
from .. import kb_conflicts
from ..retrieval import engine as rag
from ..timefmt import pk
import re
from ..security import has, require

router = APIRouter(prefix="/api/staff/kb", tags=["knowledge"])

SOURCE_LABEL = {"website": "Website", "staff_approved": "Staff-approved", "study_note": "Study note",
                "sample_note": "Sample note"}
FROM_FILES = {"website": "the website data files (backend/data/website), loaded by scripts/load_website_kb.py",
              "study_note": "the study material files (backend/data/course_material), loaded by scripts/load_material.py",
              "sample_note": "the pilot notes (backend/data/pilot)"}


def _stores(db: Session) -> list[dict]:
    counts = dict(db.execute(select(Document.store, func.count(Document.id)).group_by(Document.store)).all())
    out = [{"value": "kb", "label": "Institutional (WhatsApp and website)", "count": counts.get("kb", 0)}]
    out += [{"value": s, "label": f"{s} study material (Exam Assistant)", "count": n}
            for s, n in sorted(counts.items()) if s != "kb"]
    return out


def _embedded(db: Session, ids: list[int]) -> dict[int, tuple[int, int]]:
    if not ids:
        return {}
    rows = db.execute(select(Chunk.document_id, func.count(Chunk.id), func.count(Chunk.embedding))
                      .where(Chunk.document_id.in_(ids)).group_by(Chunk.document_id)).all()
    return {d: (n, e) for d, n, e in rows}


def plain(text: str) -> str:
    """Markdown to plain text for list previews: no #, **, table pipes or [1] markers."""
    t = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    t = re.sub(r"\*\*|__|`", "", t)
    t = re.sub(r"\[(\d+)\]", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)  # [text](link) -> text
    t = re.sub(r"^\s*\|?[\s|:-]+\|?\s*$", " ", t, flags=re.M)  # table dividers
    return t.replace("|", " · ")


def doc_out(d: Document, chunks: tuple[int, int] = (0, 0), full: bool = False) -> dict:
    n, e = chunks
    out = {"id": d.id, "store": d.store, "title": d.title, "source_type": d.source_type,
           "source_label": ("Staff-added answer" if d.source_type == "staff_approved" and d.store != "kb" else SOURCE_LABEL.get(d.source_type, d.source_type)), "source_url": d.source_url,
           "verified": d.verified, "note": d.verification_note, "created_at": d.created_at.isoformat(),
           "words": len(d.content.split()), "chunks": n, "embedded": e,
           "editable": d.source_type == "staff_approved"}
    if full:
        out["content"] = d.content
        out["managed_by"] = None if out["editable"] else FROM_FILES.get(d.source_type)
    else:
        body = d.content.split("\nAnswer:", 1)[-1] if d.source_type == "staff_approved" else d.content
        out["preview"] = " ".join(plain(body).split())[:220]
    return out


@router.get("/library")
def library(store: str = "kb", source: str | None = None, q: str | None = None, offset: int = 0, limit: int = 50,
            user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    query = select(Document).where(Document.store == store)
    if source:
        query = query.where(Document.source_type == source)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Document.title.ilike(like), Document.content.ilike(like)))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    # Staff-approved answers first (the ones people manage), then newest first
    rows = db.scalars(query.order_by((Document.source_type == "staff_approved").desc(), Document.id.desc())
                      .offset(max(offset, 0)).limit(min(max(limit, 1), 200))).all()
    emb = _embedded(db, [d.id for d in rows])
    sources = dict(db.execute(select(Document.source_type, func.count(Document.id)).where(Document.store == store)
                              .group_by(Document.source_type)).all())
    return {"stores": _stores(db), "store": store, "total": total,
            "sources": [{"value": k, "label": SOURCE_LABEL.get(k, k), "count": v} for k, v in sorted(sources.items())],
            "can_edit": has(db, user, "knowledge:approve"),
            "items": [doc_out(d, emb.get(d.id, (0, 0))) for d in rows]}


def _doc(db: Session, doc_id: int) -> Document:
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Entry not found")
    return d


@router.get("/library/{doc_id}")
def entry(doc_id: int, user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    return doc_out(d, _embedded(db, [d.id]).get(d.id, (0, 0)), full=True)


def _rechunk(db: Session, d: Document) -> None:
    """Replaces an entry's search pieces and tries to embed them at once (keyword search works meanwhile)."""
    for c in db.scalars(select(Chunk).where(Chunk.document_id == d.id)):
        db.delete(c)
    db.flush()
    for text in rag.chunk_text(d.title, d.content):
        db.add(Chunk(document_id=d.id, store=d.store, topic_id=d.topic_id, text=text))
    db.commit()
    rag.invalidate(d.store)
    try:
        rag.ensure_embeddings(db, d.store)
    except Exception:  # noqa: BLE001  embedding added automatically on a later question
        db.rollback()


class EntryBody(BaseModel):
    store: str = "kb"
    question: str = Field(min_length=5, max_length=300)
    answer: str = Field(min_length=5, max_length=4000)
    title: str | None = Field(default=None, max_length=150)  # defaults to the question


def _heading(title: str | None, question: str) -> str:
    return " ".join((title or question).split())[:120].rstrip("?. ")


def _check_store(db: Session, store: str) -> None:
    if store != "kb" and not db.get(Course, store):
        raise HTTPException(404, "Unknown knowledge store")


@router.post("/library")
def add_entry(body: EntryBody, user: User = Depends(require("knowledge:approve")), db: Session = Depends(get_db)):
    _check_store(db, body.store)
    q = body.question.strip()
    d = rag.add_document(db, body.store, f"Staff-approved answer: {_heading(body.title, q)}",
                         f"Question: {q}\nAnswer: {body.answer.strip()}",
                         "staff_approved", None, verified=True, verification_note=f"Added by {user.username}")
    try:
        rag.ensure_embeddings(db, body.store)
    except Exception:  # noqa: BLE001
        db.rollback()
    audit(db, user, "kb_entry_added", f"document:{d.id}", detail={"store": body.store, "question": q[:120]})
    return doc_out(d, _embedded(db, [d.id]).get(d.id, (0, 0)), full=True)


class EditBody(BaseModel):
    question: str = Field(min_length=5, max_length=300)
    answer: str = Field(min_length=5, max_length=4000)
    title: str | None = Field(default=None, max_length=150)


def _editable(d: Document) -> None:
    if d.source_type != "staff_approved":
        raise HTTPException(400, f"This entry comes from {FROM_FILES.get(d.source_type, 'a data file')}. Change it "
                                 "there and reload, so the change is not lost on the next reload.")


@router.get("/library/{doc_id}/parts")
def parts(doc_id: int, user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    """A staff-approved entry split back into its question(s) and answer, for the edit form."""
    d = _doc(db, doc_id)
    head, _, answer = d.content.partition("\nAnswer:")
    questions = [ln.removeprefix("Question:").strip() for ln in head.splitlines() if ln.strip()]
    return {"question": questions[0] if questions else d.title, "answer": answer.strip() or d.content,
            "title": d.title.removeprefix("Staff-approved answer:").strip()}


@router.patch("/library/{doc_id}")
def edit_entry(doc_id: int, body: EditBody, user: User = Depends(require("knowledge:approve")),
               db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    _editable(d)
    old = d.content
    q = body.question.strip()
    head, _, _ = d.content.partition("\nAnswer:")
    others = [ln for ln in head.splitlines()[1:] if ln.startswith("Question:")]  # other questions grouped with it
    d.title = f"Staff-approved answer: {_heading(body.title, q)}"
    d.content = "\n".join([f"Question: {q}", *others, f"Answer: {body.answer.strip()}"])
    d.verified, d.verification_note = True, f"Edited by {user.username} on {pk(now())}"
    _rechunk(db, d)
    audit(db, user, "kb_entry_edited", f"document:{d.id}",
          detail={"store": d.store, "before": old[:300], "after": d.content[:300]})
    return doc_out(d, _embedded(db, [d.id]).get(d.id, (0, 0)), full=True)


@router.delete("/library/{doc_id}")
def remove_entry(doc_id: int, user: User = Depends(require("knowledge:approve")), db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    _editable(d)
    store, title, content = d.store, d.title, d.content
    for c in db.scalars(select(Chunk).where(Chunk.document_id == d.id)):
        db.delete(c)
    db.delete(d)
    db.commit()
    rag.invalidate(store)
    # The removed text is kept in the audit log, so a removal can be undone by adding it again
    audit(db, user, "kb_entry_removed", f"document:{doc_id}", detail={"store": store, "title": title,
                                                                         "content": content[:1500]})
    return {"removed": doc_id}


# ---------- Possible conflicts in the website data (QA item 1) ----------

@router.get("/conflicts")
def conflicts(user: User = Depends(require("knowledge:view")), db: Session = Depends(get_db)):
    """Course codes with different titles, fees or teachers on the website, and page text that does not match its
    course. Read only: resolving one records the decision; it never edits the knowledge base."""
    rows = kb_conflicts.with_status(db)
    return {"items": rows, "open": sum(r["status"] == "open" for r in rows),
            "can_edit": has(db, user, "knowledge:approve")}


class ConflictBody(BaseModel):
    key: str = Field(min_length=3, max_length=200)
    status: str
    note: str | None = Field(default=None, max_length=1000)


@router.post("/conflicts")
def review_conflict(body: ConflictBody, user: User = Depends(require("knowledge:approve")), db: Session = Depends(get_db)):
    if body.status == "resolved" and not (body.note or "").strip():
        raise HTTPException(400, "Write what IQSF confirmed, so the next person knows")
    try:
        value = kb_conflicts.set_status(db, body.key, body.status, body.note, user.username)
    except KeyError:
        raise HTTPException(404, "Conflict not found")
    except ValueError:
        raise HTTPException(400, "Status must be open, resolved or ignored")
    audit(db, user, "kb_conflict_reviewed", f"conflict:{body.key}"[:100], detail=value)
    return value
