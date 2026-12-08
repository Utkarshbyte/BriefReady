# BriefReady — Backend & Scope Intelligence

> *From vague client requests to verified project scope.*

**BriefReady** is an evidence-first AI project intelligence and scope management backend. It transforms informal, messy client messages into structured, quote-verified project briefs, surfaces ambiguities and missing decisions, generates targeted clarification questions, and compares revised client requests across versions by requirement meaning.

**Core Engineering Principle:** The LLM proposes interpretations; deterministic Python validates schemas, verifies verbatim evidence offsets, and enforces business rules.

---

## Tech Stack

- **API Framework:** FastAPI + Uvicorn
- **Validation & Contracts:** Pydantic v2
- **Database:** SQLAlchemy + SQLite (`briefready.db` locally; PostgreSQL-ready via `DATABASE_URL`)
- **AI Provider:** Google Gemini (`google-genai`) with structured JSON outputs, bounded retries, and automatic model fallback
- **Testing:** Python `unittest` + FastAPI `TestClient`

---

## Project Structure (Current Build)

```text
BriefReady/
├── backend/
│   ├── app/
│   │   ├── main.py                      # FastAPI entry point, CORS, DB init, /health
│   │   ├── ai/
│   │   │   ├── provider.py              # GeminiProvider adapter (retries, timeouts, fallback)
│   │   │   └── prompts/
│   │   │       ├── extract_requirements.txt
│   │   │       ├── generate_questions.txt
│   │   │       ├── compare_scope.txt
│   │   │       └── assess_impact.txt
│   │   ├── api/routes/
│   │   │   ├── workspace.py             # Projects, versions, analysis, questions, briefs
│   │   │   └── comparisons.py           # Scope comparison endpoints
│   │   ├── db/
│   │   │   └── database.py              # SQLAlchemy engine & session management
│   │   ├── models/
│   │   │   └── entities.py              # Project, RequestVersion, Analysis, Requirement, Question, Brief, ScopeComparison, ScopeChange
│   │   ├── schemas/
│   │   │   └── analysis.py              # Frozen Pydantic API contracts & LLM output schemas
│   │   └── services/
│   │       ├── analysis_service.py      # Orchestrates extraction, validation, persistence
│   │       ├── evidence_validator.py    # Deterministic exact-quote & character-offset verification
│   │       ├── brief_builder.py         # Generates structured Markdown project briefs
│   │       ├── scope_comparator.py      # Two-stage v1 vs v2 requirement comparison engine
│   │       └── impact_assessor.py       # Advisory impact notes for Added/Modified items
│   ├── tests/
│   │   ├── test_unit.py                 # Offline unit tests (evidence validator, briefs, questions, API)
│   │   ├── test_comparison.py           # Offline unit & API tests for scope comparison
│   │   └── test_smoke.py                # Live end-to-end Gemini + SQLite smoke test
│   ├── example.env                      # Environment variable template
│   └── requirements.txt
└── fixtures/
    ├── live_smoke_analysis.json         # Sample verified analysis output for frontend/QA
    └── live_smoke_comparison.json       # Sample verified v1 vs v2 scope diff for frontend/QA
```

---

## What Has Been Built & How Each Part Is Used

### 1. Immutable Request Versioning & Project Workspace
- **Purpose:** Keeps every raw client message immutable (`RequestVersion`) under a `Project` workspace so historical evidence and edits never corrupt original requests.
- **Files:** `entities.py`, `workspace.py`

### 2. Evidence-First Requirement Extraction
- **Purpose:** Wraps untrusted client text in `<client_request>` tags to prevent prompt injection, calls Gemini for structured requirements, and classifies each item as:
  - `confirmed` — explicitly stated and clear
  - `unclear` — vague, subjective, or contradictory
  - `missing` — critical project decision omitted (e.g., deadline, hosting, roles)
- **Files:** `provider.py`, `extract_requirements.txt`, `analysis_service.py`

