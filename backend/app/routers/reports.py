"""Reports and export API (Module 8): admissions, exam preparation, payments; CSV/PDF; scheduled delivery."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import reports as rep
from ..audit import audit
from ..database import get_db
from ..models import ReportDelivery, ReportSchedule, User, now
from ..pdf import table_csv, table_pdf
from ..security import has, require

router = APIRouter(prefix="/api/staff/reports", tags=["reports"])


def schedule_out(s: ReportSchedule) -> dict:
    return {"id": s.id, "report_type": s.report_type, "title": rep.REPORTS[s.report_type]["title"],
            "frequency": s.frequency, "roles": s.roles, "active": s.active,
            "next_run_at": s.next_run_at.isoformat(), "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
            "created_by": s.created_by}


def export(data: dict, fmt: str, who: str) -> Response:
    stamp = now().strftime("%Y%m%d")
    name = f"{data['type']}-report-{stamp}.{fmt}"
    if fmt == "pdf":
        body = table_pdf(data["title"], f"Generated {data['generated_at'][:16].replace('T', ' ')} UTC for {who}",
                         data["columns"], data["rows"], data["summary"])
        return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return Response(table_csv(data["columns"], data["rows"]), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("")
def available(user: User = Depends(require("reports:view")), db: Session = Depends(get_db)):
    return {
        "reports": [{"type": t, "title": r["title"], "entitled": rep.entitled(db, user, t)} for t, r in rep.REPORTS.items()],
        "can_export": has(db, user, "reports:export"),
        "can_schedule": has(db, user, "reports:create"),
        "unread": len(db.scalars(select(ReportDelivery.id).where(ReportDelivery.recipient_id == user.id,
                                                                ReportDelivery.read_at.is_(None))).all()),
    }


# ---------- Scheduled reports ----------

@router.get("/schedules")
def schedules(user: User = Depends(require("reports:view")), db: Session = Depends(get_db)):
    return [schedule_out(s) for s in db.scalars(select(ReportSchedule).order_by(ReportSchedule.id))]


class ScheduleBody(BaseModel):
    report_type: str = Field(pattern="^(admissions|exam_prep|payments)$")
    frequency: str = Field(pattern="^(daily|weekly|monthly)$")
    roles: list[str] = Field(min_length=1)


@router.post("/schedules")
def create_schedule(body: ScheduleBody, user: User = Depends(require("reports:create")), db: Session = Depends(get_db)):
    roles = [r for r in body.roles if r in ("admin", "staff")]
    if not roles:
        raise HTTPException(400, "Choose at least one role: admin or staff")
    s = ReportSchedule(report_type=body.report_type, frequency=body.frequency, roles=roles, created_by=user.username,
                       next_run_at=now() + timedelta(days=rep.FREQUENCY_DAYS[body.frequency]))
    db.add(s)
    db.commit()
    audit(db, user, "report_scheduled", f"schedule:{s.id}", detail={"type": s.report_type, "frequency": s.frequency,
                                                                     "roles": roles})
    return schedule_out(s)


@router.post("/schedules/{sid}/run")
def run_schedule(sid: int, user: User = Depends(require("reports:create")), db: Session = Depends(get_db)):
    s = db.get(ReportSchedule, sid)
    if not s:
        raise HTTPException(404, "Schedule not found")
    sent = rep.deliver(db, s)
    audit(db, user, "report_delivered", f"schedule:{sid}", detail={"recipients": sent})
    return {"recipients": sent, "schedule": schedule_out(s)}


@router.post("/schedules/{sid}/toggle")
def toggle_schedule(sid: int, user: User = Depends(require("reports:update")), db: Session = Depends(get_db)):
    s = db.get(ReportSchedule, sid)
    if not s:
        raise HTTPException(404, "Schedule not found")
    s.active = not s.active
    db.commit()
    audit(db, user, "report_schedule_" + ("resumed" if s.active else "paused"), f"schedule:{sid}")
    return schedule_out(s)


# ---------- Reports inbox (delivered scheduled reports) ----------

@router.get("/inbox")
def inbox(user: User = Depends(require("reports:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReportDelivery).where(ReportDelivery.recipient_id == user.id)
                      .order_by(ReportDelivery.id.desc()).limit(50)).all()
    return [{"id": d.id, "title": d.title, "report_type": d.report_type, "created_at": d.created_at.isoformat(),
             "read": d.read_at is not None, "summary": d.data.get("summary", [])} for d in rows]


@router.get("/inbox/{did}")
def inbox_item(did: int, format: str = "json", user: User = Depends(require("reports:view")),
               db: Session = Depends(get_db)):
    d = db.get(ReportDelivery, did)
    if not d or d.recipient_id != user.id:
        raise HTTPException(404, "Report not found")
    if not d.read_at:
        d.read_at = now()
        db.commit()
    if format in ("csv", "pdf"):
        if not has(db, user, "reports:export"):
            raise HTTPException(403, "You do not have permission to export reports")
        audit(db, user, "report_exported", f"delivery:{did}", detail={"format": format})
        return export(d.data, format, user.username)
    return {"id": d.id, "title": d.title, **d.data}


# ---------- On-demand reports ----------

@router.get("/{report_type}")
def get_report(report_type: str, format: str = "json", user: User = Depends(require("reports:view")),
               db: Session = Depends(get_db)):
    if report_type not in rep.REPORTS:
        raise HTTPException(404, "Unknown report")
    if not rep.entitled(db, user, report_type):
        audit(db, user, "report_viewed", report_type, "denied")
        raise HTTPException(403, "Your role is not entitled to this report")
    data = rep.build(db, report_type, user)
    if format in ("csv", "pdf"):
        if not has(db, user, "reports:export"):
            audit(db, user, "report_exported", report_type, "denied")
            raise HTTPException(403, "You do not have permission to export reports")
        audit(db, user, "report_exported", report_type, detail={"format": format, "rows": len(data["rows"])})
        return export(data, format, user.username)
    audit(db, user, "report_viewed", report_type)
    return data
