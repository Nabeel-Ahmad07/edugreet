from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
else:
    connect_args = {"options": "-c timezone=utc", "connect_timeout": 5}  # all times are stored and read in UTC
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def upgrade_schema():
    """Columns added after a table was first created (create_all only makes missing tables)."""
    from sqlalchemy import inspect, text

    tz = "TIMESTAMP WITH TIME ZONE"
    added = {
        "conversations": {"simulated": "BOOLEAN NOT NULL DEFAULT FALSE"},
        "conversation_messages": {"meta": "JSON"},
        "records": {"linked_record_id": "INTEGER"},
        "knowledge_gaps": {"reject_reason": "VARCHAR(20)", "reject_note": "TEXT"},
        "topics": {"mock_questions": "INTEGER NOT NULL DEFAULT 10", "mock_minutes": "INTEGER"},
        "practice_questions": {"difficulty": "VARCHAR(12)", "pool": "VARCHAR(10) NOT NULL DEFAULT 'practice'",
                               "retired_by_staff": "BOOLEAN NOT NULL DEFAULT FALSE"},
        "chapter_tests": {"deadline": tz, "status": "VARCHAR(16) NOT NULL DEFAULT 'submitted'",
                          "option_orders": "JSON", "events": "JSON", "violations": "INTEGER NOT NULL DEFAULT 0",
                          "flagged": "BOOLEAN NOT NULL DEFAULT FALSE", "session_token": "VARCHAR(40)",
                          "submit_reason": "VARCHAR(30)", "review": "VARCHAR(12)", "review_reason": "TEXT",
                          "reviewed_by": "INTEGER", "reviewed_at": tz},
    }
    insp = inspect(engine)
    with engine.begin() as con:
        for table, cols in added.items():
            have = {c["name"] for c in insp.get_columns(table)} if insp.has_table(table) else None
            for name, ddl in cols.items():
                if have is not None and name not in have:
                    con.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    if (table, name) == ("chapter_tests", "status"):  # old tests never submitted were abandoned
                        con.execute(text("UPDATE chapter_tests SET status = 'abandoned' WHERE submitted_at IS NULL"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
