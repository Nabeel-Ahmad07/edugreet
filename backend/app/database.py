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

    added = {"conversations": {"simulated": "BOOLEAN NOT NULL DEFAULT FALSE"}}
    insp = inspect(engine)
    with engine.begin() as con:
        for table, cols in added.items():
            have = {c["name"] for c in insp.get_columns(table)} if insp.has_table(table) else None
            for name, ddl in cols.items():
                if have is not None and name not in have:
                    con.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
