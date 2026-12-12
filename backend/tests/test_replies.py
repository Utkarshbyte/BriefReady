import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from app.ai.provider import LLMProviderError
from app.db.database import Base, get_db
from app.main import app
from app.models.entities import Analysis, Brief, Project, Question, QuestionReply, RequestVersion, Requirement
from app.schemas.analysis import LLMReplyAssessment


class TestClientReplies(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        def dependency():
            with self.Session() as db:
                yield db
        app.dependency_overrides[get_db] = dependency
        self.client = TestClient(app)
        with self.Session() as db:
            project = Project(name="Portal")
            version = RequestVersion(project=project, version_number=1, original_text="Build a portal. Launch date undecided.")
            analysis = Analysis(version=version, model_name="fixture", status="completed")
            requirement = Requirement(analysis=analysis, code="REQ-001", title="Launch date", category="deadline", status="missing", evidence_verified=False)
            question = Question(analysis=analysis, code="Q-001", requirement_code="REQ-001", question="What is the launch date?", priority="high")
            db.add_all([project, requirement, question])
            db.flush()
            brief = Brief(project=project, version_id=version.id, content="Edited brief must stay unchanged.")
            db.add(brief)
            db.commit()
            self.project_id, self.version_id, self.analysis_id = project.id, version.id, analysis.id
        self.path = f"/api/analyses/{self.analysis_id}/questions/Q-001/reply"

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def check(self, status="answered", quote="15 January 2027", content="Launch on 15 January 2027."):
        with patch("app.api.routes.replies.GeminiProvider") as provider:
            provider.return_value.last_used_model = "mock-gemini"
            provider.return_value.assess_reply.return_value = LLMReplyAssessment(
                status=status, explanation="Assessment based on the client reply.", source_quote=quote,
                follow_up="Please clarify the date." if status != "answered" else None,
            )
            response = self.client.post(self.path + "/check", json={"content": content})
            self.assertEqual(response.status_code, 200, response.text)
            context = provider.return_value.assess_reply.call_args.args[0]
            self.assertEqual(context["question"], "What is the launch date?")
            self.assertEqual(context["client_reply"], content)
            return response.json()

    def test_save_and_reload_unchecked_reply(self):
        self.assertIsNone(self.client.get(self.path).json())
        res = self.client.put(self.path, json={"content": "Maybe January."})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["status"], "unchecked")
        self.assertEqual(self.client.get(self.path).json()["content"], "Maybe January.")

    def test_each_verdict_and_original_data_unchanged(self):
        for status in ["answered", "partially_answered", "unanswered", "conflicting"]:
            with self.subTest(status=status):
                data = self.check(status)
                self.assertEqual(data["status"], status)
                self.assertEqual(data["model_name"], "mock-gemini")
                self.assertTrue(data["checked_at"])
        analysis = self.client.get(f"/api/versions/{self.version_id}/analysis").json()
        self.assertEqual(analysis["questions"][0]["reply"]["status"], "conflicting")
        self.assertEqual(analysis["requirements"][0]["status"], "missing")
        project = self.client.get(f"/api/projects/{self.project_id}").json()
        self.assertEqual(project["versions"][0]["original_text"], "Build a portal. Launch date undecided.")
        brief = self.client.get(f"/api/projects/{self.project_id}/brief").json()["content"]
        self.assertTrue(brief.startswith("Edited brief must stay unchanged."))
        self.assertIn("Launch on 15 January 2027.", brief)

    def test_changed_reply_invalidates_previous_verdict(self):
        self.check()
        data = self.client.put(self.path, json={"content": "Actually, not decided."}).json()
        self.assertEqual(data["status"], "unchecked")
        for field in ["explanation", "source_quote", "follow_up", "model_name", "checked_at"]:
            self.assertIsNone(data[field])

    def test_unchanged_save_keeps_assessment(self):
        self.check()
        data = self.client.put(self.path, json={"content": "Launch on 15 January 2027."}).json()
        self.assertEqual(data["status"], "answered")

    def test_api_failure_keeps_reply_and_can_be_retried(self):
        self.check()
        with patch("app.api.routes.replies.GeminiProvider", side_effect=LLMProviderError("timeout")):
            res = self.client.post(self.path + "/check", json={"content": "Launch on 20 January 2027."})
        self.assertEqual(res.status_code, 502)
        saved = self.client.get(self.path).json()
        self.assertEqual(saved["content"], "Launch on 20 January 2027.")
        self.assertEqual(saved["status"], "unchecked")
        self.assertEqual(self.check(content=saved["content"], quote="20 January 2027")["status"], "answered")

    def test_invented_or_missing_evidence_cannot_mark_answered(self):
        for quote in ["invented quote", None, ""]:
            with self.subTest(quote=quote):
                data = self.check(quote=quote)
                self.assertEqual(data["status"], "unanswered")
                self.assertIsNone(data["source_quote"])

    def test_replies_are_scoped_to_analysis_not_reused_question_codes(self):
        self.check()
        with self.Session() as db:
            version = RequestVersion(project_id=self.project_id, version_number=2, original_text="Different request version")
            analysis = Analysis(version=version, model_name="fixture", status="completed")
            db.add(Question(analysis=analysis, code="Q-001", requirement_code="REQ-001", question="What is the budget?", priority="high"))
            db.commit()
            other = f"/api/analyses/{analysis.id}/questions/Q-001/reply"
        self.assertIsNone(self.client.get(other).json())
        self.assertEqual(self.client.get(self.path).json()["status"], "answered")

    def test_invalid_inputs_and_unknown_question(self):
        for content in ["", "   ", "x" * 10001]:
            self.assertEqual(self.client.post(self.path + "/check", json={"content": content}).status_code, 422)
        self.assertEqual(self.client.put(self.path.replace("Q-001", "Q-999"), json={"content": "reply"}).status_code, 404)
        self.assertEqual(self.client.get(self.path.replace(self.analysis_id, "unknown")).status_code, 404)

    def test_regeneration_cannot_delete_saved_replies(self):
        self.check()
        res = self.client.post(f"/api/analyses/{self.analysis_id}/questions")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.client.get(self.path).json()["status"], "answered")

    def test_project_deletion_cascades_replies(self):
        self.check()
        self.assertEqual(self.client.delete(f"/api/projects/{self.project_id}").status_code, 200)
        with self.Session() as db:
            self.assertEqual(db.query(QuestionReply).count(), 0)

    def test_late_assessment_does_not_overwrite_new_reply(self):
        def concurrent_edit(context):
            with self.Session() as db:
                row = db.query(QuestionReply).one()
                row.content = "A newer client reply"
                db.commit()
            return LLMReplyAssessment(status="answered", explanation="Resolved.", source_quote="15 January 2027")
        with patch("app.api.routes.replies.GeminiProvider") as provider:
            provider.return_value.assess_reply.side_effect = concurrent_edit
            res = self.client.post(self.path + "/check", json={"content": "Launch on 15 January 2027."})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.client.get(self.path).json()["content"], "A newer client reply")


if __name__ == "__main__":
    unittest.main()
