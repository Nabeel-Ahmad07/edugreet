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


def validate_phone(raw: str) -> str:
    """A Pakistani number (0300-1234567, 3001234567, +92 300 1234567, 042-35761234) or an international one
    (+44 20 7946 0958). Letters or other symbols are an error, never silently removed. Returns '+<digits>'."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("Enter a phone number")
    if not re.fullmatch(r"\+?[\d\s()-]+", text):
        raise ValueError("A phone number can only contain digits, spaces, dashes, brackets and a leading +")
    digits = re.sub(r"\D", "", text)
    if text.startswith("+") or digits.startswith("00"):
        d = digits[2:] if digits.startswith("00") else digits
        if d.startswith("92"):
            if not (len(d) == 12 and d[2] == "3") and not (10 <= len(d) <= 12):
                raise ValueError("A Pakistani number has 10 digits after +92, e.g. +92 300 1234567")
        elif not 8 <= len(d) <= 15:
            raise ValueError("An international number has 8 to 15 digits after the +")
    elif digits.startswith("03"):
        if len(digits) != 11:
            raise ValueError("A Pakistani mobile number has 11 digits, e.g. 0300-1234567")
    elif digits.startswith("3"):
        if len(digits) != 10:
            raise ValueError("A Pakistani mobile number has 11 digits, e.g. 0300-1234567")
    elif digits.startswith("0"):
        if not 10 <= len(digits) <= 11:
            raise ValueError("A Pakistani landline has 10 or 11 digits with the area code, e.g. 021-34567890")
        digits = "92" + digits[1:]
        return "+" + digits
    elif digits.startswith("92"):
        if len(digits) != 12:
            raise ValueError("A Pakistani number has 10 digits after 92, e.g. 92 300 1234567")
    else:
        raise ValueError("Start with 0 for a Pakistani number (0300-1234567) or + and the country code")
    return normalize_phone(text)


@dataclass
class Contact:
    kind: str  # student | applicant | lead | new
    record: Record | None

    @property
    def name(self) -> str | None:
        return self.record.name if self.record else None

    def out(self) -> dict:
        r = self.record
        courses = []
        if r is not None and r.user_id:  # a student: every IQSF enrolment, not only the first
            from sqlalchemy.orm import object_session

            from .models import User
            db = object_session(r)
            u = db.get(User, r.user_id) if db else None
            courses = [e.course_code for e in sorted(u.enrollments, key=lambda e: e.course_code)
                       if e.status == "active"] if u else []
        return {"kind": self.kind, "name": self.name, "record_id": r.id if r else None,
                "stage": r.stage if r else None, "iqsf_student_id": r.iqsf_student_id if r else None,
                "course_interest": r.course_interest if r else None, "courses": courses}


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


STUDENT_ID_RE = re.compile(r"\bIQSF[-\s]?(\d{2})[-\s]?(\d{4})\b", re.I)


def claimed_student(db: Session, text: str) -> Record | None:
    """The student record for an IQSF student ID written in a message (a claim, not proof)."""
    m = STUDENT_ID_RE.search(text or "")
    if not m:
        return None
    return db.scalar(select(Record).where(Record.iqsf_student_id == f"IQSF-{m.group(1)}-{m.group(2)}"))


def ensure_record(db: Session, phone: str, text: str, name: str | None, channel: str = "whatsapp",
                  guardian: bool = False) -> tuple[Contact, bool]:
    """Identifies the sender and creates a record for a new number: a lead, or a guardian contact when a parent or
    relative writes about a student (not a lead, no course of interest). Returns (contact, created)."""
    c = identify(db, phone)
    course = course_in(db, text)
    if c.record is None and guardian:
        number = normalize_phone(phone)
        student = claimed_student(db, text)
        label = f"Guardian of {student.name}" if student else f"Guardian ({CHANNEL_NAME.get(channel, channel)} {number})"
        rec = Record(kind="guardian", stage="unverified", name=label[:120], phone=number, source=channel,
                     department="Student Support", linked_record_id=student.id if student else None)
        db.add(rec)
        db.flush()
        about = f" about student {student.iqsf_student_id} ({student.name})" if student else " about a student"
        add_event(db, rec, "created", f"Guardian contact created from a {CHANNEL_NAME.get(channel, channel)} message"
                  f"{about}; relationship not verified", "system", "unverified")
        if student:
            add_event(db, student, "contact", f"Someone writing from {number} says they are this student's parent or "
                      "guardian (not verified).", "system")
        return Contact("guardian", rec), True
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
