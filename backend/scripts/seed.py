"""Create the database and load all starting data.

Usage (from the backend folder):  .venv/Scripts/python -m scripts.seed  [--reset]
--reset deletes the existing database first.

Test staff accounts created here (development only, change before any real use):
  admin  / Admin@12345   System Administrator
  staff1 / Staff@12345   Staff, Admissions department
  accounts1, academics1, support1 / Staff@12345   Staff in Accounts, Academics, Student Support
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.config import BASE_DIR, DATA_DIR, settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.material import load_course  # noqa: E402
from app.models import Course, User  # noqa: E402
from app.retrieval import engine as rag  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.audit import audit  # noqa: E402

PILOT = ["CAF-01", "CAF-08"]


def fmt_fee(v):
    return f"Rs {v:,}" if v else "not shown on the website"


def seed(reset: bool = False):
    if reset and not settings.database_url.startswith("sqlite"):
        Base.metadata.drop_all(engine)
    elif reset:
        db_file = BASE_DIR / "edugreet.db"
        engine.dispose()
        if db_file.exists():
            db_file.unlink()
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if db.scalar(select(User).limit(1)):
        print("Database already seeded. Use --reset to rebuild.")
        return

    # Users
    db.add_all([
        User(username="admin", full_name="System Administrator", role="admin",
             password_hash=hash_password("Admin@12345")),
        User(username="staff1", full_name="Admissions Officer", role="staff", department="Admissions",
             password_hash=hash_password("Staff@12345")),
    ])

    # Courses
    cdata = json.loads((DATA_DIR / "courses.json").read_text(encoding="utf-8"))
    for c in cdata["courses"]:
        db.add(Course(code=c["code"], name=c["name"], stage=c["stage"], group=c["group"], fee_pkr=c["fee_pkr"],
                      instructors=c["instructors"], source_url=c["source_url"], has_conflict=bool(c["conflict"]),
                      conflict_note=c["conflict"], has_material=c["code"] in PILOT))
    db.commit()

    # ---- Knowledge base store ("kb"): website data ----
    n_kb = 0
    for c in cdata["courses"]:
        group = f" {c['group']}" if c["group"] else ""
        content = (
            f"{c['code']} {c['name']} is a CA course in the {c['stage']}{group} stage at IQ School of Finance (IQSF). "
            f"Course fee on the IQSF website: {fmt_fee(c['fee_pkr'])}. "
            f"Instructors (teachers who teach this course): {', '.join(c['instructors'])}. "
            "A 7 days free trial is offered on course pages."
        )
        if c["conflict"]:
            content += f"\nWebsite inconsistency: {c['conflict']}"
        rag.add_document(db, "kb", f"{c['code']} {c['name']}: course details", content, "website",
                         c["source_url"], verified=False, verification_note="From IQSF website, pending IQSF confirmation")
        n_kb += 1

    by_stage: dict[str, list] = {}
    for c in cdata["courses"]:
        by_stage.setdefault(c["stage"], []).append(f"{c['code']} {c['name']} ({fmt_fee(c['fee_pkr'])})")
    listing = "\n".join(f"{stage}: " + "; ".join(items) for stage, items in by_stage.items())
    rag.add_document(db, "kb", "List of all CA courses offered by IQSF",
                     "IQSF offers 21 CA (ICAP) courses in four stages: PRC, CAF (Group A and B), CFAP and MSA. "
                     "ACCA and ICMAP appear in the menu but have no course content on the website.\n" + listing,
                     "website", "https://iqsf.pk/programs/", verified=False,
                     verification_note="From IQSF website, pending IQSF confirmation")
    for b in cdata["bundles"]:
        rag.add_document(db, "kb", f"{b['name']}: fee and prerequisite",
                         f"{b['name']} costs {fmt_fee(b['fee_pkr'])} on the IQSF website. Prerequisite: {b['prerequisite']}",
                         "website", b["source_url"], verified=False,
                         verification_note="From IQSF website, pending IQSF confirmation")
        n_kb += 1

    web = json.loads((DATA_DIR / "website_kb.json").read_text(encoding="utf-8"))
    for it in web["items"]:
        first = it["information"].split(". ")[0][:90]
        rag.add_document(db, "kb", f"{it['category']}: {first}", it["information"], "website", it["source"],
                         verified=False, verification_note=it["status"][:200])
        n_kb += 1
    for cf in web["conflicts"]:
        rag.add_document(db, "kb", f"Known website inconsistency: {cf['issue']}",
                         f"The IQSF website is inconsistent about this: {cf['website_says']}", "website",
                         "https://iqsf.pk/", verified=False, verification_note="Conflict, awaiting IQSF answer")
        n_kb += 1
    rag.add_document(db, "kb", "Information that is not published on the IQSF website",
                     "The following is not published on the IQSF website and must be confirmed with IQSF directly "
                     "(WhatsApp +92-348-2000007): " + "; ".join(web["not_located"]) + ".",
                     "website", "https://iqsf.pk/", verified=False, verification_note="Not located on website")

    # ---- Course stores: study notes and question bank ----
    n_topics = n_q = 0
    for code in PILOT:
        r = load_course(db, code)
        n_topics += r["topics"]
        n_q += r["questions"]
    db.commit()
    audit(db, None, "system_seeded", "database", detail={"kb_docs": n_kb, "topics": n_topics, "questions": n_q})
    print(f"Seeded: {len(cdata['courses'])} courses, {n_kb} KB documents, {n_topics} course topics, {n_q} questions.")

    # Access-control defaults and one test staff account per department
    from app.security import ensure_access_defaults

    ensure_access_defaults(db)
    for username, name, dept in [("accounts1", "Accounts Officer", "Accounts"),
                                 ("academics1", "Academic Coordinator", "Academics"),
                                 ("support1", "Student Support Officer", "Student Support")]:
        if not db.scalar(select(User).where(User.username == username)):
            db.add(User(username=username, full_name=name, role="staff", department=dept,
                        password_hash=hash_password("Staff@12345")))
    db.commit()

    # Pre-compute embeddings so the first question is fast
    for store in ["kb", *PILOT]:
        try:
            rag.ensure_embeddings(db, store, background=True)
            print(f"Embeddings ready for store '{store}'.")
        except Exception as e:
            print(f"Embeddings for '{store}' skipped ({e}). Keyword search still works.")
    db.close()


if __name__ == "__main__":
    seed(reset="--reset" in sys.argv)
