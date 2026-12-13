"""Shared retrieval engine used by the Knowledge Base (Module 4) and Exam Preparation (Module 5).

Pipeline for one question:
  1. Hybrid search: meaning search (embeddings) + keyword search (BM25), merged with
     Reciprocal Rank Fusion.                                         (M4 FE-3, M5 FE-3)
  2. Retrieval confidence from the best match.                       (M4 FE-4)
  3. Corrective step: if retrieval is weak, rewrite the query and search again. (M5 FE-4)
  4. Grounded answer from the retrieved sources only, with citations.
  5. Validation: each sentence is checked against the sources; unsupported
     sentences are removed.                                          (M5 FE-5)
  6. Low confidence -> logged as a knowledge gap for staff review.   (M4 FE-5)
"""
import re
import threading
from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..text import plural
from .. import llm
from ..config import settings
from ..models import Chunk, Document, KnowledgeGap, QueryLog, User

STOPWORDS = set(
    "a an the is are was were be been of to in on for and or with by at from as it its this that these those "
    "what which who whom how when where why do does did can could should would will shall may might i me my we "
    "our you your he she they them their there here about into than then so if not no yes please tell explain "
    "give list any some all also just under over per".split()
)
STOPWORDS |= {llm.stem(w) for w in STOPWORDS}  # tokens are stemmed, so stem the stopwords too


# ---------- Chunking ----------

def chunk_text(title: str, content: str, max_chars: int = 900) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=[-*•] )", content) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) + 1 > max_chars:
            chunks.append(cur)
            # carry the last sentence over for context
            last = re.split(r"(?<=[.!?])\s+", cur)[-1]
            cur = (last + " " + p) if len(last) < 200 else p
        else:
            cur = (cur + "\n" + p) if cur else p
    if cur:
        chunks.append(cur)
    return [f"{title}\n{c}" for c in chunks] or [title]


def add_document(db: Session, store: str, title: str, content: str, source_type: str,
                 source_url: str | None = None, verified: bool = False,
                 verification_note: str | None = None, topic_id: int | None = None) -> Document:
    doc = Document(store=store, title=title, content=content, source_type=source_type, source_url=source_url,
                   verified=verified, verification_note=verification_note, topic_id=topic_id)
    db.add(doc)
    db.flush()
    for text in chunk_text(title, content):
        db.add(Chunk(document_id=doc.id, store=store, topic_id=topic_id, text=text))
    db.commit()
    invalidate(store)
    return doc


# ---------- Index per store ----------

@dataclass
class StoreIndex:
    chunk_ids: list[int]
    texts: list[str]
    matrix: np.ndarray | None
    bm25: BM25Okapi | None
    model: str


_cache: dict[str, StoreIndex] = {}
_lock = threading.Lock()


def invalidate(store: str | None = None):
    with _lock:
        if store is None:
            _cache.clear()
        else:
            _cache.pop(store, None)


def ensure_embeddings(db: Session, store: str, background: bool = False) -> None:
    model = llm.embed_model_name()
    pending = db.scalars(
        select(Chunk).where(Chunk.store == store).where((Chunk.embedding.is_(None)) | (Chunk.embed_model != model))
    ).all()
    if not pending:
        return
    if not background and len(pending) > 40:
        # Large re-index during a live request would burn the free-tier quota; run the seed script instead.
        raise RuntimeError(f"{len(pending)} chunks in '{store}' need indexing; run scripts.seed")
    vectors, used = llm.embed([c.text for c in pending], background=background)
    for c, v in zip(pending, vectors):
        c.embedding, c.embed_model = v, used
    db.commit()
    invalidate(store)


def get_index(db: Session, store: str) -> StoreIndex:
    with _lock:
        if store in _cache and _cache[store].model == llm.embed_model_name():
            return _cache[store]
    try:
        ensure_embeddings(db, store)
    except Exception:
        pass  # embeddings unavailable: keyword search still works
    rows = db.scalars(select(Chunk).where(Chunk.store == store).order_by(Chunk.id)).all()
    model = llm.embed_model_name()
    texts = [r.text for r in rows]
    vecs = [r.embedding for r in rows if r.embedding is not None and r.embed_model == model]
    matrix = np.array(vecs, dtype=np.float32) if rows and len(vecs) == len(rows) else None
    def doc_tokens(x: str) -> list[str]:
        title, _, body = x.partition("\n")
        toks = [t for t in llm.tokenize(body) if t not in STOPWORDS]
        title_toks = [t for t in llm.tokenize(title) if t not in STOPWORDS]
        return (toks + title_toks * 3) or ["_"]  # title words count extra (field boosting)

    tokenized = [doc_tokens(x) for x in texts]
    idx = StoreIndex([r.id for r in rows], texts, matrix, BM25Okapi(tokenized) if rows else None, model)
    with _lock:
        _cache[store] = idx
    return idx


