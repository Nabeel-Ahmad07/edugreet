"""Public website data (Module 6, FE-10)."""
import json

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import llm
from ..config import DATA_DIR
from ..database import get_db
from ..models import Course

router = APIRouter(prefix="/api/public", tags=["public"])


def course_out(c: Course) -> dict:
    # Website conflict notes are internal (staff and data review only), so they are not sent to the public site.
    return {
        "code": c.code, "name": c.name, "stage": c.stage, "group": c.group, "fee_pkr": c.fee_pkr,
        "instructors": c.instructors, "source_url": c.source_url, "has_material": c.has_material,
    }


@router.get("/courses")
def courses(db: Session = Depends(get_db)):
    return [course_out(c) for c in db.scalars(select(Course))]


@router.get("/bundles")
def bundles():
    return json.loads((DATA_DIR / "courses.json").read_text(encoding="utf-8"))["bundles"]


@router.get("/faqs")
def faqs():
    web = json.loads((DATA_DIR / "website_kb.json").read_text(encoding="utf-8"))
    return [
        {"id": i["id"], "text": i["information"], "source": i["source"], "status": i["status"]}
        for i in web["items"] if i["id"].startswith("9.") and "placeholder" not in i["information"]
    ]


@router.get("/status")
def status():
    return {"ai_mode": "online" if llm.online() else "offline"}
