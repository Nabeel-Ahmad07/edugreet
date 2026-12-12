"""Copy all EduGreet data from the SQLite file into PostgreSQL.

Usage (from the backend folder):  .venv/Scripts/python -m scripts.migrate_to_postgres [path-to-sqlite-file]

Needs POSTGRES_PASSWORD in .env. Creates the database if it is missing. The SQLite file is only read, never
changed. Stops without touching anything if PostgreSQL already holds EduGreet data.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, func, make_url, null, select, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.audit import verify_chain  # noqa: E402
from app.config import BASE_DIR, settings  # noqa: E402
from app.database import Base, engine  # noqa: E402
import app.models  # noqa: E402,F401


def create_database():
    url = make_url(settings.database_url)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        if not c.scalar(text("select 1 from pg_database where datname = :n"), {"n": url.database}):
            c.execute(text(f'create database "{url.database}" encoding \'UTF8\' template template0'))
            print(f"Created the database '{url.database}'.")


def clean(v):
    if isinstance(v, datetime) and v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)  # SQLite returns UTC times without a timezone
    return null() if v is None else v


def main():
    if settings.database_url.startswith("sqlite"):
        sys.exit("POSTGRES_PASSWORD is not set in backend/.env, so there is nothing to copy into.")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE_DIR / "edugreet.db"
    if not path.exists():
        sys.exit(f"SQLite file not found: {path}")
    source = create_engine(f"sqlite:///file:{path.as_posix()}?mode=ro&uri=true")
    create_database()
    Base.metadata.create_all(engine)
    tables = Base.metadata.sorted_tables
    with source.connect() as src, engine.begin() as dst:  # one transaction: everything copies or nothing does
        if dst.scalar(select(func.count()).select_from(Base.metadata.tables["users"])):
            sys.exit("PostgreSQL already has EduGreet data. Nothing was changed.")
        for t in reversed(tables):
            dst.execute(t.delete())  # access defaults only, if the app was started early
        for t in tables:
            rows = [dict(r) for r in src.execute(select(t)).mappings()]
            for r in rows:
                dst.execute(t.insert().values({k: clean(v) for k, v in r.items()}))
            n = dst.scalar(select(func.count()).select_from(t))
            if n != len(rows):
                raise RuntimeError(f"{t.name}: copied {n} of {len(rows)} rows")
            if "id" in t.c:
                dst.execute(text(f"select setval(pg_get_serial_sequence('{t.name}', 'id'), "
                                 f"coalesce((select max(id) from {t.name}), 0) + 1, false)"))
            print(f"  {t.name}: {n}")
    with Session(engine) as db:
        print("Audit log chain valid:", verify_chain(db)["valid"])
    print("Done.")


if __name__ == "__main__":
    main()
