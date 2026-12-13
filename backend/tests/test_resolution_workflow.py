import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from pypdf import PdfReader
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient

from app.core.security import decrypt_text
from app.db.database import Base, get_db, migrate_db
from app.main import app
from app.schemas.analysis import (
    LLMExtractionResult,
    LLMQuestionGenerationResult,
    LLMQuestionItem,
    LLMRequirementItem,
    LLMStandaloneQuestionItem,
)


class TestLegacyMigrations(unittest.TestCase):
    def test_idempotent_legacy_sqlite_migration_preserves_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "legacy.db"
            eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
            try:
                with eng.begin() as conn:
                    conn.execute(text("CREATE TABLE users (id VARCHAR PRIMARY KEY, email VARCHAR UNIQUE, password_hash VARCHAR, created_at DATETIME)"))
                    conn.execute(text("CREATE TABLE projects (id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, created_at DATETIME)"))
                    conn.execute(text("CREATE TABLE request_versions (id VARCHAR PRIMARY KEY, project_id VARCHAR NOT NULL, version_number INTEGER NOT NULL, original_text TEXT NOT NULL, created_at DATETIME)"))
                    conn.execute(text("CREATE TABLE analyses (id VARCHAR PRIMARY KEY, version_id VARCHAR NOT NULL, status VARCHAR NOT NULL, model_name VARCHAR NOT NULL, project_name VARCHAR, created_at DATETIME)"))
                    conn.execute(text("CREATE TABLE requirements (id VARCHAR PRIMARY KEY, code VARCHAR NOT NULL, analysis_id VARCHAR NOT NULL, title VARCHAR NOT NULL, category VARCHAR NOT NULL, status VARCHAR NOT NULL, source_quote TEXT, evidence_verified BOOLEAN NOT NULL DEFAULT 0, evidence_spans_json TEXT NOT NULL DEFAULT '[]', reason TEXT)"))
                    conn.execute(text("CREATE TABLE questions (id VARCHAR PRIMARY KEY, code VARCHAR NOT NULL, analysis_id VARCHAR NOT NULL, requirement_code VARCHAR NOT NULL, question TEXT NOT NULL, priority VARCHAR NOT NULL)"))
                    conn.execute(text("CREATE TABLE briefs (id VARCHAR PRIMARY KEY, project_id VARCHAR NOT NULL, version_id VARCHAR, content TEXT NOT NULL, updated_at DATETIME)"))

                    conn.execute(text("INSERT INTO projects (id, name) VALUES ('proj_leg1', 'Legacy Project')"))
                    conn.execute(text("INSERT INTO request_versions (id, project_id, version_number, original_text) VALUES ('ver_leg1', 'proj_leg1', 1, 'Legacy client wording')"))
                    conn.execute(text("INSERT INTO analyses (id, version_id, status, model_name) VALUES ('anl_leg1', 'ver_leg1', 'completed', 'gemini')"))
                    conn.execute(text("INSERT INTO requirements (id, code, analysis_id, title, category, status, source_quote, evidence_verified, evidence_spans_json) VALUES ('rdb_leg1', 'REQ-001', 'anl_leg1', 'Login', 'feature', 'confirmed', 'login', 1, '[]')"))
                    conn.execute(text("INSERT INTO questions (id, code, analysis_id, requirement_code, question, priority) VALUES ('qdb_leg1', 'Q-001', 'anl_leg1', 'REQ-001', 'SSO needed?', 'high')"))
                    conn.execute(text("INSERT INTO briefs (id, project_id, version_id, content) VALUES ('brf_leg1', 'proj_leg1', 'ver_leg1', '# Legacy Brief')"))

                # Run migration twice to prove idempotency
                migrate_db(eng)
                migrate_db(eng)

                insp = inspect(eng)
                req_cols = {c["name"] for c in insp.get_columns("requirements")}
                q_cols = {c["name"] for c in insp.get_columns("questions")}
                brf_cols = {c["name"] for c in insp.get_columns("briefs")}
                proj_cols = {c["name"] for c in insp.get_columns("projects")}

                self.assertIn("user_id", proj_cols)
                self.assertTrue({"decision_note", "resolved_at", "manually_confirmed", "deliverable_checked"}.issubset(req_cols))
                self.assertTrue({"answer", "answered_at"}.issubset(q_cols))
                self.assertIn("version", brf_cols)

                with eng.connect() as conn:
                    req_row = conn.execute(
                        text("SELECT title, decision_note, manually_confirmed, deliverable_checked FROM requirements WHERE id='rdb_leg1'")
                    ).fetchone()
                    self.assertEqual(req_row[0], "Login")
                    self.assertIsNone(req_row[1])
                    self.assertEqual(req_row[2], 0)
                    self.assertEqual(req_row[3], 0)

                    q_row = conn.execute(
                        text("SELECT question, answer, answered_at FROM questions WHERE id='qdb_leg1'")
                    ).fetchone()
                    self.assertEqual(q_row[0], "SSO needed?")
                    self.assertIsNone(q_row[1])
                    self.assertIsNone(q_row[2])

                    brf_row = conn.execute(
                        text("SELECT content, version FROM briefs WHERE id='brf_leg1'")
                    ).fetchone()
                    self.assertTrue(brf_row[0].startswith("gAAAA"))
                    self.assertEqual(decrypt_text(brf_row[0]), "# Legacy Brief")
                    self.assertEqual(brf_row[1], 1)

                    ver_raw = conn.execute(
                        text("SELECT original_text FROM request_versions WHERE id='ver_leg1'")
                    ).scalar_one()
                    self.assertEqual(decrypt_text(ver_raw), "Legacy client wording")
            finally:
                eng.dispose()


class TestRequirementResolutionWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        Base.metadata.create_all(bind=self.engine)

        def override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

        reg_a = self.client.post(
            "/api/auth/register",
            json={"email": "res-alice@example.com", "password": "strongpassword123"},
        )
        self.assertEqual(reg_a.status_code, 201, reg_a.text)
        self.headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

        reg_b = self.client.post(
            "/api/auth/register",
            json={"email": "res-bob@example.com", "password": "strongpassword123"},
        )
        self.assertEqual(reg_b.status_code, 201, reg_b.text)
        self.headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
        self.client.cookies.clear()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _create_analyzed_project(
        self,
        headers: dict,
        name: str = "Resolution Portal",
        source_text: str = "Build email login and a super fast analytics dashboard for customers.",
        llm_output: LLMExtractionResult | None = None,
    ) -> tuple[dict, dict, dict, dict]:
        proj = self.client.post("/api/projects", json={"name": name}, headers=headers).json()
        ver = self.client.post(
            f"/api/projects/{proj['id']}/versions",
            json={"original_text": source_text},
            headers=headers,
        ).json()

        payload = llm_output or LLMExtractionResult(
            project_name=name,
            requirements=[
                LLMRequirementItem(
                    title="Email login",
                    category="feature",
                    status="confirmed",
                    source_quote="email login",
                    reason=None,
                ),
                LLMRequirementItem(
                    title="Analytics dashboard",
                    category="feature",
                    status="unclear",
                    source_quote="analytics dashboard",
                    reason="Charts vs table format not specified.",
                ),
                LLMRequirementItem(
                    title="Fast dashboard performance",
                    category="constraint",
                    status="unclear",
                    source_quote="super fast",
                    reason="No latency target provided.",
                ),
                LLMRequirementItem(
                    title="Launch deadline",
                    category="deadline",
                    status="missing",
                    source_quote=None,
                    reason="No target launch date mentioned.",
                ),
            ],
            questions=[
                LLMQuestionItem(
                    requirement_index=1,
                    question="Which metrics should appear on the analytics dashboard?",
                    priority="high",
                ),
                LLMQuestionItem(
                    requirement_index=1,
                    question="Should dashboard reports be exportable as CSV?",
                    priority="medium",
                ),
                LLMQuestionItem(
                    requirement_index=3,
                    question="What is the target launch date?",
                    priority="high",
                ),
            ],
        )

        with patch("app.services.analysis_service.GeminiProvider") as MockProvider:
            inst = MockProvider.return_value
            inst.last_used_model = "mock-gemini"
            inst.extract_requirements.return_value = payload
            anl_res = self.client.post(f"/api/versions/{ver['id']}/analyze", json={}, headers=headers)
            self.assertEqual(anl_res.status_code, 200, anl_res.text)
            analysis = anl_res.json()

        brief_res = self.client.post(
            f"/api/projects/{proj['id']}/brief",
            json={"version_id": ver["id"]},
            headers=headers,
        )
        self.assertEqual(brief_res.status_code, 200, brief_res.text)
        brief = brief_res.json()
        return proj, ver, analysis, brief

    def test_auth_isolation_and_unique_db_ids(self) -> None:
        _, _, analysis, _ = self._create_analyzed_project(self.headers_a)
        req_db_id = analysis["requirements"][1]["db_id"]
        q_db_id = analysis["questions"][0]["db_id"]

        self.assertTrue(req_db_id.startswith("rdb_"))
        self.assertTrue(q_db_id.startswith("qdb_"))

        # Unauthenticated rejected with 401
        self.assertEqual(
            self.client.patch(f"/api/requirements/{req_db_id}", json={"status": "out_of_scope"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.patch(f"/api/questions/{q_db_id}", json={"answer": "Unauth"}).status_code,
            401,
        )

        # User B blocked with 404 even with globally unique DB ID
        self.assertEqual(
            self.client.patch(
                f"/api/requirements/{req_db_id}",
                json={"status": "out_of_scope"},
                headers=self.headers_b,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/questions/{q_db_id}",
                json={"answer": "Hijack"},
                headers=self.headers_b,
            ).status_code,
            404,
        )

        # Repeating display codes (REQ-001 / Q-001) rejected with 404
        self.assertEqual(
            self.client.patch(
                "/api/requirements/REQ-001",
                json={"deliverable_checked": True},
                headers=self.headers_a,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch(
                "/api/questions/Q-001",
                json={"answer": "nope"},
                headers=self.headers_a,
            ).status_code,
            404,
        )

    def test_resolution_evidence_integrity_deliverables_and_readiness(self) -> None:
        source_text = "Build email login and a super fast analytics dashboard for customers."
        proj, ver, analysis, _ = self._create_analyzed_project(self.headers_a, source_text=source_text)
        reqs = {r["id"]: r for r in analysis["requirements"]}

        self.assertEqual(analysis["readiness"], "review")
        self.assertTrue(reqs["REQ-001"]["deliverable_eligible"])
        self.assertFalse(reqs["REQ-002"]["deliverable_eligible"])
        self.assertFalse(reqs["REQ-003"]["deliverable_eligible"])

        # Cannot promote unclear/missing without decision_note
        no_note = self.client.patch(
            f"/api/requirements/{reqs['REQ-002']['db_id']}",
            json={"status": "confirmed", "decision_note": "   "},
            headers=self.headers_a,
        )
        self.assertEqual(no_note.status_code, 400)

        # Cannot check deliverable on unconfirmed or non-feature/objective requirement
        self.assertEqual(
            self.client.patch(
                f"/api/requirements/{reqs['REQ-002']['db_id']}",
                json={"deliverable_checked": True},
                headers=self.headers_a,
            ).status_code,
            400,
        )

        # Promote REQ-002 (feature) with decision note; preserve original evidence
        orig_quote = reqs["REQ-002"]["source_quote"]
        orig_verified = reqs["REQ-002"]["evidence_verified"]
        orig_spans = reqs["REQ-002"]["evidence_spans"]

        prom2 = self.client.patch(
            f"/api/requirements/{reqs['REQ-002']['db_id']}",
            json={"status": "confirmed", "decision_note": "Include sales charts and KPI cards."},
            headers=self.headers_a,
        )
        self.assertEqual(prom2.status_code, 200, prom2.text)
        r2 = prom2.json()["requirement"]
        self.assertEqual(r2["status"], "confirmed")
        self.assertTrue(r2["manually_confirmed"])
        self.assertIsNotNone(r2["resolved_at"])
        self.assertEqual(r2["source_quote"], orig_quote)
        self.assertEqual(r2["evidence_verified"], orig_verified)
        self.assertEqual(r2["evidence_spans"], orig_spans)
        self.assertTrue(r2["deliverable_eligible"])
        self.assertEqual(prom2.json()["readiness"], "review")

        # Toggle deliverable checklist on newly promoted feature and verify DB persistence
        chk = self.client.patch(
            f"/api/requirements/{reqs['REQ-002']['db_id']}",
            json={"deliverable_checked": True},
            headers=self.headers_a,
        )
        self.assertEqual(chk.status_code, 200, chk.text)
        self.assertTrue(chk.json()["requirement"]["deliverable_checked"])

        reloaded = self.client.get(f"/api/versions/{ver['id']}/analysis", headers=self.headers_a).json()
        reloaded_r2 = next(r for r in reloaded["requirements"] if r["id"] == "REQ-002")
        self.assertTrue(reloaded_r2["deliverable_checked"])

        # Promote REQ-003 (constraint): still NOT eligible for deliverables checklist
        prom3 = self.client.patch(
            f"/api/requirements/{reqs['REQ-003']['db_id']}",
            json={"status": "confirmed", "decision_note": "Dashboard p95 load under 1.5s."},
            headers=self.headers_a,
        )
        self.assertEqual(prom3.status_code, 200, prom3.text)
        self.assertFalse(prom3.json()["requirement"]["deliverable_eligible"])
        self.assertEqual(
            self.client.patch(
                f"/api/requirements/{reqs['REQ-003']['db_id']}",
                json={"deliverable_checked": True},
                headers=self.headers_a,
            ).status_code,
            400,
        )

        # Mark REQ-004 (missing deadline) as out_of_scope -> readiness flips to "ready"!
        oos = self.client.patch(
            f"/api/requirements/{reqs['REQ-004']['db_id']}",
            json={"status": "out_of_scope", "decision_note": "Date deferred to Phase 2 planning."},
            headers=self.headers_a,
        )
        self.assertEqual(oos.status_code, 200, oos.text)
        self.assertEqual(oos.json()["summary"]["out_of_scope"], 1)
        self.assertEqual(oos.json()["summary"]["missing"], 0)
        self.assertEqual(oos.json()["readiness"], "ready")

        # Moving REQ-002 to out_of_scope clears deliverable_checked and eligibility
        oos2 = self.client.patch(
            f"/api/requirements/{reqs['REQ-002']['db_id']}",
            json={"status": "out_of_scope", "decision_note": "Deferred."},
            headers=self.headers_a,
        )
        self.assertEqual(oos2.status_code, 200)
        self.assertFalse(oos2.json()["requirement"]["deliverable_checked"])
        self.assertFalse(oos2.json()["requirement"]["deliverable_eligible"])

        # Original client text stayed immutable
        versions = self.client.get(f"/api/projects/{proj['id']}/versions", headers=self.headers_a).json()
        self.assertEqual(versions[0]["original_text"], source_text)

    def test_multiple_questions_regeneration_preserves_answers_and_atomic_confirm(self) -> None:
        _, ver, analysis, brief = self._create_analyzed_project(self.headers_a)
        reqs = {r["id"]: r for r in analysis["requirements"]}
        qs = {q["id"]: q for q in analysis["questions"]}

        # Both Q-001 and Q-002 belong to REQ-002
        self.assertEqual(qs["Q-001"]["requirement_id"], "REQ-002")
        self.assertEqual(qs["Q-002"]["requirement_id"], "REQ-002")

        # Record answer on Q-001 -> must NOT auto-confirm REQ-002
        ans = self.client.patch(
            f"/api/questions/{qs['Q-001']['db_id']}",
            json={"answer": "Show revenue, active users, and churn rate."},
            headers=self.headers_a,
        )
        self.assertEqual(ans.status_code, 200, ans.text)
        self.assertEqual(ans.json()["question"]["answer"], "Show revenue, active users, and churn rate.")
        self.assertIsNotNone(ans.json()["question"]["answered_at"])

        cur_anl = self.client.get(f"/api/versions/{ver['id']}/analysis", headers=self.headers_a).json()
        cur_r2 = next(r for r in cur_anl["requirements"] if r["id"] == "REQ-002")
        self.assertEqual(cur_r2["status"], "unclear")

        # Regenerate questions: REQ-002 must STILL be included, Q-001 must be preserved,
        # duplicate text of Q-001 skipped, new follow-up added with non-colliding code.
        with patch("app.services.analysis_service.GeminiProvider") as MockProvider:
            inst = MockProvider.return_value
            inst.generate_questions.return_value = LLMQuestionGenerationResult(
                questions=[
                    LLMStandaloneQuestionItem(
                        requirement_id="REQ-002",
                        question="Which metrics should appear on the analytics dashboard?",  # duplicate of Q-001
                        priority="high",
                    ),
                    LLMStandaloneQuestionItem(
                        requirement_id="REQ-002",
                        question="Which date ranges should the dashboard filter support?",
                        priority="medium",
                    ),
                    LLMStandaloneQuestionItem(
                        requirement_id="REQ-004",
                        question="Is there a hard external launch event we must hit?",
                        priority="high",
                    ),
                ]
            )
            regen = self.client.post(f"/api/analyses/{analysis['analysis_id']}/questions", headers=self.headers_a)
            self.assertEqual(regen.status_code, 200, regen.text)
            passed_unresolved = inst.generate_questions.call_args[0][0]
            passed_req_ids = {item["requirement_id"] for item in passed_unresolved}
            self.assertIn("REQ-002", passed_req_ids)

        regen_qs = regen.json()
        self.assertEqual(len(regen_qs), 3)  # preserved Q-001 + 2 new
        codes = [q["id"] for q in regen_qs]
        self.assertEqual(len(codes), len(set(codes)))

        preserved_q1 = next(q for q in regen_qs if q["db_id"] == qs["Q-001"]["db_id"])
        self.assertEqual(preserved_q1["answer"], "Show revenue, active users, and churn rate.")

        # Atomic Save & Confirm rollback on brief version conflict
        stale_brief_version = brief["version"]  # stale because Q-001 answer already bumped brief
        conflict = self.client.patch(
            f"/api/questions/{qs['Q-001']['db_id']}",
            json={
                "answer": "Conflicting update should roll back.",
                "confirm_requirement": True,
                "decision_note": "Should not save.",
                "expected_brief_version": stale_brief_version,
            },
            headers=self.headers_a,
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["detail"]["error"]["code"], "BRIEF_CONFLICT")

        after_conflict = self.client.get(f"/api/versions/{ver['id']}/analysis", headers=self.headers_a).json()
        q1_after = next(q for q in after_conflict["questions"] if q["db_id"] == qs["Q-001"]["db_id"])
        r2_after = next(r for r in after_conflict["requirements"] if r["id"] == "REQ-002")
        self.assertEqual(q1_after["answer"], "Show revenue, active users, and churn rate.")
        self.assertEqual(r2_after["status"], "unclear")

    def test_brief_sync_no_contradictions_no_duplicates_concurrency_and_exports(self) -> None:
        proj, ver, analysis, brief = self._create_analyzed_project(self.headers_a)
        reqs = {r["id"]: r for r in analysis["requirements"]}
        qs = {q["id"]: q for q in analysis["questions"]}

        # Add a custom user section to the generated brief
        custom_note = "\n## Custom Delivery Notes\nKeep client sign-off notes here verbatim.\n"
        edited = self.client.patch(
            f"/api/briefs/{brief['id']}",
            json={"content": brief["content"] + custom_note, "expected_version": brief["version"]},
            headers=self.headers_a,
        )
        self.assertEqual(edited.status_code, 200, edited.text)
        v2_brief = edited.json()
        self.assertEqual(v2_brief["version"], brief["version"] + 1)

        # Stale edit rejected with 409
        stale = self.client.patch(
            f"/api/briefs/{brief['id']}",
            json={"content": "Should fail", "expected_version": brief["version"]},
            headers=self.headers_a,
        )
        self.assertEqual(stale.status_code, 409)

        # Promote REQ-004 from Missing -> Confirmed: must leave Missing and enter Confirmed
        res4 = self.client.patch(
            f"/api/requirements/{reqs['REQ-004']['db_id']}",
            json={"status": "confirmed", "decision_note": "Launch confirmed for June 10."},
            headers=self.headers_a,
        )
        self.assertEqual(res4.status_code, 200, res4.text)
        synced_text = res4.json()["brief"]["content"]

        # Verify custom user section preserved verbatim
        self.assertIn("## Custom Delivery Notes", synced_text)
        self.assertIn("Keep client sign-off notes here verbatim.", synced_text)

        # Verify no contradiction: REQ-004 appears exactly ONCE (under Confirmed, NOT Missing)
        self.assertEqual(synced_text.count("**REQ-004 (deadline)**"), 1)
        confirmed_part, rest = synced_text.split("## 2. Unclear / Needs Clarification", 1)
        self.assertIn("REQ-004", confirmed_part)
        self.assertIn("Launch confirmed for June 10.", confirmed_part)
        self.assertNotIn("REQ-004", rest.split("## 4. Out of Scope", 1)[0])

        # Idempotency: repeating the exact same PATCH produces zero duplicates
        res4_again = self.client.patch(
            f"/api/requirements/{reqs['REQ-004']['db_id']}",
            json={"status": "confirmed", "decision_note": "Launch confirmed for June 10."},
            headers=self.headers_a,
        )
        self.assertEqual(res4_again.status_code, 200)
        self.assertEqual(res4_again.json()["brief"]["content"].count("**REQ-004 (deadline)**"), 1)

        # Mark REQ-003 out of scope and answer Q-003
        self.client.patch(
            f"/api/requirements/{reqs['REQ-003']['db_id']}",
            json={"status": "out_of_scope", "decision_note": "Deferred latency SLA to v2."},
            headers=self.headers_a,
        )
        self.client.patch(
            f"/api/questions/{qs['Q-003']['db_id']}",
            json={"answer": "June 10 hard deadline."},
            headers=self.headers_a,
        )

        # Exports reflect latest resolution state (MD, DOCX, PDF)
        md_text = self.client.get(
            f"/api/projects/{proj['id']}/export?format=md&version_id={ver['id']}",
            headers=self.headers_a,
        ).content.decode("utf-8")
        self.assertIn("OUT OF SCOPE", md_text)
        self.assertIn("Launch confirmed for June 10.", md_text)
        self.assertIn("June 10 hard deadline.", md_text)
        self.assertIn("Manually confirmed", md_text)

        docx_bytes = self.client.get(
            f"/api/projects/{proj['id']}/export?format=docx&version_id={ver['id']}",
            headers=self.headers_a,
        ).content
        doc = Document(io.BytesIO(docx_bytes))
        docx_text = "\n".join(p.text for p in doc.paragraphs)
        for tbl in doc.tables:
            for row in tbl.rows:
                docx_text += "\n" + " ".join(c.text for c in row.cells)
        self.assertIn("OUT OF SCOPE", docx_text)
        self.assertIn("June 10 hard deadline.", docx_text)

        pdf_bytes = self.client.get(
            f"/api/projects/{proj['id']}/export?format=pdf&version_id={ver['id']}",
            headers=self.headers_a,
        ).content
        pdf_text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf_bytes)).pages)
        self.assertIn("OUT OF SCOPE", pdf_text)
        self.assertIn("June 10 hard deadline.", " ".join(pdf_text.split()))

    def test_custom_manual_brief_sync_preserves_all_user_content(self) -> None:
        proj, _, analysis, brief = self._create_analyzed_project(self.headers_a)
        reqs = {r["id"]: r for r in analysis["requirements"]}

        custom_body = "# Executive Summary\nHand-written client overview.\n\n## Budget\nTBD with CFO.\n"
        self.client.patch(
            f"/api/briefs/{brief['id']}",
            json={"content": custom_body},
            headers=self.headers_a,
        )

        res = self.client.patch(
            f"/api/requirements/{reqs['REQ-004']['db_id']}",
            json={"status": "confirmed", "decision_note": "June 15 launch."},
            headers=self.headers_a,
        )
        self.assertEqual(res.status_code, 200)
        content = res.json()["brief"]["content"]
        self.assertTrue(content.startswith(custom_body))
        self.assertIn("## Scope Resolutions & Client Answers", content)
        self.assertIn("June 15 launch.", content)

        # Updating the note replaces in place instead of duplicating
        res2 = self.client.patch(
            f"/api/requirements/{reqs['REQ-004']['db_id']}",
            json={"decision_note": "June 20 launch."},
            headers=self.headers_a,
        )
        content2 = res2.json()["brief"]["content"]
        self.assertEqual(content2.count("[REQ-004]"), 1)
        self.assertIn("June 20 launch.", content2)
        self.assertNotIn("June 15 launch.", content2)

    def test_partial_brief_and_multiline_answer_clear(self) -> None:
        _, _, analysis, brief = self._create_analyzed_project(self.headers_a)
        body = "Manual introduction\n\n## 1. Confirmed Requirements\nKeep this paragraph."
        saved = self.client.patch(f"/api/briefs/{brief['id']}", json={"content": body}, headers=self.headers_a)
        self.assertEqual(saved.status_code, 200)
        path = f"/api/questions/{analysis['questions'][0]['db_id']}"
        for text in ("Revenue\nand churn", "Active users", None):
            response = self.client.patch(path, json={"answer": text}, headers=self.headers_a)
            self.assertEqual(response.status_code, 200)
            content = response.json()["brief"]["content"]
            self.assertIn(body, content)
            if text:
                self.assertIn(" ".join(text.splitlines()), content)
            else:
                self.assertNotIn("Active users", content)
                self.assertNotIn("churn", content)

    def test_concurrent_brief_write_returns_conflict(self) -> None:
        from app.api.routes.workspace import update_brief
        from app.models.entities import Brief, User
        from app.schemas.analysis import BriefUpdateIn
        from fastapi import HTTPException

        _, _, _, brief = self._create_analyzed_project(self.headers_a)
        with self.SessionLocal() as stale, self.SessionLocal() as writer:
            old = stale.get(Brief, brief["id"])
            current = writer.get(Brief, brief["id"])
            current.content = "Concurrent edit"
            current.version += 1
            writer.commit()
            owner = stale.get(User, old.project.user_id)
            with self.assertRaises(HTTPException) as raised:
                update_brief(brief["id"], BriefUpdateIn(content="Stale edit"), stale, owner)
            self.assertEqual(raised.exception.status_code, 409)
            self.assertEqual(stale.get(Brief, brief["id"]).content, "Concurrent edit")

    def test_share_isolation_rotation_and_revocation(self) -> None:
        project, _, analysis, _ = self._create_analyzed_project(self.headers_a)
        path = f"/api/projects/{project['id']}/share"
        self.assertEqual(self.client.post(path, headers=self.headers_b).status_code, 404)
        token = self.client.post(path, headers=self.headers_a).json()["token"]
        public = "/api/public/projects/" + token
        self.assertEqual(self.client.get(public).status_code, 200)
        self.assertEqual(self.client.get(public + "/export?format=md").status_code, 200)
        req = analysis["requirements"][1]["db_id"]
        self.assertEqual(self.client.patch(f"/api/requirements/{req}", json={"status": "confirmed"}).status_code, 401)
        rotated = self.client.post(path + "?regenerate=true", headers=self.headers_a).json()["token"]
        self.assertEqual(self.client.get(public).status_code, 404)
        self.assertEqual(self.client.delete(path, headers=self.headers_b).status_code, 404)
        self.assertEqual(self.client.delete(path, headers=self.headers_a).status_code, 200)
        self.assertEqual(self.client.get("/api/public/projects/" + rotated).status_code, 404)

    def test_reanalysis_guard_and_stale_analysis_protection(self) -> None:
        _, ver, analysis, _ = self._create_analyzed_project(self.headers_a)
        old_req_db_id = analysis["requirements"][1]["db_id"]

        # Resolve one requirement
        self.client.patch(
            f"/api/requirements/{old_req_db_id}",
            json={"status": "out_of_scope", "decision_note": "Skipped."},
            headers=self.headers_a,
        )

        # Reanalysis without confirm_reset is rejected with 409
        blocked = self.client.post(
            f"/api/versions/{ver['id']}/analyze",
            json={"force_reanalysis": True, "confirm_reset": False},
            headers=self.headers_a,
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["detail"]["error"]["code"], "ANALYSIS_HAS_RESOLUTIONS")

        # Reanalysis with confirm_reset=True creates a new analysis
        fresh_llm = LLMExtractionResult(
            project_name="Fresh Analysis",
            requirements=[
                LLMRequirementItem(
                    title="Email login",
                    category="feature",
                    status="confirmed",
                    source_quote="email login",
                    reason=None,
                )
            ],
            questions=[],
        )
        with patch("app.services.analysis_service.GeminiProvider") as MockProvider:
            inst = MockProvider.return_value
            inst.last_used_model = "mock-gemini"
            inst.extract_requirements.return_value = fresh_llm
            forced = self.client.post(
                f"/api/versions/{ver['id']}/analyze",
                json={"force_reanalysis": True, "confirm_reset": True},
                headers=self.headers_a,
            )
        self.assertEqual(forced.status_code, 200, forced.text)
        self.assertNotEqual(forced.json()["analysis_id"], analysis["analysis_id"])

        # Attempting to mutate the superseded analysis fails with 409 STALE_ANALYSIS
        stale_patch = self.client.patch(
            f"/api/requirements/{old_req_db_id}",
            json={"decision_note": "Stale edit"},
            headers=self.headers_a,
        )
        self.assertEqual(stale_patch.status_code, 409)
        self.assertEqual(stale_patch.json()["detail"]["error"]["code"], "STALE_ANALYSIS")


if __name__ == "__main__":
    unittest.main()
