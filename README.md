# BriefReady

An evidence-first AI-powered project intelligence platform that transforms vague client requests into structured, quote-verified project briefs, surfaces missing requirements and ambiguities, generates targeted clarification questions, and compares scope changes across versions using Google Gemini + deterministic Python verification.

## Demo

Watch BriefReady turn a client request into a reviewed brief, highlight evidence, and compare revisions.


https://github.com/user-attachments/assets/ff262745-c722-4cb3-b6fe-2f1b488125eb




## Repository Structure

```text
briefready/
├── backend/     # FastAPI + SQLAlchemy + Google Gemini (Person 1)
├── frontend/    # Next.js + React + TypeScript UI (Person 2 + Person 3 integration)
└── fixtures/    # Sample verified analysis & scope comparison payloads
```

## Quick Start (Local)

### 1. Start the Backend (FastAPI + Gemini)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy example.env .env
# Edit backend/.env and set GEMINI_API_KEY
uvicorn app.main:app --reload
```
Backend runs at `http://127.0.0.1:8000` (API docs at `http://127.0.0.1:8000/docs`).

### 2. Start the Frontend (Next.js)
```powershell
cd frontend
npm ci
copy .env.local.example .env.local
npm run dev
```
Frontend runs at `http://localhost:3000`.

- When the FastAPI backend is reachable, the header displays **FastAPI + Gemini**, and new projects, revisions, brief edits, question regeneration, and scope comparisons are persisted via the API.
- If the backend is offline, the frontend automatically falls back to **Offline demo** mode with seeded sample projects.

## Verification

### Interactive requirement resolution and database-synced deliverables

Open **Review → Resolve requirement / view decision history** to promote an Unclear or Missing item to Confirmed with a decision note, mark it Out of scope with a reason, or reopen it. Each change records the previous/new status, note, checklist state and timestamp in an audit trail. A decision note is a user-confirmed source, not a fabricated quote from the original request. Original pasted request text and extraction evidence remain intact.

The deliverables checklist for backend projects is stored in PostgreSQL/SQLite. Only confirmed feature/objective items can be completed; excluding or reopening an item clears its completion. Analysis responses expose database IDs, completion, notes, history and readiness, so a fresh browser can reload the same state. The badge becomes Ready once no Unclear or Missing items remain (including when remaining items are explicitly out of scope); an analysis with no requirements remains Draft. Offline demo checklist state is still browser-local and is labeled accordingly.

Requirement decisions, recorded answers and checklist changes automatically synchronize the editable brief. The section inside `<!-- briefready:workspace:start -->` / `<!-- briefready:workspace:end -->` is managed by the workspace. Put free-form notes outside those markers: they survive synchronization. Legacy free-form drafts are retained and receive an authoritative current-workspace section. Saving an older draft merges the latest scope snapshot instead of overwriting newer requirement decisions. Unsaved editor text is retained during background scope updates; saving it refreshes the managed section. Original client request wording is never rewritten.

- `PATCH /api/requirements/{id}` accepts `{ "status": "confirmed", "decision_note": "Client agreed to three pages" }` or `{ "completed": true }` and returns the refreshed analysis and brief. Status may be `confirmed`, `unclear`, `missing` or `out_of_scope`.
- `PATCH /api/questions/{id}` records `{ "content": "pasted client answer" }`, saves the answer against its question, and synchronizes the brief without automatically resolving the linked requirement.
- Both paths require the opaque `database_id` returned by analysis responses, not the version-local `REQ-001` / `Q-001` display code. This prevents collisions across projects/versions. All generated questions are retained, including multiple questions on one requirement.
- `GET /api/projects/{project_id}/brief?version_id={version_id}` reloads the draft for a specific request version.

### Gemini checks of client question replies

In a Gemini-analyzed project, open **Client questions** and paste the client's answer below a question. **Save reply** stores it without assessing it; **Check with Gemini** saves it first, then assesses whether it answers that specific question in the original request's context.

