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
    LLMImpactItem,
    LLMImpactResult,
    LLMRequirementItem,
    LLMScopeComparisonResult,
    LLMScopePairVerdict,
    RequirementOut,
)
from app.services.scope_comparator import compare_requirement_sets


def _req(
    req_id: str,
    title: str,
    category: str = "feature",
    status: str = "confirmed",
    quote: str | None = None,
) -> RequirementOut:
    return RequirementOut(
        id=req_id,
        title=title,
        category=category,  # type: ignore
        status=status,      # type: ignore
        source_quote=quote,
        evidence_verified=quote is not None,
    )


class TestPureScopeComparator(unittest.TestCase):
    def test_deterministic_added_modified_unchanged_and_no_longer_mentioned(self) -> None:
        v1 = [
            _req("REQ-001", "Five-page business website", "feature", "confirmed", "5-page business website"),
            _req("REQ-002", "Contact form", "feature", "confirmed", "contact form"),
            _req("REQ-003", "Blog section", "feature", "confirmed", "include a blog section"),
            _req("REQ-004", "Target launch deadline", "deadline", "missing", None),
        ]
        v2 = [
            _req("REQ-001", "Five-page business website", "feature", "confirmed", "5-page business website"),
            _req("REQ-002", "Contact form", "feature", "confirmed", "contact form"),
            _req("REQ-003", "Customer login", "feature", "confirmed", "add customer login"),
            _req("REQ-004", "Target launch deadline", "deadline", "confirmed", "launch by May 15"),
        ]

        changes = compare_requirement_sets(v1, v2)
        by_type = {c.type: [] for c in changes}
        for c in changes:
            by_type[c.type].append(c)

        self.assertEqual(len(by_type["unchanged"]), 2)
        self.assertEqual(len(by_type["added"]), 1)
        self.assertEqual(by_type["added"][0].title, "Customer login")
        self.assertIsNotNone(by_type["added"][0].impact_note)

        self.assertEqual(len(by_type["modified"]), 1)
        self.assertEqual(by_type["modified"][0].title, "Target launch deadline")
        self.assertIsNotNone(by_type["modified"][0].impact_note)

        self.assertEqual(len(by_type["no_longer_mentioned"]), 1)
        self.assertEqual(by_type["no_longer_mentioned"][0].title, "Blog section")
        self.assertIsNone(by_type["no_longer_mentioned"][0].impact_note)

    def test_numeric_change_flags_modified_instead_of_unchanged(self) -> None:
        v1 = [_req("REQ-001", "Business website pages", "feature", "confirmed", "5 pages total")]
        v2 = [_req("REQ-001", "Business website pages", "feature", "confirmed", "8 pages total")]

        changes = compare_requirement_sets(v1, v2)
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0].type, "modified")

    def test_uncertain_pair_goes_to_needs_review_when_offline(self) -> None:
        v1 = [_req("REQ-001", "User authentication portal", "feature", "confirmed", "email login")]
        v2 = [_req("REQ-001", "Customer authentication system", "feature", "confirmed", "email and Google OAuth login")]

        changes = compare_requirement_sets(v1, v2, semantic_resolver=None)
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0].type, "needs_review")

    def test_semantic_resolver_unrelated_splits_into_added_and_no_longer_mentioned(self) -> None:
        v1 = [_req("REQ-001", "Admin analytics report", "feature", "confirmed", "weekly PDF report")]
        v2 = [_req("REQ-001", "Admin analytics dashboard", "feature", "confirmed", "live charts dashboard")]

        def mock_resolver(pairs: list[dict]) -> dict[str, tuple[str, str]]:
            return {pairs[0]["pair_id"]: ("unrelated", "Static PDF export is distinct from live dashboard.")}

        changes = compare_requirement_sets(v1, v2, semantic_resolver=mock_resolver)
        types = sorted(c.type for c in changes)
        self.assertEqual(types, ["added", "no_longer_mentioned"])

    def test_one_to_one_match_uniqueness(self) -> None:
        v1 = [_req("REQ-001", "Admin dashboard", "feature", "confirmed", "admin dashboard")]
        v2 = [
            _req("REQ-001", "Admin dashboard", "feature", "confirmed", "admin dashboard"),
            _req("REQ-002", "Admin dashboard analytics", "feature", "confirmed", "analytics charts"),
        ]
        changes = compare_requirement_sets(v1, v2)
        types = sorted(c.type for c in changes)
        self.assertEqual(types, ["added", "unchanged"])

    def test_out_of_scope_handling(self) -> None:
        v1 = [
            _req("REQ-001", "Blog section", "feature", "out_of_scope", "blog section"),
            _req("REQ-002", "Email login", "feature", "confirmed", "email login"),
        ]
        v2 = [
            _req("REQ-001", "Blog section", "feature", "out_of_scope", "blog section"),
            _req("REQ-002", "Email login", "feature", "out_of_scope", "email login"),
        ]
        changes = compare_requirement_sets(v1, v2)
        by_title = {c.title: c.type for c in changes}
        self.assertEqual(by_title["Blog section"], "unchanged")
        self.assertEqual(by_title["Email login"], "modified")


