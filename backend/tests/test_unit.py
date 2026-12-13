import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient

from app.db.database import Base, get_db
from app.main import app
from app.schemas.analysis import (
    LLMExtractionResult,
    LLMQuestionGenerationResult,
    LLMQuestionItem,
    LLMRequirementItem,
    LLMStandaloneQuestionItem,
    RequirementOut,
)
from app.services.evidence_validator import validate_requirement_evidence


class TestEvidenceValidator(unittest.TestCase):
    SOURCE = (
        "Hey team, we need a customer portal with email and password login "
        "plus a clean admin dashboard. Make sure the dashboard loads super fast "
        "and works on mobile. We will decide on the launch deadline next week."
    )

    def test_exact_quote_verified_with_accurate_offsets(self) -> None:
        req = RequirementOut(
            id="REQ-001",
            title="Email and password login",
            category="feature",
            status="confirmed",
            source_quote="email and password login",
            evidence_verified=False,
        )
        res = validate_requirement_evidence(self.SOURCE, req)
        self.assertTrue(res.evidence_verified)
        self.assertEqual(res.status, "confirmed")
        self.assertEqual(len(res.evidence_spans), 1)
        span = res.evidence_spans[0]
        self.assertEqual(self.SOURCE[span.start : span.end], "email and password login")
        self.assertFalse(span.multiple_matches)

    def test_whitespace_trimmed_quote_matches_source_quote(self) -> None:
        req = RequirementOut(
            id="REQ-002",
            title="Admin dashboard",
            category="feature",
            status="confirmed",
            source_quote="  clean admin dashboard  ",
            evidence_verified=False,
        )
        res = validate_requirement_evidence(self.SOURCE, req)
        self.assertTrue(res.evidence_verified)
        self.assertEqual(res.source_quote, "clean admin dashboard")
        span = res.evidence_spans[0]
        self.assertEqual(self.SOURCE[span.start : span.end], res.source_quote)

    def test_hallucinated_quote_downgraded_to_unclear(self) -> None:
        req = RequirementOut(
            id="REQ-003",
            title="OAuth SSO",
            category="feature",
            status="confirmed",
            source_quote="Sign in with Google SSO",
            evidence_verified=False,
        )
        res = validate_requirement_evidence(self.SOURCE, req)
        self.assertFalse(res.evidence_verified)
        self.assertEqual(res.status, "unclear")
        self.assertEqual(res.evidence_spans, [])
        self.assertIn("could not be verified verbatim", res.reason or "")

    def test_multiple_matches_flagged_and_downgraded(self) -> None:
        text = "Need fast search and fast checkout."
        req = RequirementOut(
            id="REQ-004",
            title="Fast performance",
            category="constraint",
            status="confirmed",
            source_quote="fast",
            evidence_verified=False,
        )
        res = validate_requirement_evidence(text, req)
        self.assertTrue(res.evidence_verified)
        self.assertEqual(res.status, "unclear")
        self.assertEqual(len(res.evidence_spans), 2)
        self.assertTrue(all(s.multiple_matches for s in res.evidence_spans))

    def test_missing_requirement_clears_quote(self) -> None:
        req = RequirementOut(
            id="REQ-005",
            title="Target launch date",
            category="deadline",
            status="missing",
            source_quote="some accidental quote",
            evidence_verified=True,
            reason="Launch deadline will be decided next week.",
        )
        res = validate_requirement_evidence(self.SOURCE, req)
        self.assertIsNone(res.source_quote)
        self.assertFalse(res.evidence_verified)
        self.assertEqual(res.evidence_spans, [])


