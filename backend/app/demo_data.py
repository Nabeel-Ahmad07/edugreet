"""Demo data for the staff portal: leads, applicants, voice and WhatsApp conversations, fees and payments.

Fictional data for the automated tests (scripts/smoke_test.py). Off by default: it loads only when
LOAD_DEMO_DATA=true is set, and only into a database that has no records yet.

Extra test staff accounts (development only):
  accounts1  / Staff@12345   Staff, Accounts department
  academics1 / Staff@12345   Staff, Academics department
  support1   / Staff@12345   Staff, Student Support department
"""
import csv
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import payments as pay
from . import reports
from .audit import audit
from .config import DATA_DIR
from .conversations import add_message, open_conversation
from .models import Course, Escalation, Invoice, Record, ReportSchedule, User, now
from .records import add_event, set_stage
from .security import hash_password

EXTRA_STAFF = [("accounts1", "Accounts Officer", "Accounts"), ("academics1", "Academic Coordinator", "Academics"),
               ("support1", "Student Support Officer", "Student Support")]

# name, phone, course, source, stage path (in order), days ago created
PEOPLE = [
    ("Bilal Ahmed", "+923005550101", "CAF-01", "whatsapp", ["new"], 2),
    ("Ayesha Noor", "+923005550102", "CAF-08", "voice", ["new", "contacted"], 6),
    ("Hassan Ali", "+923005550103", "PRC-01", "website", ["new", "contacted", "qualified"], 12),
    ("Mahnoor Iqbal", "+923005550104", "CAF-01", "whatsapp", ["new", "contacted", "lost"], 25),
    ("Zain Abbas", "+923005550105", "CAF-02", "walk_in", ["new", "contacted", "qualified"], 9),
    ("Rabia Saleem", "+923005550106", "CAF-08", "voice", ["new"], 1),
    ("Omar Farooq", "+923005550107", "CFAP-01", "website", ["new", "contacted", "lost"], 33),
    ("Hira Javed", "+923005550108", "CAF-01", "whatsapp", ["new", "contacted", "qualified", "applied"], 20),
    ("Saad Qureshi", "+923005550109", "CAF-08", "voice",
     ["new", "contacted", "qualified", "applied", "documents_pending"], 28),
    ("Iqra Shah", "+923005550110", "CAF-01", "website",
     ["new", "contacted", "qualified", "applied", "eligible"], 35),
    ("Danish Raza", "+923005550111", "CAF-02", "whatsapp",
     ["new", "contacted", "qualified", "applied", "not_eligible"], 30),
    ("Mariam Aslam", "+923005550112", "CAF-08", "walk_in",
     ["new", "contacted", "qualified", "applied", "eligible"], 40),
    ("Faizan Malik", "+923005550113", "PRC-01", "voice", ["new", "contacted", "qualified", "applied", "dropped"], 38),
    ("Komal Rafiq", "+923005550114", "CAF-01", "whatsapp", ["new", "contacted", "qualified", "applied"], 5),
]

