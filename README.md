# EduGreet

Agentic AI system for IQ School of Finance (FYP, COMSATS University Islamabad).
This build covers the Exam Preparation module, the Knowledge Base, the WhatsApp pipeline and lead stages
(through a Channel Simulator until the real number is connected), the website, student and staff portals, and the
security and IQSF integration foundations.

## How to run

You need Python 3.10+ and Node.js 18+ (both are already installed on this machine).

1. **Add the Gemini key (optional but recommended).** Open `backend/.env` and paste your key after
   `GEMINI_API_KEY=`. Get one at https://aistudio.google.com/apikey.
   Without a key the system runs in **offline mode**: simpler keyword search and short extracted answers.
2. **If you just added the key,** rebuild the database so the search index uses Gemini embeddings:
   run `reset-demo.ps1` (only needed once after adding or changing the key).
3. **Start everything:** right-click `start-edugreet.ps1` → *Run with PowerShell*.
   Three windows open (mock IQSF API, backend, frontend) and the browser opens http://localhost:5173.

To start from a clean state before a demo, close the windows, run `reset-demo.ps1`, then start again.
With a Gemini key, the reset takes about 3 minutes: the free tier allows 100 embeddings per minute, so
indexing waits between batches. Do it well before the demo, not at the last minute.

### Gemini notes
- Chat model: `gemini-3.5-flash-lite`, with `gemini-3.1-flash-lite` as automatic backup when it is busy.
  Embeddings: `gemini-embedding-001`. Change them in `backend/.env`.
- A question takes about 5–15 seconds (search, answer, then a second pass that checks the answer).
  Time varies with how busy Google's free tier is.
- If Gemini is unavailable during a question, the system falls back to offline answers instead of failing.
- The free tier may let Google use what is sent to improve its products. That is fine for public website
  data and test students; do not send real student data on the free tier.

## Test accounts (development only)

| Who | Login | Password | What it shows |
|---|---|---|---|
| Admin | `admin` (Staff tab) | `Admin@12345` | Everything, including audit log and users |
| Staff | `staff1` (Staff tab) | `Staff@12345` | Admissions department: leads, applicants, conversations, escalations, gaps |
| Staff | `accounts1` (Staff tab) | `Staff@12345` | Accounts department: payments, reconciliation, fee adjustments |
| Staff | `academics1` (Staff tab) | `Staff@12345` | Academics department: knowledge gaps, exam-prep reports |
| Staff | `support1` (Staff tab) | `Staff@12345` | Student Support department: student records, escalations |
| Student | `IQSF-24-1001` | `Test@1001` | Enrolled in CAF-01 and CAF-08 |
| Student | `IQSF-24-1002` | `Test@1002` | Enrolled in CAF-01 only |
| Student | `IQSF-24-1003` | `Test@1003` | Enrolled in CAF-02 (no material yet) |
| Student | `IQSF-24-1004` | `Test@1004` | CAF-08 withdrawn (no access) |
| Student | `IQSF-24-1005` | `Test@1005` | No courses |
| Student | `IQSF-24-1006` | `Test@1006` | Enrolled in CAF-01 and CAF-08 |
| Student | `IQSF-24-1007` | `Test@1007` | Enrolled in CAF-01 and CAF-08 |

Student accounts live in the **mock IQSF system** (`backend/data/mock_iqsf_students.csv`), not in EduGreet.
EduGreet checks the password with IQSF and never stores it.

## What is built, by module