class TestAPIPipelineMocked(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        Base.metadata.create_all(bind=self.engine)

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)
        reg = self.client.post(
            "/api/auth/register",
            json={"email": "unit-tester@example.com", "password": "strongpassword123"},
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        self.headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_health_and_error_cases(self) -> None:
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(
            self.client.post(
                "/api/projects/proj_missing/versions",
                json={"original_text": "hello world"},
                headers=self.headers,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/versions/ver_missing/analyze",
                json={"force_reanalysis": False},
                headers=self.headers,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/versions/ver_missing/analysis", headers=self.headers).status_code,
            404,
        )

    def test_end_to_end_analysis_with_partial_validation(self) -> None:
        source_text = "Build a customer portal with email login. Dashboard should be super fast."
        proj = self.client.post("/api/projects", json={"name": "Unit Portal"}, headers=self.headers).json()
        ver = self.client.post(
            f"/api/projects/{proj['id']}/versions",
            json={"original_text": source_text},
            headers=self.headers,
        ).json()

        mock_llm_output = LLMExtractionResult(
            project_name="Customer Portal",
            requirements=[
                LLMRequirementItem(
                    title="Email login",
                    category="feature",
                    status="confirmed",
                    source_quote="email login",
                    reason=None,
                ),
                LLMRequirementItem(
                    title="Fast dashboard",
                    category="constraint",
                    status="unclear",
                    source_quote="super fast",
                    reason="Subjective performance expectation without target latency.",
                ),
                LLMRequirementItem(
                    title="Unverified hallucinated quote",
                    category="feature",
                    status="confirmed",
                    source_quote="invented quote not in text",
                    reason=None,
                ),
                LLMRequirementItem(
                    title="Target launch date",
                    category="deadline",
                    status="missing",
                    source_quote=None,
                    reason="No target launch date provided.",
                ),
            ],
            questions=[
                LLMQuestionItem(
                    requirement_index=1,
                    question="What target load time in seconds is acceptable for the dashboard?",
                    priority="high",
                ),
                LLMQuestionItem(
                    requirement_index=3,
                    question="What is the expected launch date?",
                    priority="high",
                ),
            ],
        )

        with patch("app.services.analysis_service.GeminiProvider") as MockProvider:
            instance = MockProvider.return_value
            instance.last_used_model = "mock-gemini"
            instance.extract_requirements.return_value = mock_llm_output

            res = self.client.post(
                f"/api/versions/{ver['id']}/analyze",
                json={"force_reanalysis": False},
                headers=self.headers,
            )
            self.assertEqual(res.status_code, 200, res.text)
            data = res.json()
            self.assertEqual(data["status"], "partial")
            self.assertEqual(data["summary"]["confirmed"], 1)
            self.assertEqual(data["summary"]["unclear"], 2)
            self.assertEqual(data["summary"]["missing"], 1)
            self.assertEqual(data["summary"]["unverified_quotes"], 1)
            self.assertEqual(len(data["questions"]), 2)

            # Cached GET should return the same analysis
            cached = self.client.get(f"/api/versions/{ver['id']}/analysis", headers=self.headers)
            self.assertEqual(cached.status_code, 200)
            self.assertEqual(cached.json()["analysis_id"], data["analysis_id"])

            # Project detail + version list
            proj_detail = self.client.get(f"/api/projects/{proj['id']}", headers=self.headers)
            self.assertEqual(proj_detail.status_code, 200)
            self.assertEqual(len(proj_detail.json()["versions"]), 1)

            versions = self.client.get(f"/api/projects/{proj['id']}/versions", headers=self.headers)
            self.assertEqual(versions.status_code, 200)
            self.assertEqual(versions.json()[0]["id"], ver["id"])

            # Brief generation + edit (must not alter original request text)
            brief_res = self.client.post(f"/api/projects/{proj['id']}/brief", json={}, headers=self.headers)
            self.assertEqual(brief_res.status_code, 200, brief_res.text)
            brief_data = brief_res.json()
            self.assertIn("Email login", brief_data["content"])

            patched = self.client.patch(
                f"/api/briefs/{brief_data['id']}",
                json={"content": "# Custom Edited Brief\nUpdated scope notes."},
                headers=self.headers,
            )
            self.assertEqual(patched.status_code, 200, patched.text)
            self.assertEqual(patched.json()["content"], "# Custom Edited Brief\nUpdated scope notes.")

            latest_brief = self.client.get(f"/api/projects/{proj['id']}/brief", headers=self.headers)
            self.assertEqual(latest_brief.status_code, 200)
            self.assertEqual(latest_brief.json()["content"], "# Custom Edited Brief\nUpdated scope notes.")

            # Regenerate clarification questions
            instance.generate_questions.return_value = LLMQuestionGenerationResult(
                questions=[
                    LLMStandaloneQuestionItem(
                        requirement_id="REQ-002",
                        question="What p95 latency target should the dashboard meet?",
                        priority="high",
                    )
                ]
            )
            q_res = self.client.post(f"/api/analyses/{data['analysis_id']}/questions", headers=self.headers)
            self.assertEqual(q_res.status_code, 200, q_res.text)
            self.assertEqual(len(q_res.json()), 1)
            self.assertEqual(q_res.json()[0]["requirement_id"], "REQ-002")

            # Verify original version text remained immutable
            versions_after = self.client.get(f"/api/projects/{proj['id']}/versions", headers=self.headers).json()
            self.assertEqual(versions_after[0]["original_text"], source_text)

            # Delete project cascades cleanly
            del_res = self.client.delete(f"/api/projects/{proj['id']}", headers=self.headers)
            self.assertEqual(del_res.status_code, 200)
            self.assertTrue(del_res.json()["deleted"])
            self.assertEqual(self.client.get(f"/api/projects/{proj['id']}", headers=self.headers).status_code, 404)


if __name__ == "__main__":
    unittest.main()
