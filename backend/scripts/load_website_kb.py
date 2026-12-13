"""Load the IQSF website knowledge base (store "kb") from the six files in data/website/.

    python scripts/load_website_kb.py            # replace the website part of the knowledge base
    python scripts/load_website_kb.py --dry-run  # only report what would be loaded

The files were collected from iqsf.pk on 12 Dec 2026 (pages, courses, faqs, institute, blog, checks).
What is loaded, all marked "website, pending IQSF confirmation":
  - one fact sheet per course and per bundle: fee, instructors, free trial, page link, and any
    checkout price that differs from the page (so the assistant can warn instead of guessing)
  - a list of all courses
  - institute contact details and how to enrol
  - every FAQ as its own document
  - the full text of the website pages (home, about, programs, course and module pages)
  - blog posts, except posts that describe India's CA system (ICAI) rather than ICAP's
Staff-approved answers already in the knowledge base are kept. Courses in the database get the
website's current fee, instructors and conflict notes; nothing else in the database changes.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, func, select  # noqa: E402

from app.audit import audit  # noqa: E402
from app.config import DATA_DIR  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import Chunk, Course, Document  # noqa: E402
from app.retrieval import engine as rag  # noqa: E402

SRC = DATA_DIR / "website"
NOTE = "From the IQSF website (12 Dec 2026), pending IQSF confirmation"
INDIA = re.compile(r"\bICAI\b|Ind AS|CA Intermediate|CA Foundation|CA Final\b|\bIndia")
FULL_NAME = {"taha": "Sir Taha Popatia", "nasir": "Sir Nasir Vohra", "murtaza": "Sir Murtaza Quaid",
             "ibrahim": "Sir Muhammad Ibrahim", "ovais": "Sir Owais Kasmani", "owais": "Sir Owais Kasmani",
             "muzzammil": "Sir Muzzammil Munaf", "naeem": "Sir Naeem Ullah", "khalid": "Sir Khalid Fareed Abbasi",
             "talha": "Sir Talha Shahid"}


def load(name: str) -> dict:
    return json.loads((SRC / name).read_text(encoding="utf-8"))


def clean(md: str, keep_links: bool = False) -> str:
    """Markdown from the site -> plain text: links keep their words (and address if asked), buttons and images go."""
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md or "")
    md = re.sub(r"\[([^\]]*)\]\(([^)]*)\)", r"\1 (\2)" if keep_links else r"\1", md)
    lines = [ln.strip() for ln in md.splitlines()]
    lines = [ln for ln in lines if ln and ln.strip("#* ").lower() not in ("enroll now", "7 days free trial", "")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def instructors(raw: list[str], title: str) -> list[str]:
    text = " ".join(raw)
    if " by " in title.lower():
        text += " " + title.lower().split(" by ", 1)[1]
    names = []
    for part in re.split(r"/|,| and |&", text):
        key = next((k for k in FULL_NAME if k in part.lower()), None)
        if key and FULL_NAME[key] not in names:
            names.append(FULL_NAME[key])
    return names


def rs(text: str | None) -> int | None:
    m = re.search(r"Rs\.?\s*([\d,]+)", text or "")
    return int(m.group(1).replace(",", "")) if m else None


def build() -> tuple[list[tuple], dict, dict]:
    pages, courses, faqs = load("pages.json")["pages"], load("courses.json"), load("faqs.json")["faqs"]
    inst, blog, checks = load("institute.json"), load("blog.json")["posts"], load("checks.json")
    docs = []  # (title, content, url, note)

    def checkout_prices(url: str) -> list[str]:
        """Prices the 'Enroll Now' button really puts in the cart, when they differ from the page."""
        out = []
        for c in checks["conflicts"]:
            if c.get("page_a") == url and "fee differs" in c["issue"].lower():
                m = re.search(r"₨\s*([\d,]+)", c.get("says_b") or "")
                if m and f"Rs {m.group(1)}" not in out:
                    out.append(f"Rs {m.group(1)}")
        return out

    def warning(page_fee: str, prices: list[str], what: str) -> str:
        return (f"Fee warning: the page shows {page_fee}, but the website's checkout currently charges "
                f"{' or '.join(prices)} for this {what}. Give the page fee, mention the difference, and ask the person to "
                "confirm the current fee with IQSF on WhatsApp +92-348-2000007.")

    # One fact sheet per course (the site has several pages for some courses, one per instructor). Two different
    # courses under one code (CAF-06, CFAP-04 on the website) get a sheet each and are never merged.
    from app import kb_conflicts
    by_code: dict[str, list[dict]] = {}
    for c in courses["courses"]:
        key = (c["code"], kb_conflicts._title_key(kb_conflicts.course_title(c["name"])))
        by_code.setdefault(key, []).append(c)
    titles_per_code: dict[str, list[str]] = {}
    for (code, _), items in by_code.items():
        titles_per_code.setdefault(code, []).append(kb_conflicts.course_title(items[0]["name"]))
    course_rows = {}
    for (code, _), items in by_code.items():
        names = []
        for c in items:
            names += [n for n in instructors(c["instructors"], c["name"]) if n not in names]
        fees = sorted({c["fee"] for c in items if c["fee"]})
        prices = sorted({p for c in items for p in checkout_prices(c["url"])})
        lines = [f"{code} at IQ School of Finance (IQSF), {items[0]['stage']} stage of the CA (ICAP) qualification.",
                 f"Course pages: " + "; ".join(f"{c['name']} ({c['url']})" for c in items) + ".",
                 f"Instructors (teachers): {', '.join(names) or 'not stated'}.",
                 f"Fee shown on the course page: {' / '.join(fees) or 'not stated'}."]
        if items[0].get("free_trial"):
            lines.append("A 7 days free trial is offered: request it on https://iqsf.pk/free-trial/.")
        videos = [c["demo_video"] for c in items if c.get("demo_video")]
        if videos:
            lines.append("Demo lecture video: " + ", ".join(videos) + ".")
        lines.append("Duration, class timings, start dates and delivery mode are not published on the website.")
        own = kb_conflicts.course_title(items[0]["name"])
        others = [t for t in titles_per_code[code] if t != own]
        if others:
            lines.append(f"Note: the website also lists a different course under the same code {code}: "
                         + "; ".join(f"“{t}”" for t in others) + ". These are separate courses with different "
                         "teachers, so please say which one you mean. You can confirm the current course with IQSF "
                         "on WhatsApp +92-348-2000007.")
        warn = warning(" / ".join(fees), prices, "course") if prices and fees else None
        if warn:
            lines.append(warn)
        title = re.sub(r"\s+by\s+.*$", "", items[0]["name"], flags=re.I).strip()
        if not title.upper().startswith(code.split("-")[0]):  # e.g. 'Management Professional Competence (MSA-2)'
            title = f"{code} {re.sub(r'\s*\(.*?\)', '', title)}"
        if others:
            title = f"{code} {own}"
        docs.append((f"{title}: course fee, instructors and free trial", "\n".join(lines), items[0]["url"], NOTE))
        row = {"title": title, "instructors": names, "fee": rs(fees[0]) if fees else None, "url": items[0]["url"],
               "conflict": warn or (f"The website lists {len(others) + 1} different courses under {code}: "
                                    + " / ".join([own] + others) + ". Confirm with IQSF." if others else None)}
        course_rows[code if code not in course_rows else f"{code} ({own})"] = row

    bundle_rows = []
    for b in courses["bundles"]:
        prices = checkout_prices(b["url"])
        warn = warning(re.sub(r"^Discounted Fee:\s*", "", b["fee"]), prices, "bundle") if prices else None
        text = (f"{b['name']} at IQSF. Fee: {b['fee']}. Courses included: {', '.join(b['courses_included'])}. "
                f"Prerequisite: {b.get('prerequisite') or 'not stated'}. Page: {b['url']}.")
        if warn:
            text += " " + warn
        if any(c.get("page_a") == b["url"] and "does not exist" in c["issue"] for c in checks["conflicts"]):
            warn = "The module's Enroll Now button on the website is broken (it adds a product that does not exist)."
            text += (f" Note: {warn} To enrol in this module, contact IQSF on WhatsApp +92-348-2000007.")
        docs.append((f"{b['name']}: bundle fee and courses included", text, b["url"], NOTE))
        bundle_rows.append({"name": b["name"], "fee": b["fee"], "fee_pkr": rs(re.sub(r"\(.*?\)", "", b["fee"])),
                            "courses_included": b["courses_included"], "prerequisite": b.get("prerequisite"),
                            "source_url": b["url"], "conflict": warn})

    listing = "\n".join(f"- {r['title']}: taught by {', '.join(r['instructors'])} (page fee {'Rs {:,}'.format(r['fee']) if r['fee'] else 'not stated'})"
                        for code, r in course_rows.items())
    docs.append(("List of all CA courses and bundles offered by IQSF",
                 "IQSF teaches the CA qualification of ICAP (Institute of Chartered Accountants of Pakistan) in four "
                 "stages: PRC, CAF (Group A and B), CFAP and MSA. Courses on the website:\n" + listing
                 + "\nBundles (modules): " + "; ".join(f"{b['name']} ({b['fee']})" for b in bundle_rows)
                 + "\nACCA and ICMAP appear in the website menu but have no course pages.", "https://iqsf.pk/programs/", NOTE))

    contact = [f"{inst['name']}.", "Location: IQSF is located in Karachi. Address: " + " ".join(inst["address"]),
               "Phone and WhatsApp: " + ", ".join(inst["whatsapp"] or inst["phones"]),
               "Email: " + ", ".join(inst["emails"]), "Social media: " + ", ".join(inst["social_links"]),
               f"Student portal (IQSF Portal): {inst['student_portal_url']}",
               "How to enrol: " + " ".join(inst["how_to_enrol_steps"]),
               "Office hours, payment methods, refund policy and class timings are not published on the website."]
    docs.append(("IQSF contact details, address and how to enrol", "\n".join(contact), "https://iqsf.pk/contact-us/", NOTE))
    # The same enrolment steps on their own, so "how do I register / get admission / join CAF-01?" finds them
    enrol = ["How to enrol, register or get admission at IQSF for any course (for example CAF-01, PRC-01 or a "
             "module bundle). Steps described on the website:"] + [f"- {step}" for step in inst["how_to_enrol_steps"]]
    enrol.append("A student account on the website is created on the Student Registration page "
                 "(https://iqsf.pk/student-registration/); an existing account logs in at https://iqsf.pk/dashboard/.")
    docs.append(("How to enrol, register or get admission at IQSF", "\n".join(enrol), "https://iqsf.pk/faqs/", NOTE))

    # Some blog posts give a subject the wrong code (one calls Business Law "CAF-01"; the course pages say CAF-04).
    # The course pages win: "<wrong code> <subject name>" is rewritten with the subject's code from its course page.
    subjects = []
    for code, row in course_rows.items():
        core = re.sub(r"^(PRC|CAF|CFAP|MSA)-\d+\s*", "", row["title"]).split()
        if len(core) >= 2:
            subjects.append((code, re.compile(r"\b(?:PRC|CAF|CFAP|MSA)[- ]?0?\d{1,2}(?=\s+" + re.escape(" ".join(core[:2])) + r")", re.I)))
    fixed = []

    def fix_codes(text: str) -> str:
        for code, pat in subjects:
            new = pat.sub(code, text)
            if new != text:
                fixed.extend(m.group(0) + " -> " + code for m in pat.finditer(text) if m.group(0).upper() != code)
            text = new
        return text

    left_out = {b["url"] for b in blog if len(INDIA.findall(b["content"])) >= 5}
    for f in faqs:
        if f["url"] in left_out or INDIA.search(f["question"] + " " + f["answer"]):
            continue
        q, a = fix_codes(f["question"]), fix_codes(f["answer"])
        docs.append((f"FAQ: {q}", f"Question: {q}\nAnswer: {a}", f["url"], NOTE))

    skipped = []
    # course pages whose "What you will learn" text describes another subject (copied on the website)
    wrong_text = {(x["entries"][0].get("url") or "").rstrip("/") for x in kb_conflicts.detect() if x["kind"] == "page_text"}
    for p in pages:
        if p["type"] in ("blog", "faq"):  # blog posts come from blog.json, FAQs from faqs.json
            continue
        short = len(clean(p["content"]).split()) < 60
        text = clean(p["content"], keep_links=short)  # short pages (forms, login) keep their link addresses
        if p["url"].rstrip("/") in wrong_text:
            parts = re.split(r"(?im)^(#+\s*What you will learn.*)$", text)
            if len(parts) >= 3:
                rest = re.split(r"(?m)^#+ ", parts[2], maxsplit=1)
                text = (parts[0] + "(The website's \u201cWhat you will learn\u201d text on this page describes a "
                        "different subject, so it is left out until IQSF corrects the page.)\n"
                        + ("## " + rest[1] if len(rest) > 1 else ""))
                fixed.append(f"left out wrong page text: {p['title'].strip()}")
        if len(text.split()) < 8:
            continue
        if short:
            text = f"Page \u201c{p['title'].strip()}\u201d on the IQSF website ({p['url']}):\n{text}"
        docs.append((p["title"].strip(), text, p["url"], NOTE))
    for b in blog:
        if len(INDIA.findall(b["content"])) >= 5:
            skipped.append(b["title"])
            continue
        docs.append((f"IQSF blog ({b.get('date') or 'undated'}): {fix_codes(b['title'])}", fix_codes(clean(b["content"])), b["url"],
                     f"IQSF blog post, {b.get('date') or 'undated'}; general guidance, pending IQSF confirmation"))
    return docs, {"courses": course_rows, "bundles": bundle_rows}, {"skipped_blog": skipped,
                                                                     "fixed_codes": sorted(set(fixed))}


def main(dry: bool):
    docs, meta, info = build()
    words = sum(len(d[1].split()) for d in docs)
    print(f"{len(docs)} documents, {words:,} words; blog posts left out: {info['skipped_blog']}; course codes corrected: {info['fixed_codes']}")
    if dry:
        for t, c, u, _ in docs[:5]:
            print("---", t, "|", u, "\n", c[:400])
        return
    with SessionLocal() as db:
        old = db.scalars(select(Document.id).where(Document.store == "kb", Document.source_type == "website")).all()
        # Embeddings of text that has not changed are reused, so a reload only spends quota on what changed
        known = {c.text: (c.embedding, c.embed_model) for c in db.scalars(
            select(Chunk).where(Chunk.store == "kb", Chunk.embedding.is_not(None)))}
        db.execute(delete(Chunk).where(Chunk.document_id.in_(old)))
        db.execute(delete(Document).where(Document.id.in_(old)))
        for title, content, url, note in docs:
            rag.add_document(db, "kb", title[:250], content, "website", url, verified=False, verification_note=note[:300])
        db.flush()
        reused = 0
        for ch in db.scalars(select(Chunk).where(Chunk.store == "kb", Chunk.embedding.is_(None))):
            if ch.text in known:
                ch.embedding, ch.embed_model = known[ch.text]
                reused += 1
        for code, r in meta["courses"].items():
            c = db.get(Course, code)
            if c:
                c.instructors = r["instructors"] or c.instructors
                c.fee_pkr = r["fee"] or c.fee_pkr
                c.source_url = r["url"]
                c.has_conflict, c.conflict_note = bool(r["conflict"]), r["conflict"]
        db.commit()
        rag.invalidate("kb")
        audit(db, None, "kb_reloaded", "kb", detail={"removed": len(old), "added": len(docs), "words": words})
        todo = db.scalar(select(func.count(Chunk.id)).where(Chunk.store == "kb", Chunk.embedding.is_(None)))
        print(f"Replaced {len(old)} old website documents with {len(docs)}. Reused {reused} embeddings; "
              f"{todo} chunk(s) need new ones...")
        try:
            rag.ensure_embeddings(db, "kb", background=True)
            print("Embeddings ready.")
        except Exception as e:  # e.g. the free tier's daily embedding quota is used up
            db.rollback()
            print(f"Embeddings not computed now ({str(e)[:120]}). Keyword search works meanwhile; the missing "
                  "embeddings are added automatically on a later question once Gemini is available again.")
    # Keep the public bundles list (Partners page) in step with the website
    cpath = DATA_DIR / "courses.json"
    cdata = json.loads(cpath.read_text(encoding="utf-8"))
    stage_of = {"PRC": "PRC", "Group A": "CAF", "Group B": "CAF", "CFAP": "CFAP", "MSA": "MSA"}
    cdata["bundles"] = [{"stage": next((v for k, v in stage_of.items() if k in b["name"]), "CA"), "name": b["name"],
                         "fee_pkr": b["fee_pkr"], "prerequisite": b["prerequisite"], "source_url": b["source_url"]}
                        for b in meta["bundles"]]
    for c in cdata["courses"]:
        r = meta["courses"].get(c["code"])
        if r:
            c.update(fee_pkr=r["fee"] or c["fee_pkr"], instructors=r["instructors"] or c["instructors"],
                     source_url=r["url"], conflict=r["conflict"])
    cpath.write_text(json.dumps(cdata, ensure_ascii=False, indent=1), encoding="utf-8")
    print("data/courses.json updated.")


if __name__ == "__main__":
    main("--dry-run" in sys.argv)