# ---------- Search ----------

def _content_words(q: str) -> list[str]:
    return [t for t in llm.tokenize(q) if t not in STOPWORDS]


def search(db: Session, store: str, query: str, k: int = 5) -> tuple[list[dict], float]:
    """Returns (hits, retrieval_confidence 0..1)."""
    idx = get_index(db, store)
    if not idx.chunk_ids:
        return [], 0.0
    n = len(idx.chunk_ids)
    words = _content_words(query)

    # keyword ranking
    kw = np.array(idx.bm25.get_scores(words or ["_"]), dtype=np.float32)
    kw_rank = np.argsort(-kw)

    # meaning ranking
    dense = np.zeros(n, dtype=np.float32)
    has_dense = False
    # Offline hashed vectors are too noisy to rank by; offline mode ranks by keywords only.
    if idx.matrix is not None and idx.model != llm.LOCAL_EMBED_MODEL:
        try:
            qv, model = llm.embed([query], is_query=True)
            if model == idx.model:
                dense = idx.matrix @ np.array(qv[0], dtype=np.float32)
                has_dense = True
        except Exception:
            pass
    dense_rank = np.argsort(-dense)

    # Reciprocal Rank Fusion
    fused = np.zeros(n, dtype=np.float32)
    for rank, i in enumerate(kw_rank):
        if kw[i] > 0:
            fused[i] += 1.0 / (60 + rank)
    if has_dense:
        for rank, i in enumerate(dense_rank):
            fused[i] += 1.0 / (60 + rank)
    order = [int(i) for i in np.argsort(-fused) if fused[i] > 0][:k]

    # Coverage weighted by word rarity (IDF). A query word that appears nowhere in the store
    # (for example "Brazil") gets the highest weight, so off-topic questions score low.
    idf = idx.bm25.idf
    max_idf = max(idf.values(), default=1.0) + 1.0
    qset = set(words)
    total_w = sum(idf.get(w, max_idf) for w in qset) or 1.0
    hits = []
    for i in order:
        text_words = set(llm.tokenize(idx.texts[i]))
        coverage = sum(idf.get(w, max_idf) for w in qset if w in text_words) / total_w if qset else 0.0
        hits.append({
            "chunk_id": idx.chunk_ids[i], "text": idx.texts[i],
            "dense": float(dense[i]), "keyword": float(kw[i]), "coverage": coverage,
        })
    if not hits:
        return [], 0.0

    # Retrieval confidence: best of (scaled meaning similarity, keyword coverage of the top hits)
    # The offline hashed embeddings are too crude to judge relevance, so offline confidence
    # relies on keyword coverage only (they are still used for ranking).
    if has_dense and idx.model != llm.LOCAL_EMBED_MODEL:
        lo, hi = 0.45, 0.80
        dense_conf = float(np.clip((max(h["dense"] for h in hits) - lo) / (hi - lo), 0, 1))
    else:
        dense_conf = 0.0
    cov_conf = max(h["coverage"] for h in hits[:3])
    return hits, round(max(dense_conf, cov_conf * 0.9), 3)


def _rewrite_query(question: str, store_label: str) -> str | None:
    try:
        out = llm.generate_json(
            f"Rewrite this student question as a short search query for {store_label} study material. "
            f"Expand abbreviations (for example IAS, IFRS, ISA, PPE, CVP) and add key technical terms. "
            f'Return JSON {{"query": "..."}}.\nQuestion: {question}'
        )
        q = str(out.get("query", "")).strip()
        return q or None
    except llm.LLMUnavailable:
        return None


# ---------- Answering ----------