Results are **Answered**, **Partially answered**, **Unanswered**, or **Conflicting**, with an explanation, supporting reply quote, and a follow-up when unresolved. Gemini assessments are advisory: requirements are resolved only by an explicit user decision. Answers and assessments are synchronized into the managed brief section while original request text and free-form brief notes are preserved. Quotes must match the pasted reply; unsupported positive assessments are downgraded. Quote verification establishes provenance, not semantic correctness, so human review remains necessary.

Editing a reply invalidates its old assessment. Failed AI checks keep the saved reply and browser draft for retry. Drafts are scoped to project, analysis/version and question. Existing saved replies block question regeneration to avoid deleting them; add a request revision for a new set of questions. Replies remain attached to their original analysis and are never transferred to another question that reuses the same display ID.

The feature uses the existing `GEMINI_API_KEY`, optional `GEMINI_MODEL`, and `DATABASE_URL`; no new API key is needed. Startup creates `question_replies` and `requirement_events` and adds `decision_note`, `completed` and `resolved_at` to existing `requirements` tables through an additive, repeatable SQLite/PostgreSQL migration. The database role needs CREATE TABLE and ALTER TABLE permission on first deployment. Back up the deployment database before rollout. A persistent database is needed for durable cross-device storage; Vercel's temporary SQLite fallback is not durable. Existing project APIs have no user authentication; this addition does not introduce accounts or per-user access control, and the audit trail records workspace changes without authenticated actor attribution. Use non-sensitive test data until that separate work is complete.

In offline/local demo projects, replies can be drafted locally but AI checks are disabled. Analyze the project with Gemini once the backend is connected to enable checking. Browser storage failures are reported, and empty replies cannot be submitted.

API endpoints:

- `GET /api/analyses/{analysis_id}/questions/{question_code}/reply` — saved reply or null.
- `PUT /api/analyses/{analysis_id}/questions/{question_code}/reply` — save `{ "content": "client reply" }` and clear stale assessments when text changes.
- `POST /api/analyses/{analysis_id}/questions/{question_code}/reply/check` — save and assess the same payload; AI failures return 502 while keeping the reply saved.

Run the new tests without a live API key:

```sh
cd backend
python -m unittest discover -s tests -p 'test_replies.py' -v
python -m unittest discover -s tests -p 'test_resolutions.py' -v
cd ../frontend
npm ci
npm run test:replies
```

API tests mock Gemini. A real Gemini round trip still requires a configured key. For manual acceptance, ask for an exact launch date and try a complete date, a vague answer, an unrelated answer, and contradictory dates. Verify the reason/quote, edit a checked answer, reload, and retry after an API error.

- **Backend offline unit & scope comparison tests:**
  ```powershell
  cd backend
  python -m unittest tests\test_unit.py tests\test_comparison.py -v
  ```
- **Frontend typecheck & production build:**
  ```powershell
  cd frontend
  npm run typecheck
  npm run build
  ```

## Deployment on Vercel (Frontend + FastAPI Backend)

You can deploy **both** `backend/` and `frontend/` on Vercel:

1. **Backend Project on Vercel (`backend/`):**
   - Set **Root Directory** to `backend` (uses `backend/vercel.json`).
   - Add Environment Variables:
     - `GEMINI_API_KEY` = your Gemini API key
     - `GEMINI_MODEL` = `gemini-3.1-flash-lite`
     - `DATABASE_URL` = your Supabase / PostgreSQL connection string (`postgresql://...`). *(If omitted, it falls back to ephemeral `/tmp/briefready.db` on Vercel.)*
2. **Frontend Project on Vercel (`frontend/`):**
   - Set **Root Directory** to `frontend`.
   - Add Environment Variable:
     - `NEXT_PUBLIC_API_URL` = your deployed Vercel backend URL (e.g. `https://briefready-api.vercel.app`)