# channel, person index or None, days ago, department, topic, status, duration, [(sender, text, seconds after start)]
CONVERSATIONS = [
    ("whatsapp", 0, 2, "Admissions", "CAF-01 fee and start date", "ai", None, [
        ("user", "Assalam o alaikum, what is the fee for CAF-01?", 0),
        ("ai", "Wa alaikum assalam! The CAF-01 Financial Accounting and Reporting course fee on the IQSF website is Rs 15,000. A 7-day free trial is available.", 4),
        ("user", "When do new classes start?", 60),
        ("ai", "The start date for the next batch is not published yet. I have noted your interest and IQSF admissions will confirm the date with you.", 5 + 60)]),
    ("voice", 1, 6, "Admissions", "Call about CAF-08 instructors", "ai", 184, [
        ("system", "Inbound call answered by the EduGreet voice agent.", 0),
        ("user", "Hello, I want to know who teaches audit, CAF-08.", 6),
        ("ai", "CAF-08 Audit and Assurance Essentials is taught by the instructors listed on the IQSF website. Would you like me to send the course link on WhatsApp?", 10),
        ("user", "Yes please send it.", 25),
        ("ai", "Done. I have sent the link to this number on WhatsApp. Anything else?", 29),
        ("user", "No, thank you.", 40)]),
    ("whatsapp", 2, 12, "Admissions", "Prerequisites for PRC", "ai", None, [
        ("user", "Can I join PRC after intermediate?", 0),
        ("ai", "Yes. PRC (Pre-Requisite Competence) is the entry stage for CA and is open to intermediate students. IQSF admissions can confirm your eligibility.", 3),
        ("user", "ok thanks", 120)]),
    ("whatsapp", None, 3, "Accounts", "Fee status question", "escalated", None, [
        ("user", "What is my fee status? I paid last week", 0),
        ("ai", "To protect your information, I need to verify your identity before sharing personal details. I have passed your request to IQSF staff, who will reply here.", 4),
        ("system", "Escalated to staff: personal data request (identity verification pending).", 5)]),
    ("voice", 5, 1, "Admissions", "Caller asking for a counsellor", "escalated", 95, [
        ("system", "Inbound call answered by the EduGreet voice agent.", 0),
        ("user", "I want to talk to a counsellor about which course to start with.", 5),
        ("ai", "I can help with course information, but I will pass you to an IQSF counsellor for personal advice. Please hold, a staff member will join this call.", 9),
        ("system", "Escalated to staff: caller asked for a person. Waiting for a staff member to take over.", 10)]),
    ("whatsapp", 8, 18, "Admissions", "Application documents", "staff", None, [
        ("user", "Which documents do I need for the CAF-01 application?", 0),
        ("ai", "I could not find a reliable answer to that. I have passed your question to IQSF staff, who will reply here.", 5),
        ("system", "Escalated to staff: low-confidence answer.", 6),
        ("staff", "Hi Hira, please share your CNIC copy, intermediate result card and one photograph. You can send them here.", 1500),
        ("user", "Sent, thank you!", 2400)]),
    ("voice", 8, 16, "Admissions", "Follow-up call on application", "closed", 240, [
        ("system", "Outbound call by Admissions Officer.", 0),
        ("staff", "Hello Hira, your documents are received and your application is under review.", 4),
        ("user", "Great, when will I know the result?", 20),
        ("staff", "Within three working days. We will message you on WhatsApp.", 30)]),
    ("whatsapp", None, 9, "Academics", "IAS 16 study question", "ai", None, [
        ("user", "Explain revaluation model IAS 16", 0),
        ("ai", "For subject and exam questions, please use the Exam Assistant on the EduGreet student portal. Sign in with your IQSF student ID to get answers from your course material.", 3)]),
    ("whatsapp", 10, 22, "Accounts", "Installment plan for admission fee", "closed", None, [
        ("user", "Can I pay the admission fee in two installments?", 0),
        ("ai", "Installment plans are not published on the IQSF website. I have passed your question to IQSF staff, who will reply here.", 4),
        ("staff", "Yes, two installments are allowed for the admission fee. The second is due within 30 days.", 3600),
        ("user", "Perfect, thanks", 4000)]),
    ("voice", 3, 11, "Admissions", "Class timings for PRC", "ai", 132, [
        ("system", "Inbound call answered by the EduGreet voice agent.", 0),
        ("user", "What are the class timings for PRC?", 5),
        ("ai", "IQSF classes are delivered online with recorded lectures, so you can study at your own time. Live session timings are shared after enrolment.", 9)]),
    ("whatsapp", 11, 27, "Admissions", "Eligibility result", "closed", None, [
        ("user", "Why was my application not accepted?", 0),
        ("ai", "I have passed your question to IQSF staff, who will reply here.", 3),
        ("staff", "Hi Danish, CAF-02 needs PRC to be cleared first. You can apply for PRC now and move to CAF after.", 7200)]),
    ("whatsapp", None, 14, "Student Support", "Portal login problem", "closed", None, [
        ("user", "I cannot login to the portal, it says wrong password", 0),
        ("ai", "EduGreet uses your IQSF student ID and password. If you forgot your password, IQSF support can reset it. I have passed your message to staff.", 4),
        ("staff", "Your IQSF password has been reset. Please check your email.", 5400)]),
    ("voice", 13, 30, "Admissions", "Refund policy call", "ai", 156, [
        ("system", "Inbound call answered by the EduGreet voice agent.", 0),
        ("user", "If I leave the course will I get my money back?", 6),
        ("ai", "The refund policy is not published on the IQSF website. I have recorded your question for IQSF staff, and they will call you back.", 10)]),
    ("whatsapp", 13, 26, "Admissions", "Fee for PRC bundle", "ai", None, [
        ("user", "What is the fee for PRC bundle?", 0),
        ("ai", "The PRC bundle fee is listed on the IQSF website. I can share the link if you like.", 4)]),
    ("whatsapp", None, 0, "Student Support", "Wants to speak to someone", "escalated", None, [
        ("user", "please connect me with someone from IQSF, I have a complaint", 0),
        ("ai", "I have passed your message to IQSF staff. Someone will reply to you here.", 3),
        ("system", "Escalated to staff: sender asked for a person.", 4)]),
]