| Module | Built now |
|---|---|
| 5. Exam Preparation | Exam Assistant with saved chats filed under each course, answers that stream as they are written, live progress steps, follow-up questions and 10-message memory; two answer modes (Quick answer, Explain simply); tables for comparisons and journal entries, numbered steps for calculations; answers that know the student ("what should I study today?" uses their plan, tests and practice, and weak chapters get a practice link); Mark my answer (105 written questions from the notes or the student's own question: score, marks per point, tips and a model answer); per-course knowledge stores (CAF-01, CAF-08), supervisor routing to the right course, hybrid search, query rewrite when retrieval is weak, answer check that removes unsupported sentences. My Study Path per course: chapter notes, practice (question bank + Gemini-generated), timed chapter tests with unlimited attempts, redo/revise/move-on recommendations, and a weekly plan that updates itself |
| 4. Knowledge Base | 169 documents (about 50,000 words) from a crawl of iqsf.pk: course and bundle sheets, full page text, 96 FAQs and 19 blog posts. Where the page fee and the checkout fee differ, answers give both and ask the person to confirm on WhatsApp. Each document has its source page and "unconfirmed" status; each with source page and "unconfirmed" status; confidence score; low-confidence questions saved as knowledge gaps; gap report grouped by theme; staff approval adds answers to the knowledge base |
| 6. Platform | Public EduGreet website (home, features, how it works, partners with IQSF and its 21 CA courses, EduGreet FAQs), login with Student/Staff toggle, student portal (dashboard, assistant, study path) |
| Staff portal (M3-M11) | Conversation dashboard (voice + WhatsApp, search/filter, transcripts, department scoping); leads, applicants and students with lifecycle stages, interaction history, update and PDF/CSV export; escalation queue with WhatsApp reply and voice take-over, plus pending actions; knowledge-gap reports with propose-then-approve; analytics (inquiry volume, admission funnel, channel usage, response performance); admissions, exam-prep and payment reports with PDF/CSV export and scheduled delivery to entitled roles; fee ledger, payment states, refunds, fee adjustments and Neem reconciliation (mock); audit log viewer with filters; users, roles, department access, editable permission matrix, system configuration and monitoring alerts. These screens start empty except for the 7 students synced from the mock IQSF API; `LOAD_DEMO_DATA=true` loads fictional data (`backend/app/demo_data.py`) for the automated tests only |
| 7. Security | 3 roles with an editable permission matrix (view/create/update/approve/export per resource) and department access, hashed staff passwords, login tokens, students limited to their own courses, tamper-evident audit log with an integrity check |
| 8. IQSF Integration | Mock Empirica API, sign-in check through IQSF, student/enrolment sync, retry and fallback to cached data when IQSF is down, integration log |
| 1 & 2. Channels and Orchestration (partial) | WhatsApp pipeline (`app/whatsapp_agent.py`), used by the Channel Simulator and by a ready Meta webhook: message normalisation, sender identified by phone (student, applicant, lead; a new number becomes a lead), 10-message conversation memory, intent detection, permission check on the proposed action, knowledge base answer or escalation to staff (low-confidence answers also become knowledge gaps). Staff replies from Escalations appear in the simulator, and the AI stays quiet while staff handle a chat. Knowledge Gaps can ask the AI to draft a fix from staff replies and the knowledge base. Leads move through their stages on their own (`app/lifecycle.py`): staff reply or a follow-up makes them Contacted; asking how to enrol or sharing a qualification makes them Qualified; saying not interested, or no reply after 2 automatic follow-ups (timings in Settings), makes them Lost; when the IQSF sync lists them as a student, the same record becomes Enrolled and duplicates are merged. Each change is written to the record's history with the reason. To connect the real WhatsApp number later, fill the `WHATSAPP_*` values in `backend/.env` (see `app/integrations/whatsapp.py`) |

Not yet built (next phases): real voice calls and WhatsApp number (the Channel Simulator stands in), BERT NER and OCR, the live Neem payment API (a mock transaction table stands in).

## Data used

- **Website data:** `backend/data/website/` (pages, courses, FAQs, institute details, blog, and `checks.json`
  with 66 conflicts on the site, gaps and 60 test questions), from a crawl of iqsf.pk on 12 Dec 2026. Load it with
  `.venv\Scripts\python scripts\load_website_kb.py` from `backend` (add `--dry-run` to only preview), then restart the
  backend; staff-approved answers are kept. Everything is marked as unconfirmed until IQSF sends its own data.
  The old `website_kb.json` and `scripts/build_website_kb.py` are kept only for reference.
- **Study material (CAF-01, CAF-08):** `backend/data/course_material/`, one file per chapter, following the
  ICAP Spring 2027 syllabus. Labelled "Study note" until IQSF checks it. After editing a file, run
  `.venv\Scripts\python -m scripts.load_material` from `backend` and restart the backend; students' work is
  kept. `backend/data/pilot/` holds the first sample notes, still searchable for topics outside that syllabus.
- **Courses:** `backend/data/courses.json` (27 courses and 5 bundles, rewritten by `load_website_kb.py`).

## Folder map

```
backend/
  app/
    main.py              starts the API
    config.py            settings from .env
    models.py            database tables
    security.py          login tokens, roles, permission matrix
    audit.py             tamper-evident audit log
    llm.py               Gemini wrapper + offline fallback
    retrieval/engine.py  shared search and answer engine (Modules 4 and 5)
    exam.py              routing, mastery, practice, study plan (Module 5)
    chat.py              Exam Assistant chats, memory and answer modes
    marking.py           Mark my answer
    student_profile.py   what the assistant knows about each student
    whatsapp_agent.py    WhatsApp pipeline: identify sender, intent, answer or escalate
    contacts.py          phone numbers and matching them to records
    lifecycle.py         automatic lead stages and follow-ups
    records.py           leads, applicants, students, merging duplicates
    kb_fixes.py          AI-drafted fixes for knowledge gaps
    integrations/iqsf_client.py   the only file that talks to IQSF (Module 8)
    integrations/whatsapp.py      simulator now, Meta WhatsApp Cloud API later
    routers/             API endpoints (auth, public, student, staff, admin, channels)
  mock_iqsf/app.py       mock IQSF / Empirica API
  data/                  courses, website data, pilot content, test students
  scripts/seed.py        builds the database
  scripts/load_website_kb.py   loads the website knowledge base
  scripts/load_material.py     loads the CAF-01 and CAF-08 study material
  scripts/smoke_test.py  end-to-end test (run on a fresh database)
frontend/src/
  pages/public/          home, courses, FAQs, login
  pages/student/         dashboard, assistant, mark my answer, study path, chapters
  pages/staff/           conversations, records, escalations, gaps, channel simulator, analytics,
                         reports, payments, audit, users and settings
```

## Testing

With all servers running on a fresh database:

```
cd backend
.venv\Scripts\python scripts\smoke_test.py
```

It checks 86 things: logins, role limits, course access, answers, low-confidence gaps, practice, study path (live plan generation) and chapter tests,
knowledge base, WhatsApp routing, escalations and voice take-over, conversations and records with department scoping, exports, analytics,
WhatsApp sender identification, memory and staff replies, AI gap fixes, lead stages and follow-ups,
reports and scheduled delivery, payments, refunds and reconciliation, permission-matrix changes, IQSF outage fallback and the audit log integrity.

## Database (PostgreSQL)

Put the password of the PostgreSQL user `postgres` in `backend/.env` as `POSTGRES_PASSWORD`, then run once
from the `backend` folder: `.venv\Scripts\python -m scripts.migrate_to_postgres`. It creates the `edugreet`
database and copies everything from the old SQLite file, which it never changes. With the password left
empty, the app uses the SQLite file instead. View the tables in pgAdmin under Databases > edugreet.
Docker and pgvector come later.
