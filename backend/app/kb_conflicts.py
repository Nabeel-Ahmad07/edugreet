"""Possible conflicts in the website knowledge base (QA item 1).

The IQSF website has several course pages under one code. Some are the same course taught by different teachers
(sections, e.g. CAF-01 by Sir Murtaza and by Sir Taha). Others are different courses that share a code
(CAF-06 "Corporate Reporting" and "CAF-6 Managerial and Financial Analysis"), or pages that disagree on the fee.
The knowledge base summary sheets merged these, so the assistant answered "CAF-06 is taught by Sir Murtaza and
Sir Taha" at high confidence.

This module:
- detects the conflicts from the website course data (data/website/courses.json), read only;
- lets staff mark one resolved or ignored, with a note (stored as a system_settings row "kbconflict:<key>");
- tells the answer engine about open conflicts for the course codes in a question, so it names each course with
  its own teacher, says IQSF will confirm, and does not answer at high confidence.
Nothing here changes knowledge base content.
"""
import hashlib
import json
import re
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import BASE_DIR
from .models import SystemSetting, now

COURSES_FILE = BASE_DIR / "data" / "website" / "courses.json"
CODE = re.compile(r"\b(PRC|CAF|CFAP|MSA)[\s-]?0?(\d{1,2})\b", re.I)
_STOP = {"and", "of", "the", "for", "by", "sir", "in", "a", "to", "new"}


def norm_code(prefix: str, num: str) -> str:
    return f"{prefix.upper()}-{int(num):02d}"


def codes_in(text: str) -> list[str]:
    out = []
    for m in CODE.finditer(text or ""):
        c = norm_code(m.group(1), m.group(2))
        if c not in out:
            out.append(c)
    return out


def course_title(name: str) -> str:
    """'CAF-6 Managerial and Financial Analysis by Sir Taha Popatia' -> 'Managerial and Financial Analysis'."""
    t = re.sub(r"\s+by\s+.*$", "", name, flags=re.I)
    t = re.sub(r"\((?:PRC|CAF|CFAP|MSA)[\s-]?\d+\)", "", t, flags=re.I)
    t = CODE.sub("", t)
    return re.sub(r"^[\s:–-]+|[\s:–-]+$", "", re.sub(r"\s+", " ", t)).strip()


def _title_key(title: str) -> str:
    return " ".join(w for w in re.findall(r"[a-z]+", title.lower()) if w not in _STOP)


def teachers(raw: list[str]) -> list[str]:
    out = []
    for r in raw or []:
        for part in re.split(r"[/,&]| and ", r):
            p = re.sub(r"^\s*(sir|miss|ms\.?|mr\.?)\s+", "", part.strip(), flags=re.I).strip()
            if p:
                p = "Sir " + p
                if not any(p.split()[1].lower() == o.split()[1].lower() for o in out):
                    out.append(p)
    return out


@lru_cache(maxsize=1)
def _pages() -> list[dict]:
    if not COURSES_FILE.exists():
        return []
    data = json.loads(COURSES_FILE.read_text(encoding="utf8"))
    rows = []
    for c in data.get("courses", []):
        codes = codes_in(c.get("code") or "") or codes_in(c.get("name") or "")
        if not codes:
            continue
        title = course_title(c["name"])
        rows.append({"code": codes[0], "title": title, "key": _title_key(title), "teachers": teachers(c.get("instructors")),
                     "fee": (c.get("fee") or "").strip() or None, "url": c.get("url"), "page_name": c["name"],
                     "description": c.get("description") or ""})
    return rows