### 3. Deterministic Evidence Validator
- **Purpose:** Prevents hallucinated citations. Checks every `source_quote` verbatim against the original `RequestVersion.original_text`, computes exact `[start, end]` character offsets, flags repeated phrases (`multiple_matches`), clears quotes on `missing` items, and downgrades unverified `confirmed` items to `unclear`.
- **Files:** `evidence_validator.py`

### 4. Clarification Questions & Editable Project Brief
- **Purpose:** Generates prioritized client questions (`high`, `medium`, `low`) linked to unresolved requirements (`unclear`/`missing`), and builds an editable Markdown brief separated from immutable AI records.
- **Files:** `generate_questions.txt`, `brief_builder.py`, `workspace.py`

### 5. Scope Comparison Engine & Advisory Impact Assessment
- **Purpose:** Compares two analyzed request versions (`v1` vs `v2`) by requirement meaning rather than raw text diffs:
  1. **Deterministic matching** (title, quote, token overlap, numeric constraints, category) with strict 1-to-1 match uniqueness.
  2. **Semantic resolution** via Gemini only for uncertain candidate pairs (falling back to `needs_review` if offline/uncertain).
  3. **Five change classifications:** `added`, `modified`, `unchanged`, `no_longer_mentioned` (never inferred as cancelled), and `needs_review`.
  4. **Advisory impact notes** on `added` and `modified` items (without inventing prices or delivery dates).
- **Files:** `scope_comparator.py`, `impact_assessor.py`, `comparisons.py`, `compare_scope.txt`, `assess_impact.txt`

---

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Service health check |
| `POST` | `/api/projects` | Create a new project |
| `GET` | `/api/projects` | List all projects |
| `GET` | `/api/projects/{project_id}` | Get project details and ordered versions |
| `DELETE` | `/api/projects/{project_id}` | Delete project and all associated records |
| `GET` | `/api/projects/{project_id}/versions` | List request versions for a project |
| `POST` | `/api/projects/{project_id}/versions` | Add an immutable client request version |
| `POST` | `/api/versions/{version_id}/analyze` | Run Gemini extraction + evidence verification |
| `GET` | `/api/versions/{version_id}/analysis` | Retrieve latest saved analysis for a version |
| `POST` | `/api/analyses/{analysis_id}/questions` | Regenerate clarification questions for unresolved items |
| `POST` | `/api/projects/{project_id}/brief` | Generate a Markdown brief from an analyzed version |
| `GET` | `/api/projects/{project_id}/brief` | Retrieve the latest project brief |
| `PATCH` | `/api/briefs/{brief_id}` | Save user edits to a brief |
| `POST` | `/api/projects/{project_id}/comparisons` | Compare two analyzed versions (`old_version_id` vs `new_version_id`) |
| `GET` | `/api/projects/{project_id}/comparisons` | List all comparisons for a project |
| `GET` | `/api/comparisons/{comparison_id}` | Retrieve a saved scope comparison |

---

## Local Setup & Running

1. **Create and activate a virtual environment inside `backend/`:**
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   pip install httpx
   ```

2. **Configure environment variables:**
   Copy `backend/example.env` to `backend/.env` and set your key:
   ```env
   GEMINI_API_KEY=your_actual_gemini_api_key
   GEMINI_MODEL=gemini-4-hydrogen
   DATABASE_URL=sqlite:///./briefready.db
   ```

3. **Start the API server:**
   ```powershell
   uvicorn app.main:app --reload
   ```
   Interactive API docs (Swagger UI): `http://127.0.0.1:8000/docs`

---

## Running Tests

- **Offline unit & scope comparison tests (no API calls):**
  ```powershell
  python -m unittest tests\test_unit.py tests\test_comparison.py -v
  ```

- **Live end-to-end smoke test (tests real Gemini extraction, evidence offsets, SQLite, v1 vs v2 comparison, and updates `fixtures/`):**
  ```powershell
  python -u tests\test_smoke.py
  ```