def _sources_block(hits: list[dict], docs: dict[int, Document]) -> str:
    parts = []
    for n, h in enumerate(hits, 1):
        d = docs[h["chunk_id"]]
        parts.append(f"[{n}] {d.title}\n{h['text']}")
    return "\n\n".join(parts)


def _normalise_citations(text: str) -> str:
    """Turn "[1, 2]" or "[1,2,3]" into "[1][2][3]" so every citation renders as a source marker."""
    text = re.sub(r"[ 	]*\[(?:QUESTION|SOURCES?)\]", "", text, flags=re.I)  # prompt labels are not sources
    return re.sub(r"\[(\d+(?:\s*,\s*\d+)+)\]",
                  lambda m: "".join(f"[{n.strip()}]" for n in m.group(1).split(",")), text)


def _extractive_answer(question: str, hits: list[dict]) -> str:
    """Offline fallback: return the best-matching passage from the top source, trimmed at a sentence end."""
    body = hits[0]["text"].split("\n", 1)[-1].strip()
    if len(body) > 650:
        cut = body[:650]
        end = max(cut.rfind(". "), cut.rfind(".\n"))
        body = cut[: end + 1] if end > 200 else cut + "..."
    return f"From the IQSF material: {body} [1]"


def _plain(text: str) -> str:
    """Markdown to plain text, for the short source previews."""
    text = re.sub(r"^\s*\|?[\s|:-]+\|\s*$", "", text, flags=re.M)  # table divider rows
    text = re.sub(r"[ \t]*\|[ \t]*", " ", text).replace("**", "")
    return re.sub(r"\s+", " ", text).strip()


def _tidy(text: str) -> str:
    """Put inline bullets ("... [1]. - Next point") on their own lines."""
    lines = [x if x.lstrip().startswith("|") else re.sub(r"([.!?\]:])[ \t]+-[ \t]+(?=[A-Za-z*])", r"\1\n- ", x)
             for x in text.split("\n")]
    return "\n".join(lines).strip()


# How the Exam Assistant writes. Other channels (WhatsApp, staff console) keep the short default.
STYLES = {
    "standard": "Explain clearly and completely, but with no padding: usually 80 to 250 words, more only for long "
                "calculations.",
    "quick": "QUICK ANSWER mode: the direct answer first, under 60 words in total, at most 3 short bullets, no "
             "background. For a calculation give one line of working and the result.",
    "simple": "EXPLAIN SIMPLY mode: the student is a beginner. Everyday words, short sentences, under 200 words. "
              "Explain each technical word the first time. Include one everyday comparison that starts with "
              "'Think of it like', and one small example. Never use a table, even for comparisons.",
}

FORMAT = (
    "Write in Markdown. Put a blank line before every list and table.\n"
    "- Comparing things: one sentence giving the main difference, then a table (unless told not to use tables).\n"
    "- Journal entries: use a table with the columns Account | Dr (Rs.) | Cr (Rs.).\n"
    "- Statement formats: use a table.\n"
    "- Calculations: numbered steps, one per line, each with its working, then a last line '**Answer: ...**'.\n"
    "- Otherwise short paragraphs or bullets, with the key words in **bold**.\n"
    "No headings, no LaTeX, no HTML, no code blocks.\n"
)
SIMPLE_FORMAT = ("Write in Markdown: short paragraphs, or numbered steps for a calculation, with the key words in **bold**. "
                 "No tables (turn any table in the SOURCES into sentences), headings, LaTeX or HTML.\n")
NOT_COVERED = "NOT_IN_SOURCES"


def _units(answer: str) -> list[str]:
    """The parts of an answer that can be checked one by one: sentences and table rows (not table headings)."""
    out, lines = [], answer.splitlines()
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line or re.fullmatch(r"[|\s:-]+", line):
            continue
        if line.startswith("|"):
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if not re.fullmatch(r"\|[|\s:-]+", nxt):  # the row above the divider is the heading
                out.append(line)
            continue
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line)
        out += [s.strip() for s in re.split(
            r"(?<=[.!?])(?<!Rs\.)(?<!Re\.)(?<!e\.g\.)(?<!i\.e\.)(?<!No\.)\s+(?=[A-Z0-9*(])", line) if s.strip()]
    return out


