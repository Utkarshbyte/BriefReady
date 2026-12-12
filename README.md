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

### Client question replies

In a Gemini-analyzed project, open **Client questions** and paste the client's answer below a question. **Save reply** stores it without assessing it; **Check with Gemini** saves it first, then assesses whether it answers that specific question in the original request's context.

Results are **Answered**, **Partially answered**, **Unanswered**, or **Conflicting**, with an explanation, supporting reply quote, and a follow-up when unresolved. This is advisory: no original requirements, request text, or edited brief is automatically changed. Quotes must match the pasted reply; unsupported positive assessments are downgraded. Quote verification establishes provenance, not semantic correctness, so human review remains necessary.

Editing a reply invalidates its old assessment. Failed AI checks keep the saved reply and browser draft for retry. Drafts are scoped to project, analysis/version and question. Existing saved replies block question regeneration to avoid deleting them; add a request revision for a new set of questions. Replies remain attached to their original analysis and are never transferred to another question that reuses the same display ID.

The feature uses the existing `GEMINI_API_KEY`, optional `GEMINI_MODEL`, and `DATABASE_URL`; no new API key is needed. Startup creates a new `question_replies` table through the existing database initialization, without altering existing tables. The database role needs CREATE TABLE permission on first deployment. A persistent database is needed for durable server-side storage. Existing project APIs have no user authentication; this addition does not introduce accounts or per-user access control. Use non-sensitive test replies until that separate work is complete.

In offline/local demo projects, replies can be drafted locally but AI checks are disabled. Analyze the project with Gemini once the backend is connected to enable checking. Browser storage failures are reported, and empty replies cannot be submitted.

API endpoints:

- `GET /api/analyses/{analysis_id}/questions/{question_code}/reply` — saved reply or null.
- `PUT /api/analyses/{analysis_id}/questions/{question_code}/reply` — save `{ "content": "client reply" }` and clear stale assessments when text changes.
- `POST /api/analyses/{analysis_id}/questions/{question_code}/reply/check` — save and assess the same payload; AI failures return 502 while keeping the reply saved.

Run the new tests without a live API key:

```sh
cd backend
python -m unittest discover -s tests -p 'test_replies.py' -v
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
