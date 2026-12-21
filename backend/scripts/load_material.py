"""Load (or reload) the CAF study material into the database. Students' work is kept.

Usage (from the backend folder):
    .venv/Scripts/python -m scripts.load_material            every course in data/course_material
    .venv/Scripts/python -m scripts.load_material CAF-06     one course
Restart the backend afterwards.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import material  # noqa: E402
from app.audit import audit  # noqa: E402
from app.database import SessionLocal  # noqa: E402

if __name__ == "__main__":
    with SessionLocal() as db:
        for code in sys.argv[1:] or material.course_codes():
            r = material.load_course(db, code)
            audit(db, None, "course_material_loaded", code, detail=r)
            db.commit()
            print(code, r)
