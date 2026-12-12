"""Who is messaging? (Module 1 + Module 4)

A WhatsApp sender is matched to a record by phone number:
  student   - a student record synced from IQSF (the mobile number IQSF holds)
  applicant - an applicant record
  lead      - an existing lead
  new       - unknown number: a new lead is created, with the course they asked about

A phone match tells us who the number belongs to, it does not prove who is typing.
So personal data still needs identity verification (one-time code, next phase).
"""
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Course, Record, now
from .records import add_event

CHANNEL_NAME = {"whatsapp": "WhatsApp", "voice": "voice call"}
KIND_RANK = {"student": 0, "applicant": 1, "lead": 2}
COURSE_RE = re.compile(r"\b(PRC|CAF|CFAP|MSA)[\s-]?0?(\d{1,2})\b", re.I)


def normalize_phone(raw: str) -> str:
    """'0300-1234567', '923001234567' and '+92 300 1234567' all become '+923001234567'."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:  # local Pakistani format
        digits = "92" + digits[1:]
    elif digits.startswith("3") and len(digits) == 10:
        digits = "92" + digits
    return "+" + digits


@dataclass
class Contact:
    kind: str  # student | applicant | lead | new
    record: Record | None

    @property
    def name(self) -> str | None:
        return self.record.name if self.record else None

    def out(self) -> dict:
        r = self.record
        return {"kind": self.kind, "name": self.name, "record_id": r.id if r else None,
                "stage": r.stage if r else None, "iqsf_student_id": r.iqsf_student_id if r else None,
                "course_interest": r.course_interest if r else None}


def records_with_phone(db: Session, phone: str) -> list[Record]:
    """Every record whose phone is the same number, however it was typed ('0300-1234567', '+92 300...')."""
    number = normalize_phone(phone)
    return [r for r in db.scalars(select(Record).where(Record.phone.like(f"%{number[-4:]}")))
            if r.phone and normalize_phone(r.phone) == number]


def find_record(db: Session, phone: str) -> Record | None:
    rows = records_with_phone(db, phone)
    rows.sort(key=lambda r: (KIND_RANK.get(r.kind, 9), -r.id))
    return rows[0] if rows else None


def identify(db: Session, phone: str) -> Contact:
    r = find_record(db, phone)
    return Contact(r.kind if r else "new", r)


def with_course_codes(text: str) -> str:
    """'fee for caf 8' -> 'fee for CAF-08', so the search matches how the knowledge base writes codes."""
    return COURSE_RE.sub(lambda m: f"{m.group(1).upper()}-{int(m.group(2)):02d}", text or "")


def course_in(db: Session, text: str) -> str | None:
    """The first course code mentioned in a message, if IQSF offers it (e.g. 'caf 8' -> 'CAF-08')."""
    for m in COURSE_RE.finditer(text or ""):
        code = f"{m.group(1).upper()}-{int(m.group(2)):02d}"
        if db.scalar(select(Course.code).where(Course.code == code)):
            return code
    return None


def ensure_record(db: Session, phone: str, text: str, name: str | None, channel: str = "whatsapp") -> tuple[Contact, bool]:
    """Identifies the sender and creates a lead for a new number. Returns (contact, created)."""
    c = identify(db, phone)
    course = course_in(db, text)
    if c.record is None:
        number = normalize_phone(phone)
        rec = Record(kind="lead", stage="new", name=(name or f"WhatsApp {number}")[:120], phone=number,
                     course_interest=course, source=channel, department="Admissions")
        db.add(rec)
        db.flush()
        what = f" about {course}" if course else ""
        add_event(db, rec, "created", f"Lead created from a {CHANNEL_NAME.get(channel, channel)} message{what}", "system", "new")
        return Contact("lead", rec), True
    rec = c.record
    if rec.kind == "lead" and course and not rec.course_interest:
        rec.course_interest, rec.updated_at = course, now()
        add_event(db, rec, "update", f"Course interest set to {course} from a {CHANNEL_NAME.get(channel, channel)} message", "system")
    return c, False