def _recite(sentence: str, by: list[int]) -> str:
    """Point a sentence's citation markers at the sources that really support it."""
    marks = "".join(f"[{n}]" for n in by)
    cleaned = re.sub(r"(\[\d+\])+", "", sentence).rstrip()
    if not marks:
        return cleaned
    m = re.search(r"([.!?|]?)\s*$", cleaned)
    end = m.group(1) if m else ""
    body = cleaned[: len(cleaned) - len(end)] if end else cleaned
    return (body.rstrip() + " " + marks + end) if end != "|" else cleaned


def _validate(answer: str, sources: str, question: str, simple: bool = False) -> tuple[str, list[str]]:
    """Remove sentences that are not supported by the sources (M5 FE-5), and make each citation point at a source
    that really supports its sentence: a sentence cited to [1] but supported only by [3] is re-cited to [3]."""
    sentences = _units(answer)
    if len(sentences) <= 1 and len(answer) < 40:
        return answer, []
    try:
        out = llm.generate_json(
            "You are a strict fact checker. For each numbered sentence, decide if it is fully supported by the "
            "SOURCES. General connecting phrases are supported. A calculation is supported if it correctly "
            "applies a rule or method stated in the SOURCES to the numbers given in the QUESTION. A direct "
            "yes or no that follows logically from the SOURCES is supported. A label that only introduces the next "
            "line is supported. "
            + ("Plain-language rewording, everyday comparisons and small made-up examples are supported when they "
               "agree with the SOURCES. " if simple else "")
            + "Greetings and claims not found in the SOURCES are not supported. For each supported sentence, "
            "also list in \"by\" the numbers of the sources that actually contain its facts (empty for connecting "
            "phrases and the student's own arithmetic). Judge support from the source text, not from the citation "
            "marker written in the sentence. Return JSON "
            '{"results": [{"i": 1, "supported": true, "by": [2]}, ...]}.\n\n'
            f"QUESTION: {question}\n\nSOURCES:\n{sources}\n\nSENTENCES:\n"
            + "\n".join(f"{i}. {s}" for i, s in enumerate(sentences, 1)),
            temperature=0.0,
        )
        verdict = {int(r["i"]): bool(r["supported"]) for r in out.get("results", [])}
        support = {int(r["i"]): [int(n) for n in (r.get("by") or []) if str(n).isdigit()]
                   for r in out.get("results", []) if isinstance(r, dict)}
    except (llm.LLMUnavailable, KeyError, ValueError, TypeError, AttributeError):
        return answer, []
    removed = [s for i, s in enumerate(sentences, 1) if not verdict.get(i, True)]
    cleaned = answer
    for i, s in enumerate(sentences, 1):
        cited = [int(n) for n in re.findall(r"\[(\d+)\]", s)]
        by = support.get(i)
        if verdict.get(i, True) and cited and by and not set(cited) & set(by) and not s.startswith("|"):
            cleaned = cleaned.replace(s, _recite(s, by), 1)  # cited the wrong source
    # Remove unsupported sentences in place, so line breaks and bullet lists survive.
    for s in removed:
        cleaned = cleaned.replace(s, "", 1)
    cleaned = re.sub(r"^[ \t]*(?:[-*•]|\d+[.)])[ \t]*$", "", cleaned, flags=re.M)  # bullets left empty
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, removed


def _write_styled(audience: str, style: str, convo: str, sources: str, question: str, on_draft, hint) -> dict:
    """The Exam Assistant's writer: streams a Markdown answer in the chosen style."""
    def on_text(t: str):
        # hold back the first words until it is clear this is a real answer
        if on_draft and len(t) > len(NOT_COVERED) and not t.lstrip().startswith(NOT_COVERED[:6]):
            on_draft(_tidy(_normalise_citations(t)))

    text = llm.generate_stream(
        f"You are an expert {audience} tutor. Answer the QUESTION using ONLY the SOURCES. Start directly with the "
        "answer: no greeting, no introduction, no closing line, and do not mention the sources' names or quality. "
        "Simple English. Cite facts with the source number, like [1] or [1][2], at the end of the sentence, "
        "bullet or table row they support; do not cite your own arithmetic.\n"
        "For a calculation, apply the SOURCES' rules and worked examples to the student's own numbers.\n"
        f"{STYLES.get(style, STYLES['standard'])}\n{SIMPLE_FORMAT if style == 'simple' else FORMAT}"
        f"If the SOURCES do not contain what is needed to answer, reply with only {NOT_COVERED} and nothing else. "
        "Never guess.\n"
        + (f"About this student (use it only to pitch your explanation; do not mention it): {hint}\n" if hint else "")
        + f"\n{convo}SOURCES:\n{sources}\n\nQUESTION: {question}"
        + ("\n\nRemember: " + STYLES[style] if style in ("quick", "simple") else ""), on_text)
    covered = NOT_COVERED not in text
    return {"answerable": covered, "answer": text if covered else ""}


