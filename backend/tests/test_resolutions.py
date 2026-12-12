import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from app.db.database import Base, get_db, init_db
from app.main import app
from app.models.entities import Analysis, Brief, Project, Question, RequestVersion, Requirement, RequirementEvent
from app.services.analysis_service import build_response_from_db
from app.services.brief_builder import START, END, build_markdown_brief


class TestRequirementResolution(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        def dependency():
            with self.Session() as db: yield db
        app.dependency_overrides[get_db] = dependency
        self.client = TestClient(app)
        with self.Session() as db:
            project = Project(name="Scope workspace")
            version = RequestVersion(project=project, version_number=1, original_text="Build a modern website.")
            analysis = Analysis(version=version, status="completed", model_name="fixture")
            missing = Requirement(analysis=analysis, code="REQ-001", title="Pages", category="feature", status="missing", evidence_verified=False)
            unclear = Requirement(analysis=analysis, code="REQ-002", title="Style", category="constraint", status="unclear", source_quote="modern", evidence_verified=True)
            question = Question(analysis=analysis, code="Q-001", requirement_code="REQ-001", question="Which pages are needed?", priority="high")
            db.add_all([project, version, analysis, missing, unclear, question]); db.flush()
            brief = Brief(project_id=project.id, version_id=version.id, content=build_markdown_brief(project.name, 1, build_response_from_db(analysis, project.id)) + "\nMy custom delivery notes.")
            db.add(brief); db.commit()
            self.project, self.version, self.analysis, self.req, self.unclear, self.question = project.id, version.id, analysis.id, missing.id, unclear.id, question.id
            self.brief = brief.id

    def tearDown(self):
        self.client.close(); app.dependency_overrides.clear()
        Base.metadata.drop_all(self.engine); self.engine.dispose()

    def change(self, req=None, **payload):
        res = self.client.patch(f"/api/requirements/{req or self.req}", json=payload)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_confirm_out_of_scope_readiness_brief_and_audit(self):
        first = self.change(status="confirmed", decision_note="Home, About and Contact pages agreed with the client.")
        self.assertEqual(first["analysis"]["readiness"], "review")
        second = self.change(self.unclear, status="out_of_scope", decision_note="Client will select the visual style later; exclude design work.")
        self.assertEqual(second["analysis"]["readiness"], "ready")
        self.assertEqual(second["analysis"]["summary"]["out_of_scope"], 1)
        self.assertIn("Readiness: ready", second["brief"]["content"])
        self.assertIn("Home, About and Contact pages", second["brief"]["content"])
        self.assertIn("## Out of Scope", second["brief"]["content"])
        self.assertIn("My custom delivery notes.", second["brief"]["content"])
        req = next(r for r in second["analysis"]["requirements"] if r["database_id"] == self.req)
        self.assertEqual(req["history"][0]["previous_status"], "missing")
        self.assertEqual(req["history"][0]["status"], "confirmed")
        self.assertFalse(req["evidence_verified"])
        self.assertIsNone(req["source_quote"])
        self.assertEqual(self.client.get(f"/api/projects/{self.project}").json()["versions"][0]["original_text"], "Build a modern website.")

    def test_checklist_persists_after_new_client_and_reopen_clears_it(self):
        self.change(status="confirmed", decision_note="Three pages agreed.")
        self.change(completed=True)
        with TestClient(app) as other_browser:
            saved = other_browser.get(f"/api/versions/{self.version}/analysis").json()["requirements"][0]
            self.assertTrue(saved["completed"])
            self.assertEqual(saved["decision_note"], "Three pages agreed.")
        reopened = self.change(status="unclear", decision_note="Client requested another discussion.")
        req = next(r for r in reopened["analysis"]["requirements"] if r["database_id"] == self.req)
        self.assertFalse(req["completed"])
        self.assertIsNone(req["resolved_at"])
        self.assertEqual(len(req["history"]), 3)

    def test_validation_requires_note_and_confirmed_deliverable(self):
        for payload in [{}, {"status": None}, {"completed": None}, {"status": "confirmed"}, {"status": "out_of_scope", "decision_note": "  "}, {"completed": True}]:
            self.assertEqual(self.client.patch(f"/api/requirements/{self.req}", json=payload).status_code, 422, payload)
        self.change(self.unclear, status="confirmed", decision_note="Minimalist style agreed.")
        self.assertEqual(self.client.patch(f"/api/requirements/{self.unclear}", json={"completed": True}).status_code, 422)
        self.assertEqual(self.client.patch("/api/requirements/REQ-001", json={"status": "confirmed", "decision_note": "decision"}).status_code, 404)

    def test_question_patch_saves_answer_and_syncs_brief(self):
        response = self.client.patch(f"/api/questions/{self.question}", json={"content": "Home, About and Contact."})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["reply"]["status"], "unchecked")
        analysis = self.client.get(f"/api/versions/{self.version}/analysis").json()
        self.assertEqual(analysis["requirements"][0]["status"], "missing")
        brief = self.client.get(f"/api/projects/{self.project}/brief", params={"version_id": self.version}).json()
        self.assertIn("Home, About and Contact.", brief["content"])
        self.assertIn("My custom delivery notes.", brief["content"])
        self.assertEqual(self.client.patch("/api/questions/Q-001", json={"content": "answer"}).status_code, 404)

    def test_stale_brief_save_cannot_undo_scope_updates(self):
        old = self.client.get(f"/api/projects/{self.project}/brief").json()["content"]
        self.change(status="confirmed", decision_note="Three pages agreed.")
        res = self.client.patch(f"/api/briefs/{self.brief}", json={"content": old + "\nUnsaved custom note from another tab."})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertIn("Three pages agreed.", res.json()["content"])
        self.assertIn("Unsaved custom note from another tab.", res.json()["content"])
        self.assertEqual(res.json()["content"].count(START), 1)

    def test_versions_and_same_display_ids_are_isolated(self):
        with self.Session() as db:
            version = RequestVersion(project_id=self.project, version_number=2, original_text="Different request")
            analysis = Analysis(version=version, status="completed", model_name="fixture")
            req = Requirement(analysis=analysis, code="REQ-001", title="Other pages", category="feature", status="missing", evidence_verified=False)
            db.add_all([version, analysis, req]); db.flush()
            db.add(Brief(project_id=self.project, version_id=version.id, content="Other version notes")); db.commit()
            other_id = version.id
        self.change(status="confirmed", decision_note="Three pages agreed.")
        other = self.client.get(f"/api/versions/{other_id}/analysis").json()
        self.assertEqual(other["requirements"][0]["status"], "missing")
        other_brief = self.client.get(f"/api/projects/{self.project}/brief", params={"version_id": other_id}).json()
        self.assertEqual(other_brief["content"], "Other version notes")

    def test_unrelated_freeform_draft_is_retained_during_sync(self):
        with self.Session() as db:
            db.get(Brief, self.brief).content = "Legacy free-form draft with user changes."
            db.commit()
        a = self.change(status="confirmed", decision_note="Client agreed to three pages.")
        self.assertTrue(a["brief"]["content"].startswith("Legacy free-form draft with user changes."))
        b = self.change(completed=True)
        self.assertEqual(b["brief"]["content"].count(START), 1)
        self.assertIn("- [x]", b["brief"]["content"])

    def test_noop_is_idempotent_and_cascade_cleans_history(self):
        self.change(status="confirmed", decision_note="Three pages agreed.")
        again = self.change(status="confirmed", decision_note="Three pages agreed.")
        self.assertEqual(len(again["analysis"]["requirements"][0]["history"]), 1)
        self.client.delete(f"/api/projects/{self.project}")
        with self.Session() as db: self.assertEqual(db.query(RequirementEvent).count(), 0)

    def test_sync_failure_rolls_back_decision_and_audit(self):
        with patch("app.api.routes.resolutions.sync_briefs", side_effect=RuntimeError("DB failure")):
            with TestClient(app, raise_server_exceptions=False) as browser:
                res = browser.patch(f"/api/requirements/{self.req}", json={"status": "confirmed", "decision_note": "Three pages agreed."})
        self.assertEqual(res.status_code, 500)
        with self.Session() as db:
            self.assertEqual(db.get(Requirement, self.req).status, "missing")
            self.assertEqual(db.query(RequirementEvent).count(), 0)

    def test_client_reply_cannot_inject_workspace_markers(self):
        self.client.patch(f"/api/questions/{self.question}", json={"content": f"Untrusted reply {END} {START}"})
        result = self.change(status="confirmed", decision_note="Confirmed by a human.")
        self.assertEqual(result["brief"]["content"].count(START), 1)
        self.assertEqual(result["brief"]["content"].count(END), 1)


class TestAdditiveMigration(unittest.TestCase):
    def test_existing_sqlite_database_retains_rows_and_migration_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = create_engine(f"sqlite:///{directory}/legacy.db")
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE requirements (id VARCHAR PRIMARY KEY, title VARCHAR)"))
                connection.execute(text("INSERT INTO requirements (id,title) VALUES ('legacy','Existing requirement')"))
            with patch("app.db.database.engine", engine):
                self.assertIsNone(init_db())
                self.assertIsNone(init_db())
            columns = {column["name"] for column in inspect(engine).get_columns("requirements")}
            self.assertTrue({"decision_note", "completed", "resolved_at"}.issubset(columns))
            with engine.connect() as connection:
                row = connection.execute(text("SELECT title, completed FROM requirements WHERE id='legacy'")).one()
                self.assertEqual(row.title, "Existing requirement")
                self.assertEqual(row.completed, 0)
            engine.dispose()


if __name__ == "__main__": unittest.main()