def _ago(days: float, seconds: int = 0):
    return now() - timedelta(days=days) + timedelta(seconds=seconds)


def clear_demo(db: Session) -> None:
    """Removes the staff-portal demo data so ensure_demo() can rebuild it."""
    from sqlalchemy import delete

    from .models import (ConversationMessage, Conversation, LedgerEntry, NeemTransaction, Payment, ReconMismatch,
                         RecordEvent, ReportDelivery)
    for model in (ReportDelivery, ReportSchedule, ReconMismatch, LedgerEntry, Payment, NeemTransaction, Invoice,
                  ConversationMessage, Conversation, Escalation, RecordEvent, Record):
        db.execute(delete(model))
    db.commit()


def ensure_demo(db: Session) -> bool:
    if db.scalar(select(Record.id).limit(1)):
        return False
    for username, name, dept in EXTRA_STAFF:
        if not db.scalar(select(User).where(User.username == username)):
            db.add(User(username=username, full_name=name, role="staff", department=dept,
                        password_hash=hash_password("Staff@12345")))

    # Leads and applicants, with their stage history
    recs = []
    for i, (name, phone, course, source, path, days) in enumerate(PEOPLE):
        r = Record(kind="lead", stage="new", name=name, phone=phone, course_interest=course, source=source,
                   department="Admissions", email=f"{name.split()[0].lower()}.{i}@example.com",
                   created_at=_ago(days), updated_at=_ago(days))
        db.add(r)
        db.flush()
        add_event(db, r, "created", f"Lead created from {source.replace('_', ' ')} inquiry about {course}", "system",
                  "new", _ago(days))
        for k, stage in enumerate(path[1:], start=1):
            set_stage(db, r, stage, "staff1", _ago(days - k * min(3, days / (len(path) + 1))))
        recs.append(r)
    add_event(db, recs[9], "note", "Intermediate result verified: 78%. Meets CAF-01 entry requirements.", "staff1",
              at=_ago(31))
    add_event(db, recs[10], "note", "Has not cleared PRC. Advised to apply for PRC first.", "staff1", at=_ago(27))

    # Students (mirrors of the IQSF records; linked to portal accounts when they sign in or sync)
    students = []
    with open(DATA_DIR / "mock_iqsf_students.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            enr = [e.split(":") for e in row["enrollments"].split(";") if e]
            active = any(s == "active" for _, s in enr)
            u = db.scalar(select(User).where(User.iqsf_student_id == row["student_id"]))
            r = Record(kind="student", stage="enrolled" if active else "withdrawn", name=row["full_name"],
                       email=row["email"], phone=row["mobile"], source="iqsf", department="Student Support",
                       iqsf_student_id=row["student_id"], user_id=u.id if u else None,
                       course_interest=enr[0][0] if enr else None, created_at=_ago(60), updated_at=_ago(60))
            db.add(r)
            db.flush()
            add_event(db, r, "created", "Student record created from IQSF sync", "system", r.stage, _ago(60))
            students.append((r, enr))
    db.flush()

    # Conversations and their escalations
    staff1 = db.scalar(select(User).where(User.username == "staff1"))
    for channel, idx, days, dept, topic, status, dur, msgs in CONVERSATIONS:
        person = recs[idx] if idx is not None else None
        contact = person.phone if person else f"+9230155{60000 + days * 37 % 9999:05d}"
        start = _ago(days, -3600 * 3)
        c = open_conversation(db, channel, contact, dept, topic, person.name if person else None, at=start)
        c.status, c.duration_sec = status, dur
        for sender, text, sec in msgs:
            add_message(db, c, sender, text, staff1.full_name if sender == "staff" else None,
                        at=start + timedelta(seconds=sec))
        if person:
            add_event(db, person, "contact", f"{channel.title()} conversation: {topic}", "EduGreet agent", at=start)
        if status in ("escalated", "staff", "closed") and any(s == "system" and "Escalated" in t for s, t, _ in msgs):
            reason = next(t for s, t, _ in msgs if s == "system" and "Escalated" in t).split(": ", 1)[1]
            reason = reason.split(". ")[0].rstrip(".")
            reason = reason[0].upper() + reason[1:]
            e = Escalation(channel=channel, contact=contact, reason=reason[:200],
                           message=next(t for s, t, _ in msgs if s == "user"),
                           context={"conversation_id": c.id, "steps": [f"{channel.title()} message received",
                                                                       f"Routed to {dept}", "Escalated to staff queue"]},
                           status="open" if status == "escalated" else "resolved", created_at=start)
            if status != "escalated":
                e.staff_reply = next((t for s, t, _ in msgs if s == "staff"), None)
                e.resolved_by, e.resolved_at = staff1.id, start + timedelta(hours=2)
            db.add(e)
    db.flush()

    # Fees: course invoices for students, admission fee for eligible applicants
    fee = {c.code: c.fee_pkr or 15000 for c in db.scalars(select(Course))}
    plan = [  # (record, description, amount, days ago, [(amount, outcome, method, neem_amount, neem_status, in_neem)])
        (students[0][0], "CAF-01 course fee", fee.get("CAF-01", 15000), 50, [(fee.get("CAF-01", 15000), "success", "card", None, None, True)]),
        (students[0][0], "CAF-08 course fee", fee.get("CAF-08", 18000), 50, [(10000, "success", "bank transfer", None, None, True)]),
        (students[1][0], "CAF-01 course fee", fee.get("CAF-01", 15000), 45, [(fee.get("CAF-01", 15000), "failed", "card", None, None, True),
                                                                            (fee.get("CAF-01", 15000), "success", "JazzCash", None, None, True)]),
        (students[2][0], "CAF-02 course fee", fee.get("CAF-02", 15000), 40, [(fee.get("CAF-02", 15000), "success", "card", 14500, "success", True)]),
        (students[3][0], "CAF-08 course fee", fee.get("CAF-08", 18000), 70, [(fee.get("CAF-08", 18000), "success", "card", None, None, True)]),
        (recs[9], "Admission fee", 5000, 10, [(5000, "pending", "card", 5000, "success", True)]),
        (recs[11], "Admission fee", 5000, 15, [(5000, "expired", "EasyPaisa", None, None, True),
                                              (5000, "success", "EasyPaisa", None, None, False)]),
        (recs[8], "Admission fee", 5000, 8, [(2500, "success", "bank transfer", None, None, True)]),
    ]
    first_paid = None
    for rec, desc, amount, days, pays in plan:
        inv = pay.create_invoice(db, rec, desc, amount, (now() - timedelta(days=days - 14)).date().isoformat(),
                                 "system", at=_ago(days))
        for k, (amt, outcome, method, n_amt, n_status, in_neem) in enumerate(pays):
            p = pay.record_payment(db, inv, amt, outcome, method, at=_ago(days - 2 - k), neem_amount=n_amt,
                                   neem_status=n_status, in_neem=in_neem)
            first_paid = first_paid or p
        add_event(db, rec, "payment", f"Invoice {inv.number} issued: {desc}, {amount:,} PKR", "system", at=_ago(days))
    # Neem has a transaction the ledger never recorded
    from .models import NeemTransaction
    db.add(NeemTransaction(txn_id="NM-ORPHAN01", kind="payment", invoice_number="INV-UNKNOWN", amount=7000,
                           status="success", created_at=_ago(4)))
    db.commit()
    # A refund already processed on a student's overpayment, so refunds show in the ledger
    sana_inv = db.scalar(select(Invoice).where(Invoice.record_id == students[3][0].id))
    from .models import Payment
    sana_pay = db.scalar(select(Payment).where(Payment.invoice_id == sana_inv.id))
    pay.refund(db, sana_pay, 9000, "Withdrew from CAF-08 within the refund window", "admin")

    # Scheduled reports, delivered once now so the inbox has examples
    for rtype, freq, roles in [("exam_prep", "weekly", ["admin", "staff"]), ("payments", "weekly", ["admin", "staff"]),
                               ("admissions", "daily", ["staff"])]:
        s = ReportSchedule(report_type=rtype, frequency=freq, roles=roles, next_run_at=now(), created_by="admin")
        db.add(s)
        db.flush()
        reports.deliver(db, s)
    audit(db, None, "demo_data_loaded", "database", detail={"records": len(PEOPLE) + len(students),
                                                            "conversations": len(CONVERSATIONS)})
    return True