def answer(db: Session, store: str, question: str, *, channel: str, user: User | None,
           store_label: str, audience: str, on_step=None, history: str | None = None, style: str | None = None,
           on_draft=None, learner=None, extra_sources: list[tuple[str, str]] | None = None,
           log_gap: bool = True) -> dict:
    """Answer from one knowledge store. `on_step(key, label, status, detail)` reports live progress
    (the chat screen shows what the assistant is doing); `history` holds earlier turns of a chat.

    Exam Assistant extras: `style` is a key of STYLES; `on_draft(text)` receives the answer while it is written;
    `learner(topic_ids)` returns a hint about this student for the prompt; `extra_sources` are (title, text)
    passages such as the student's own marked answer. `log_gap=False` leaves gap logging to the caller (the Exam
    Assistant first checks the student's other courses, so a question asked in the wrong course is not a gap)."""
    def step(key, label, status, detail=None):
        if on_step:
            on_step(key, label, status, detail)

    step("search", f"Searching {store_label}", "running")
    hits, r_conf = search(db, store, question)
    step("search", f"Searched {store_label}", "done", f"{len(hits)} passages found · match {r_conf:.0%}")
    corrected_query = None
    if r_conf < settings.confidence_high and llm.online():
        step("rewrite", "Match is weak, rephrasing the search", "running")
        q2 = _rewrite_query(question, store_label)
        detail = "kept the original search"
        if q2 and q2.lower() != question.lower():
            hits2, conf2 = search(db, store, q2)
            if conf2 > r_conf:
                hits, r_conf, corrected_query = hits2, conf2, q2
                detail = f'searched again for "{q2}" · match {conf2:.0%}'
            else:
                detail = f'tried "{q2}", the original search was better'
        step("rewrite", "Rephrased the search", "done", detail)

    docs = {h["chunk_id"]: db.get(Chunk, h["chunk_id"]).document for h in hits}
    conflicts = []
    if store == "kb" and hits:
        from .. import kb_conflicts
        conflicts = kb_conflicts.for_question(db, question, [docs[h["chunk_id"]].title for h in hits])
        if conflicts:
            step("conflict", "The website disagrees with itself on this course", "done",
                 "; ".join(c["summary"] for c in conflicts if c["kind"] != "sections")[:200] or "sections per teacher")
            extra_sources = list(extra_sources or []) + [("Website conflict check", kb_conflicts.prompt_note(conflicts))]
    removed: list[str] = []
    answerable = bool(hits) and r_conf >= settings.confidence_low
    mode = "online" if llm.online() else "offline"
    text = ""

    if hits:
        sources = _sources_block(hits, docs)
        for n, (title, body) in enumerate(extra_sources or [], len(hits) + 1):
            sources += f"\n\n[{n}] {title}\n{body}"
        convo = (f"CONVERSATION SO FAR (context only; facts must still come from the SOURCES):\n{history}\n\n"
                 if history else "")
        try:
            step("write", "Writing the answer from the sources", "running")
            out = _write_styled(audience, style, convo, sources, question, on_draft,
                                learner([docs[h["chunk_id"]].topic_id for h in hits[:3]]) if learner else None
                                ) if style else llm.generate_json(
                f"You are an {audience} assistant. Start directly with the answer: no greeting, no introduction, "
                "do not mention your own name. Answer the QUESTION using ONLY the SOURCES. Cite each fact with its source number in its own "
                "brackets, like [1] or [1][2]. Be clear and concise (under 180 words), in simple English. Use "
                "short bullet points starting with '- ', each on its own line, when listing. Do not greet. Do not "
                "add notes about where the information comes from or whether it is verified; the system adds that. "
                "For calculation questions, apply the rules and worked examples in the SOURCES to the student's "
                "numbers and show the working step by step. If the SOURCES do not contain the rule needed, set "
                "answerable to false and do not guess.\n"
                'Return JSON {"answerable": true|false, "answer": "..."}.\n\n'
                f"{convo}SOURCES:\n{sources}\n\nQUESTION: {question}"
            )
            answerable = bool(out.get("answerable")) and bool(out.get("answer"))
            text = _tidy(_normalise_citations(str(out.get("answer", "")).strip()))
            step("write", "Wrote the answer", "done",
                 "from the sources" if answerable else "the sources do not cover this")
            if answerable and settings.answer_validation:
                step("check", "Checking each sentence against the sources", "running")
                validated, removed = _validate(text, sources, question, simple=style == "simple")
                if not validated.strip():
                    answerable = False
                text = validated or text
                step("check", "Checked the answer", "done",
                     f"removed {plural(len(removed), 'unsupported sentence')}" if removed else "every sentence is supported")
        except llm.LLMUnavailable:
            mode = "offline"
            step("write", "AI unavailable, quoting the best passage", "done", "offline mode")
            text = _extractive_answer(question, hits)
            answerable = answerable and bool(text)

    # Final confidence
    if mode == "online":
        kept_ratio = 1.0
        if removed:
            total = len(removed) + max(1, len(re.split(r"(?<=[.!?])\s+", text)))
            kept_ratio = 1 - len(removed) / total
        confidence = 0.5 * r_conf + 0.5 * (kept_ratio if answerable else 0.0)
    else:
        confidence = r_conf if answerable else min(r_conf, settings.confidence_low - 0.01)
    if any(c["kind"] in ("title", "fee") for c in conflicts):
        confidence = min(confidence, 0.6)  # the sources disagree: never a high-confidence answer
    confidence = round(float(confidence), 3)
    level = "high" if confidence >= settings.confidence_high else "medium" if confidence >= settings.confidence_low else "low"

    if not answerable or level == "low":
        text = ("I could not find a reliable answer to this in the IQSF material I have. "
                "Your question has been recorded so IQSF staff can review it and add the answer.")
        level = "low"

    cited_nums = {int(n) for n in re.findall(r"\[(\d+)\]", text)}
    source_list = []
    for n, h in enumerate(hits, 1):
        d = docs[h["chunk_id"]]
        source_list.append({
            "n": n, "title": d.title, "url": d.source_url, "verified": d.verified,
            "source_type": d.source_type, "cited": n in cited_nums, "topic_id": d.topic_id,
            "snippet": _plain(h["text"].split("\n", 1)[-1])[:280],
        })
    for n, (title, body) in enumerate(extra_sources or [], len(hits) + 1):
        if n in cited_nums:
            source_list.append({"n": n, "title": title, "url": None, "verified": False,
                                "source_type": "conflict_check" if title == "Website conflict check" else "own_work",
                                "cited": True, "topic_id": None, "snippet": _plain(body)[:280]})
    cited_unverified = {s["source_type"] for s in source_list if s["cited"] and not s["verified"]}
    if level != "low" and "website" in cited_unverified:
        text += "\n\nNote: part of this comes from the IQSF website and has not yet been confirmed by IQSF."
    elif level != "low" and cited_unverified & {"sample_note", "study_note"}:
        text += "\n\nNote: based on EduGreet study notes, not yet checked by IQSF."

    db.add(QueryLog(user_id=user.id if user else None, channel=channel, store=store, question=question,
                    answer=text, confidence=confidence, sources=[s["title"] for s in source_list],
                    removed_claims=removed))
    gap_id = None
    if level == "low" and log_gap:
        gap = KnowledgeGap(store=store, question=question, confidence=confidence, channel=channel)
        db.add(gap)
        db.flush()
        gap_id = gap.id
    db.commit()

    return {
        "answer": text, "confidence": confidence, "level": level, "sources": source_list if level != "low" else [],
        "removed_claims": removed, "corrected_query": corrected_query, "mode": mode, "gap_id": gap_id,
        "retrieval_confidence": r_conf,
        "conflicts": [c["summary"] for c in conflicts if c["kind"] != "sections"],
    }
