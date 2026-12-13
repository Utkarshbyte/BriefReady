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
