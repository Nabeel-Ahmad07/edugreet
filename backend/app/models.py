"""Database tables for EduGreet (Module 7, FE-1: core data model)."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def now():
    return datetime.now(timezone.utc)


# ---------- Users, roles, access ----------

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))  # admin | staff | student
    department: Mapped[str | None] = mapped_column(String(60))  # staff only
    # Staff and admin passwords are hashed here. Students sign in against IQSF, so no password is stored.
    password_hash: Mapped[str | None] = mapped_column(String(200))
    iqsf_student_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="user", cascade="all, delete-orphan",
                                                           order_by="Enrollment.id")


class Course(Base):
    __tablename__ = "courses"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)  # e.g. CAF-01
    name: Mapped[str] = mapped_column(String(160))
    stage: Mapped[str] = mapped_column(String(20))  # PRC | CAF | CFAP | MSA
    group: Mapped[str | None] = mapped_column(String(20))
    fee_pkr: Mapped[int | None] = mapped_column(Integer)
    instructors: Mapped[list] = mapped_column(JSON, default=list)
    outline: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String(300))
    has_conflict: Mapped[bool] = mapped_column(Boolean, default=False)
    conflict_note: Mapped[str | None] = mapped_column(Text)
    has_material: Mapped[bool] = mapped_column(Boolean, default=False)  # pilot courses with a knowledge store


class Enrollment(Base):
    """Cached copy of IQSF enrolment data (read-only mirror, Module 8)."""
    __tablename__ = "enrollments"
    __table_args__ = (UniqueConstraint("user_id", "course_code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    course_code: Mapped[str] = mapped_column(ForeignKey("courses.code"))
    status: Mapped[str] = mapped_column(String(20))  # active | withdrawn | expired
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    user: Mapped[User] = relationship(back_populates="enrollments")
    course: Mapped[Course] = relationship()


# ---------- Knowledge stores (Modules 4 and 5) ----------

class Topic(Base):
    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_code: Mapped[str] = mapped_column(ForeignKey("courses.code"), index=True)
    chapter: Mapped[str] = mapped_column(String(10))  # A, B, C...
    title: Mapped[str] = mapped_column(String(200))
    order: Mapped[int] = mapped_column(Integer, default=0)
    est_hours: Mapped[float] = mapped_column(Float, default=4.0)
    # Mock exam settings for this chapter (None = default: 10 questions, 1.5 minutes each)
    mock_questions: Mapped[int] = mapped_column(Integer, default=10)
    mock_minutes: Mapped[int | None] = mapped_column(Integer)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    store: Mapped[str] = mapped_column(String(30), index=True)  # "kb" or a course code
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String(300))
    source_type: Mapped[str] = mapped_column(String(40))  # website | study_note | sample_note | staff_approved
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_note: Mapped[str | None] = mapped_column(String(200))
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    store: Mapped[str] = mapped_column(String(30), index=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id"))
    text: Mapped[str] = mapped_column(Text)
    # Embedding vector as a JSON list. With PostgreSQL this becomes a pgvector column.
    embedding: Mapped[list | None] = mapped_column(JSON)
    embed_model: Mapped[str | None] = mapped_column(String(60))

    document: Mapped[Document] = relationship()


class QueryLog(Base):
    __tablename__ = "query_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    channel: Mapped[str] = mapped_column(String(20))  # portal | whatsapp_sim | staff_console
    store: Mapped[str] = mapped_column(String(30))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    removed_claims: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class KnowledgeGap(Base):
    __tablename__ = "knowledge_gaps"
    id: Mapped[int] = mapped_column(primary_key=True)
    store: Mapped[str] = mapped_column(String(30))
    question: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | proposed | approved | rejected
    reject_reason: Mapped[str | None] = mapped_column(String(20))  # off_topic | duplicate | already_answered | other
    reject_note: Mapped[str | None] = mapped_column(Text)
    approved_answer: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------- Exam preparation (Module 5) ----------

class PracticeQuestion(Base):
    __tablename__ = "practice_questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_code: Mapped[str] = mapped_column(ForeignKey("courses.code"), index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), index=True)
    question: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON)
    correct_index: Mapped[int] = mapped_column(Integer)
    explanation: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(20))  # bank | generated
    difficulty: Mapped[str | None] = mapped_column(String(12))  # easy | medium | exam | hard
    pool: Mapped[str] = mapped_column(String(10), default="practice")  # practice | mock (never shown in practice)
    retired_by_staff: Mapped[bool] = mapped_column(Boolean, default=False)  # staff took it out of the mock exam
    source_chunk_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    topic: Mapped[Topic] = relationship()


class Attempt(Base):
    __tablename__ = "attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("practice_questions.id"))
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(20), index=True)
    chosen_index: Mapped[int] = mapped_column(Integer)
    is_correct: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class StudyPlan(Base):
    __tablename__ = "study_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(20))
    exam_date: Mapped[str] = mapped_column(String(10))
    hours_per_week: Mapped[float] = mapped_column(Float)
    plan: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ChapterTest(Base):
    """A chapter mock exam attempt. The server owns the timer, the answers and the marking.

    status: active -> submitted (by the student) | auto_submitted (deadline or integrity limit)
    Older plain chapter tests are kept as status "submitted"; unfinished old ones as "abandoned".
    """
    __tablename__ = "chapter_tests"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(20), index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), index=True)
    question_ids: Mapped[list] = mapped_column(JSON)
    answers: Mapped[list | None] = mapped_column(JSON)
    correct: Mapped[int | None] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)
    time_limit_sec: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="active")
    option_orders: Mapped[list | None] = mapped_column(JSON)  # per question: shown position -> original option
    events: Mapped[list | None] = mapped_column(JSON)  # integrity log: [{"at", "kind", "detail"}]
    violations: Mapped[int] = mapped_column(Integer, default=0)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    session_token: Mapped[str | None] = mapped_column(String(40))  # only the newest tab or device may answer
    submit_reason: Mapped[str | None] = mapped_column(String(30))  # student | deadline | violations
    review: Mapped[str | None] = mapped_column(String(12))  # staff decision: accepted | voided | reset
    review_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[int | None] = mapped_column(Integer)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatThread(Base):
    """A saved Exam Assistant chat. Each chat belongs to one of the student's courses."""
    __tablename__ = "chat_threads"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_code: Mapped[str | None] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("chat_threads.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # student | assistant
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # steps, sources, confidence...
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------- Operations (Modules 2, 6, 7, 8) ----------

class Escalation(Base):
    __tablename__ = "escalations"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(20))
    contact: Mapped[str] = mapped_column(String(40))  # phone number or username
    reason: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | resolved
    staff_reply: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditLog(Base):
    """Tamper-evident audit log: each row stores a hash of its content plus the previous row's hash."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(Integer)
    actor_name: Mapped[str] = mapped_column(String(80))
    actor_role: Mapped[str] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(60), index=True)
    resource: Mapped[str] = mapped_column(String(120))
    outcome: Mapped[str] = mapped_column(String(20))  # allowed | denied | failed
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class IntegrationLog(Base):
    __tablename__ = "integration_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    operation: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))  # success | failed | fallback
    records: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------- Access control: editable permission matrix (Module 11) ----------

class RolePermission(Base):
    """One right in the role-permission matrix, e.g. (staff, records, export)."""
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role", "resource", "action"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    resource: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(20))  # view | create | update | approve | export


class DepartmentAccess(Base):
    """Which resources the staff of a department may work with (record-level scoping on top of the matrix)."""
    __tablename__ = "department_access"
    __table_args__ = (UniqueConstraint("department", "resource"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    department: Mapped[str] = mapped_column(String(60))
    resource: Mapped[str] = mapped_column(String(30))


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)  # {"v": ...}
    updated_by: Mapped[str | None] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------- Conversations from voice and WhatsApp (Module 3) ----------

class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(20), index=True)  # whatsapp | voice
    contact: Mapped[str] = mapped_column(String(40), index=True)  # phone number
    contact_name: Mapped[str | None] = mapped_column(String(120))
    record_id: Mapped[int | None] = mapped_column(ForeignKey("records.id"))
    department: Mapped[str] = mapped_column(String(60), index=True)
    topic: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="ai")  # ai | escalated | staff | closed
    simulated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # from the Channel Simulator
    duration_sec: Mapped[int | None] = mapped_column(Integer)  # voice calls
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    sender: Mapped[str] = mapped_column(String(20))  # user | ai | staff | system
    sender_name: Mapped[str | None] = mapped_column(String(80))
    text: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict | None] = mapped_column(JSON)  # assistant replies: kind, sources and confidence (staff only)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------- Leads, applicants and students (Module 4) ----------

class Record(Base):
    __tablename__ = "records"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # lead | applicant | student | guardian
    stage: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(30), index=True)
    course_interest: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(30))  # whatsapp | voice | website | walk_in | iqsf
    department: Mapped[str] = mapped_column(String(60), index=True)
    eligibility: Mapped[str | None] = mapped_column(String(20))  # pending | eligible | not_eligible
    iqsf_student_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    linked_record_id: Mapped[int | None] = mapped_column(Integer)  # a guardian's claimed student (not verified)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class RecordEvent(Base):
    """Interaction history of a record: stage changes, updates, notes, contacts."""
    __tablename__ = "record_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("records.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # created | stage | update | note | contact | payment
    text: Mapped[str] = mapped_column(Text)
    stage: Mapped[str | None] = mapped_column(String(30))
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ---------- Fees, payments and reconciliation (Module 9) ----------

class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("records.id"), index=True)
    description: Mapped[str] = mapped_column(String(200))
    amount: Mapped[int] = mapped_column(Integer)  # PKR
    due_date: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LedgerEntry(Base):
    """Fee ledger. Amounts are signed from the student's side: invoice +, payment -, refund +, adjustment +/-."""
    __tablename__ = "ledger_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # invoice | payment | adjustment | refund
    amount: Mapped[int] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(40))  # Neem transaction id
    note: Mapped[str | None] = mapped_column(String(300))
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20))  # pending | successful | failed | expired | partially_paid | refunded
    method: Mapped[str] = mapped_column(String(30))
    neem_txn_id: Mapped[str] = mapped_column(String(40), unique=True)
    refunded_amount: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class NeemTransaction(Base):
    """Transaction records as reported by the Neem payment gateway (mock until the real API is connected)."""
    __tablename__ = "neem_transactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    txn_id: Mapped[str] = mapped_column(String(40), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="payment")  # payment | refund
    invoice_number: Mapped[str] = mapped_column(String(30))
    amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))  # success | failed | pending | expired
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ReconMismatch(Base):
    __tablename__ = "recon_mismatches"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))  # amount | status | missing_in_ledger | missing_in_neem
    txn_id: Mapped[str] = mapped_column(String(40))
    invoice_number: Mapped[str | None] = mapped_column(String(30))
    ledger_value: Mapped[str | None] = mapped_column(String(60))
    neem_value: Mapped[str | None] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | resolved
    resolution: Mapped[str | None] = mapped_column(String(300))
    resolved_by: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------- Scheduled reports (Module 8) ----------

class ReportSchedule(Base):
    __tablename__ = "report_schedules"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_type: Mapped[str] = mapped_column(String(30))  # admissions | exam_prep | payments
    frequency: Mapped[str] = mapped_column(String(20))  # daily | weekly | monthly
    roles: Mapped[list] = mapped_column(JSON)  # role holders who receive it
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ReportDelivery(Base):
    __tablename__ = "report_deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("report_schedules.id"))
    report_type: Mapped[str] = mapped_column(String(30))
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    data: Mapped[dict] = mapped_column(JSON)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
