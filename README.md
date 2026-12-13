# BriefReady

**BriefReady** is an evidence-first, AI-powered project intelligence platform. It turns raw, vague client requests into structured, quote-verified project briefs—highlighting missing requirements, flagging ambiguities, generating targeted clarification questions, and comparing scope changes across revisions.

---

## Demo

Watch BriefReady turn a client request into a reviewed brief, highlight source evidence, and compare revisions:

https://github.com/user-attachments/assets/ff262745-c722-4cb3-b6fe-2f1b488125eb

---

## Key Features

- **Quote-Verified Requirements** — Breaks client messages into structured items (**Confirmed**, **Unclear**, **Missing**) backed by deterministic Python verification and exact quote highlighting.
- **Ambiguity & Gap Detection** — Surfaces vague wording and missing details early, with AI-generated clarification questions you can regenerate or send to the client.
- **Scope Comparison** — Diffs any two versions of a brief to clearly show what was **Added**, **Changed**, or **Removed** across revisions.
- **FastAPI + Gemini with Offline Fallback** — Connects to the FastAPI + Google Gemini backend when available, and automatically falls back to **Offline demo** mode with seeded sample projects if the backend is unreachable.
- **Auth & Encrypted Storage** — Supports JWT authentication, bcrypt password hashing, and Fernet field encryption with SQLite (local) or PostgreSQL / Supabase (production).

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | Next.js 16, React 19, TypeScript, `@fontsource` |
| **Backend** | FastAPI, SQLAlchemy, Pydantic, Google Gemini (`google-genai`) |
| **Auth & Security** | PyJWT, `bcrypt`, `cryptography` (Fernet) |
| **Database** | SQLite (local default) / PostgreSQL (via `psycopg` / `psycopg2-binary`) |
| **Deployment** | Vercel (`vercel.json` multi-service config for `frontend/` + `backend/`) |

---

## Repository Structure

```text
briefready/
├── backend/       # FastAPI + SQLAlchemy + Google Gemini API & deterministic verifier
├── frontend/      # Next.js + React + TypeScript web app
├── fixtures/      # Sample verified analysis & scope comparison JSON payloads
└── vercel.json    # Multi-service Vercel routing for frontend & backend
```

---

## Quick Start (Local)

### 1. Start the Backend (FastAPI + Gemini)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy example.env .env
```

Open `backend/.env` and set your `GEMINI_API_KEY` (and update `JWT_SECRET_KEY` / `FIELD_ENCRYPTION_KEY` as needed). Then start the server:

```powershell
uvicorn app.main:app --reload
```

- **API:** `http://127.0.0.1:8000`
- **Interactive Docs (Swagger):** `http://127.0.0.1:8000/docs`

### 2. Start the Frontend (Next.js)

In a new terminal:

```powershell
cd frontend
npm ci
copy .env.local.example .env.local
npm run dev
```

- **App:** `http://localhost:3000`

> **Backend status indicator:** When the FastAPI backend is reachable, the header displays **FastAPI + Gemini** and all projects, revisions, brief edits, question regeneration, and scope comparisons persist via the API. If the backend is offline, it automatically switches to **Offline demo** mode.

---

## Running Tests & Checks

### Backend (Offline Unit & Scope Comparison Tests)

```powershell
cd backend
python -m unittest tests\test_unit.py tests\test_comparison.py -v
```

### Frontend (Typecheck, Build & Standalone Demo)

```powershell
cd frontend
npm run typecheck
npm run build
```

You can also bundle the frontend into a single offline HTML file:

```powershell
cd frontend
npm run demo
```

---

## Deployment on Vercel

You can deploy both `backend/` and `frontend/` on Vercel (either using the root `vercel.json` or as two separate Vercel projects):

1. **Backend (`backend/`)**
   - Set **Root Directory** to `backend` (uses `backend/vercel.json`).
   - Add environment variables:
     - `GEMINI_API_KEY` — your Google Gemini API key
     - `GEMINI_MODEL` — e.g. `gemini-3.1-flash-lite`
     - `DATABASE_URL` — your PostgreSQL / Supabase connection string (`postgresql://...`). *If omitted, falls back to ephemeral `/tmp/briefready.db` on Vercel.*
     - `JWT_SECRET_KEY` & `FIELD_ENCRYPTION_KEY` — production secrets

2. **Frontend (`frontend/`)**
   - Set **Root Directory** to `frontend`.
   - Add environment variable:
     - `NEXT_PUBLIC_API_URL` — your deployed backend URL (e.g. `https://briefready-api.vercel.app`)

---

## License

See [LICENSE](LICENSE) for details.