def detect() -> list[dict]:
    """Every possible conflict in the website course data, most serious first."""
    by_code: dict[str, list[dict]] = {}
    for p in _pages():
        by_code.setdefault(p["code"], []).append(p)
    out = []
    for code, pages in sorted(by_code.items()):
        entries = [{k: p[k] for k in ("title", "teachers", "fee", "url", "page_name")} for p in pages]
        titles = {}
        for p in pages:
            titles.setdefault(p["key"], p["title"])
        if len(titles) > 1:
            out.append({"key": f"{code}:title", "code": code, "kind": "title", "severity": "high",
                        "summary": f"{code} has {len(titles)} different course titles on the website: "
                                   + " / ".join(f"“{t}”" for t in titles.values()) + ". They may be different courses.",
                        "entries": entries})
        fees = sorted({p["fee"] for p in pages if p["fee"]})
        if len(fees) > 1:
            out.append({"key": f"{code}:fee", "code": code, "kind": "fee", "severity": "high",
                        "summary": f"{code} pages show different fees: {' / '.join(fees)}.", "entries": entries})
        if len(titles) == 1 and len(pages) > 1:
            names = [", ".join(p["teachers"]) or "teacher not stated" for p in pages]
            out.append({"key": f"{code}:sections", "code": code, "kind": "sections", "severity": "low",
                        "summary": f"{code} has {len(pages)} course pages for the same course, one per teacher "
                                   f"({'; '.join(names)}). The summary sheet lists them together.",
                        "entries": entries})
        for p in pages:  # page text that does not mention the course's own subject
            words = [w for w in p["key"].split() if len(w) > 3]
            body = re.split(r"#+\s*What you will learn", p["description"], flags=re.I)
            desc = re.split(r"\n#+ ", body[1])[0].lower()[:800] if len(body) > 1 else ""
            if words and desc and not any(w[:6] in desc for w in words):
                excerpt = " ".join(re.sub(r"[#*]+", " ", desc).split())[:90]
                out.append({"key": f"{code}:text:{p['url']}", "code": code, "kind": "page_text", "severity": "medium",
                            "summary": f"The page for {code} “{p['title']}” has text that does not mention its "
                                       f"subject (“What you will learn” starts: “{excerpt}…”). It may be copied "
                                       "from another course.", "entries": [entries[pages.index(p)]]})
    rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(out, key=lambda c: (rank[c["severity"]], c["code"]))


def _review_key(key: str) -> str:
    """Settings keys hold at most 60 characters: long conflict keys (page URLs) are shortened with a hash."""
    full = f"kbconflict:{key}"
    return full if len(full) <= 60 else f"kbconflict:{key[:30]}~{hashlib.sha1(key.encode()).hexdigest()[:12]}"


def reviews(db: Session) -> dict[str, dict]:
    rows = db.scalars(select(SystemSetting).where(SystemSetting.key.like("kbconflict:%"))).all()
    return {r.key: r.value for r in rows}


def with_status(db: Session) -> list[dict]:
    rev = reviews(db)
    out = []
    for c in detect():
        r = rev.get(_review_key(c["key"])) or {}
        out.append({**c, "status": r.get("status", "open"), "note": r.get("note"), "reviewed_by": r.get("by"),
                    "reviewed_at": r.get("at")})
    return out


def set_status(db: Session, key: str, status: str, note: str | None, by: str) -> dict:
    if status not in ("open", "resolved", "ignored"):
        raise ValueError("status")
    if not any(c["key"] == key for c in detect()):
        raise KeyError(key)
    row = db.get(SystemSetting, _review_key(key))
    value = {"status": status, "note": (note or "").strip() or None, "by": by, "at": now().isoformat()}
    if row:
        row.value = value
    else:
        db.add(SystemSetting(key=_review_key(key), value=value))
    db.commit()
    return value


def for_question(db: Session, question: str, hit_titles: list[str] | None = None) -> list[dict]:
    """Open title or fee conflicts for the course codes a question is about (named in it, or in the titles of
    the top passages found for it)."""
    codes = codes_in(question)
    if not codes and hit_titles:
        for t in hit_titles[:2]:
            codes += [c for c in codes_in(t) if c not in codes]
    if not codes:
        return []
    rev = reviews(db)
    return [c for c in detect() if c["code"] in codes and c["kind"] in ("title", "fee", "sections")
            and (rev.get(_review_key(c["key"])) or {}).get("status", "open") == "open"]


def prompt_note(conflicts: list[dict]) -> str:
    """Instructions for the answer writer: list the website's entries separately, never merged."""
    lines = []
    for code in dict.fromkeys(c["code"] for c in conflicts):
        pages = next(c["entries"] for c in conflicts if c["code"] == code)
        kinds = {c["kind"] for c in conflicts if c["code"] == code}
        listing = "; ".join(f"“{e['title']}” taught by {', '.join(e['teachers']) or 'teacher not stated'}"
                            f" (page fee {e['fee'] or 'not stated'})" for e in pages)
        if "title" in kinds:
            lines.append(f"- The IQSF website lists DIFFERENT courses under the same code {code}: {listing}. Do not merge "
                         "them or combine their teachers. Name each course with its own teacher, and say IQSF will "
                         "confirm which one is current.")
        elif "fee" in kinds:
            lines.append(f"- The IQSF website pages for {code} show different fees ({listing}). Give each page's fee "
                         "and say IQSF will confirm the current fee.")
        else:
            lines.append(f"- {code} is one course with separate sections per teacher: {listing}. If asked who teaches "
                         "it, say each section has its own teacher.")
    return "WEBSITE CONFLICTS YOU MUST RESPECT:\n" + "\n".join(lines)