class TestComparisonAPIEndpoints(unittest.TestCase):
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
            json={"email": "cmp-tester@example.com", "password": "strongpassword123"},
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        self.headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_compare_versions_end_to_end_and_error_guards(self) -> None:
        proj = self.client.post("/api/projects", json={"name": "Compare Portal"}, headers=self.headers).json()
        other_proj = self.client.post("/api/projects", json={"name": "Other Portal"}, headers=self.headers).json()

        v1_text = "Build a customer portal with email login and a contact form."
        v2_text = "Build a customer portal with email login, Google SSO, and an admin dashboard."

        v1 = self.client.post(f"/api/projects/{proj['id']}/versions", json={"original_text": v1_text}, headers=self.headers).json()
        v2 = self.client.post(f"/api/projects/{proj['id']}/versions", json={"original_text": v2_text}, headers=self.headers).json()
        other_v = self.client.post(f"/api/projects/{other_proj['id']}/versions", json={"original_text": v1_text}, headers=self.headers).json()

        # Cannot compare before versions are analyzed
        not_analyzed = self.client.post(
            f"/api/projects/{proj['id']}/comparisons",
            json={"old_version_id": v1["id"], "new_version_id": v2["id"]},
            headers=self.headers,
        )
        self.assertEqual(not_analyzed.status_code, 400)

        # Cannot compare version with itself
        same_ver = self.client.post(
            f"/api/projects/{proj['id']}/comparisons",
            json={"old_version_id": v1["id"], "new_version_id": v1["id"]},
            headers=self.headers,
        )
        self.assertEqual(same_ver.status_code, 400)

        # Cannot compare version from another project
        cross_proj = self.client.post(
            f"/api/projects/{proj['id']}/comparisons",
            json={"old_version_id": v1["id"], "new_version_id": other_v["id"]},
            headers=self.headers,
        )
        self.assertEqual(cross_proj.status_code, 404)

        v1_llm = LLMExtractionResult(
            project_name="Customer Portal",
            requirements=[
                LLMRequirementItem(
                    title="Customer login",
                    category="feature",
                    status="confirmed",
                    source_quote="email login",
                    reason=None,
                ),
                LLMRequirementItem(
                    title="Contact form",
                    category="feature",
                    status="confirmed",
                    source_quote="contact form",
                    reason=None,
                ),
            ],
            questions=[],
        )
        v2_llm = LLMExtractionResult(
            project_name="Customer Portal",
            requirements=[
                LLMRequirementItem(
                    title="Customer authentication",
                    category="feature",
                    status="confirmed",
                    source_quote="email login, Google SSO",
                    reason=None,
                ),
                LLMRequirementItem(
                    title="Admin dashboard",
                    category="feature",
                    status="confirmed",
                    source_quote="admin dashboard",
                    reason=None,
                ),
            ],
            questions=[],
        )

        with patch("app.services.analysis_service.GeminiProvider") as MockAnalyzeProvider:
            analyze_inst = MockAnalyzeProvider.return_value
            analyze_inst.last_used_model = "mock-gemini"
            analyze_inst.extract_requirements.side_effect = [v1_llm, v2_llm]

            self.assertEqual(
                self.client.post(f"/api/versions/{v1['id']}/analyze", json={}, headers=self.headers).status_code, 200
            )
            self.assertEqual(
                self.client.post(f"/api/versions/{v2['id']}/analyze", json={}, headers=self.headers).status_code, 200
            )

        with patch("app.services.scope_comparator.GeminiProvider") as MockCmpProvider:
            cmp_inst = MockCmpProvider.return_value
            cmp_inst.compare_scope_pairs.return_value = LLMScopeComparisonResult(
                verdicts=[
                    LLMScopePairVerdict(
                        pair_id="PAIR-001",
                        verdict="modified",
                        explanation="Login expanded from email only to include Google SSO.",
                    )
                ]
            )
            cmp_inst.assess_scope_impact.return_value = LLMImpactResult(
                impacts=[
                    LLMImpactItem(
                        change_key="CHG-001",
                        impact_note="Advisory: Admin dashboard requires role-based access and new UI views.",
                    )
                ]
            )

            cmp_res = self.client.post(
                f"/api/projects/{proj['id']}/comparisons",
                json={"old_version_id": v1["id"], "new_version_id": v2["id"], "use_llm": True},
                headers=self.headers,
            )

        self.assertEqual(cmp_res.status_code, 200, cmp_res.text)
        data = cmp_res.json()
        self.assertEqual(data["summary"]["added"], 1)
        self.assertEqual(data["summary"]["modified"], 1)
        self.assertEqual(data["summary"]["no_longer_mentioned"], 1)

        # GET by comparison_id and project comparisons list
        fetched = self.client.get(f"/api/comparisons/{data['comparison_id']}", headers=self.headers)
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["comparison_id"], data["comparison_id"])

        listed = self.client.get(f"/api/projects/{proj['id']}/comparisons", headers=self.headers)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()), 1)

        # Deleting project cascades comparisons
        self.assertEqual(self.client.delete(f"/api/projects/{proj['id']}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get(f"/api/comparisons/{data['comparison_id']}", headers=self.headers).status_code, 404)


if __name__ == "__main__":
    unittest.main()
