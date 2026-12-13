"""EduGreet backend.

Run (from the backend folder):  .venv/Scripts/uvicorn app.main:app --reload --port 8000
"""
import logging
import threading
import time

from fastapi import FastAPI
from sqlalchemy import select
from fastapi.middleware.cors import CORSMiddleware

from . import llm
from .config import settings
from .database import Base, SessionLocal, engine, upgrade_schema
from .models import Course, User
from .routers import admin, auth, channels, conversations, exams, knowledge, payments, public, records, reports, staff, student

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

Base.metadata.create_all(engine)
upgrade_schema()
log = logging.getLogger("edugreet")


def _startup_data():
    from .security import ensure_access_defaults

    with SessionLocal() as db:
        ensure_access_defaults(db)
        from .models import ChapterTest, SystemSetting

        if db.get(SystemSetting, "mock_flagged_need_accept") is None and db.scalar(
                select(ChapterTest.id).where(ChapterTest.flagged.is_(True)).limit(1)):
            # Existing flagged attempts keep counting as before until the administrator turns the rule on.
            db.add(SystemSetting(key="mock_flagged_need_accept", value={"v": False}))
            db.commit()
            log.info("Flagged-attempt rule left off for existing data (turn it on in Settings)")
        if settings.load_demo_data and db.scalar(select(Course.code).limit(1)) and db.scalar(select(User).where(User.username == "staff1")):
            from . import demo_data

            if demo_data.ensure_demo(db):
                log.info("Demo data for the staff portal loaded")
        from . import questions as qbank

        for code in db.scalars(select(Course.code).where(Course.has_material.is_(True))):
            changed = qbank.tag_bank(db, code)["changed"]  # difficulty and practice/mock pools
            if changed:
                log.info("Tagged %d %s questions with difficulty and pool", changed, code)
            back = qbank.untire_false_matches(db, code)  # wrongly retired by the old name check
            if back:
                log.info("Restored %d %s AI questions retired by mistake", back, code)
            tidy = qbank.tidy_generated(db, code)  # older AI questions: style fixed, worked-example copies retired
            if any(tidy.values()):
                log.info("Older AI questions in %s: %s", code, tidy)


def _report_scheduler():
    """Delivers scheduled reports when they are due (checked every minute)."""
    from . import reports as rep

    while True:
        time.sleep(60)
        try:
            with SessionLocal() as db:
                n = rep.run_due(db)
                if n:
                    log.info("Delivered %d scheduled report(s)", n)
        except Exception:
            log.exception("Scheduled reports failed")
        try:
            from . import lifecycle

            with SessionLocal() as db:
                done = lifecycle.run_followups(db)
                if any(done.values()):
                    log.info("Lead follow-ups: %s", done)
        except Exception:
            log.exception("Lead follow-ups failed")


_startup_data()

app = FastAPI(title="EduGreet API", version="0.3.0",
              description="Agentic AI system for IQ School of Finance (FYP, COMSATS).")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)

for r in (auth.router, public.router, student.router, staff.router, admin.router, channels.router,
          conversations.router, records.router, payments.router, reports.router, knowledge.router, exams.router):
    app.include_router(r)


def _mock_timer():
    """Marks mock exams whose time ran out, even if the student closed the tab (checked every 15 seconds)."""
    from . import mock

    while True:
        time.sleep(15)
        try:
            with SessionLocal() as db:
                n = mock.expire_due(db)
                if n:
                    log.info("Auto-submitted %d mock exam(s) at their deadline", n)
        except Exception:
            log.exception("Mock exam timer failed")


@app.on_event("startup")
def _start_scheduler():
    threading.Thread(target=_report_scheduler, daemon=True).start()
    threading.Thread(target=_mock_timer, daemon=True).start()


@app.get("/api/health")
def health():
    return {"ok": True, "ai_mode": "online" if llm.online() else "offline",
            "database": settings.database_url.split(":")[0]}
