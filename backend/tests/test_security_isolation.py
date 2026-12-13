import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import InvalidToken
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient

from app.core.security import AUTH_COOKIE_NAME, decrypt_text
from app.db.database import Base, get_db
from app.main import app
from app.schemas.analysis import (
    LLMExtractionResult,
    LLMQuestionItem,
    LLMRequirementItem,
)


class TestAuthIsolationAndEncryption(unittest.TestCase):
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

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _register(self, email: str, password: str = "supersecret123") -> dict:
        res = self.client.post("/api/auth/register", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    def test_auth_lifecycle_and_cookie_and_unauthenticated_rejection(self) -> None:
        # Unauthenticated calls must be rejected
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/api/projects").status_code, 401)
        self.assertEqual(self.client.post("/api/projects", json={"name": "Nope"}).status_code, 401)

        # Register user (cookie is set on TestClient + bearer token returned)
        reg = self._register("  Alice@Studio.COM ", "secretpass99")
        self.assertEqual(reg["user"]["email"], "alice@studio.com")
        self.assertIn(AUTH_COOKIE_NAME, self.client.cookies)

        # Duplicate registration fails with 409
        dup = self.client.post(
            "/api/auth/register",
            json={"email": "alice@studio.com", "password": "secretpass99"},
        )
        self.assertEqual(dup.status_code, 409)

        # /me works via cookie
        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["email"], "alice@studio.com")

        # Logout clears cookie session
        out = self.client.post("/api/auth/logout")
        self.assertEqual(out.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        # Wrong password fails with 401
        bad = self.client.post(
            "/api/auth/login",
            json={"email": "alice@studio.com", "password": "wrongpassword"},
        )
        self.assertEqual(bad.status_code, 401)

        # Correct login succeeds
        good = self.client.post(
            "/api/auth/login",
            json={"email": "alice@studio.com", "password": "secretpass99"},
        )
        self.assertEqual(good.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

        # Demo login works idempotently and seeds sample projects into the demo workspace
        self.client.cookies.clear()
        demo_first = self.client.post("/api/auth/demo")
        self.assertEqual(demo_first.status_code, 200, demo_first.text)
        self.assertEqual(demo_first.json()["user"]["email"], "judge-demo@briefready.app")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

        demo_projects = self.client.get("/api/projects")
        self.assertEqual(demo_projects.status_code, 200)
        self.assertCountEqual(
            [project["name"] for project in demo_projects.json()],
            ["Northstar Studio", "Pulse Commerce Portal", "Meridian Health Portal"],
        )
        for p in demo_projects.json():
            detail = self.client.get(f"/api/projects/{p['id']}")
            self.assertEqual(detail.status_code, 200)
            for v in detail.json()["versions"]:
                self.assertEqual(self.client.get(f"/api/versions/{v['id']}/analysis").status_code, 200)
            self.assertEqual(self.client.get(f"/api/projects/{p['id']}/brief").status_code, 200)

        demo_second = self.client.post("/api/auth/demo")
        self.assertEqual(demo_second.status_code, 200, demo_second.text)
        self.assertEqual(demo_second.json()["user"]["id"], demo_first.json()["user"]["id"])
        self.assertCountEqual(
            [project["id"] for project in self.client.get("/api/projects").json()],
            [project["id"] for project in demo_projects.json()],
        )

    def test_workspace_isolation_across_all_endpoints(self) -> None:
        user_a = self._register("alice@agency.com")
        headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
        self.client.cookies.clear()

        user_b = self._register("bob@agency.com")
        headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}
        self.client.cookies.clear()

        # User A creates project, two versions, analyses, brief, and comparison
        proj = self.client.post("/api/projects", json={"name": "NDA Project"}, headers=headers_a).json()
        v1_text = "Confidential NDA spec v1: build billing portal with Stripe."
        v2_text = "Confidential NDA spec v2: build billing portal with Stripe and SSO."
        v1 = self.client.post(
            f"/api/projects/{proj['id']}/versions",
            json={"original_text": v1_text},
            headers=headers_a,
        ).json()
        v2 = self.client.post(
            f"/api/projects/{proj['id']}/versions",
            json={"original_text": v2_text},
            headers=headers_a,
        ).json()

        mock_v1 = LLMExtractionResult(
            project_name="NDA Project",
            requirements=[
                LLMRequirementItem(
                    title="Stripe billing",
                    category="feature",
                    status="confirmed",
                    source_quote="Stripe",
                    reason=None,
                )
            ],
            questions=[
                LLMQuestionItem(
                    requirement_index=0,
                    question="Which Stripe plan tiers are needed?",
                    priority="medium",
                )
            ],
        )
        mock_v2 = LLMExtractionResult(
            project_name="NDA Project",
            requirements=[
                LLMRequirementItem(
                    title="Stripe billing and SSO",
                    category="feature",
                    status="confirmed",
                    source_quote="Stripe and SSO",
                    reason=None,
                )
            ],
            questions=[],
        )

        with patch("app.services.analysis_service.GeminiProvider") as MockProvider:
            inst = MockProvider.return_value
            inst.last_used_model = "mock-gemini"
            inst.extract_requirements.side_effect = [mock_v1, mock_v2]

            anl1 = self.client.post(f"/api/versions/{v1['id']}/analyze", json={}, headers=headers_a)
            self.assertEqual(anl1.status_code, 200)
            anl2 = self.client.post(f"/api/versions/{v2['id']}/analyze", json={}, headers=headers_a)
            self.assertEqual(anl2.status_code, 200)

        brief = self.client.post(f"/api/projects/{proj['id']}/brief", json={}, headers=headers_a).json()
        cmp_res = self.client.post(
            f"/api/projects/{proj['id']}/comparisons",
            json={"old_version_id": v1["id"], "new_version_id": v2["id"], "use_llm": False},
            headers=headers_a,
        ).json()

        # User B sees zero projects in their workspace list
        b_projects = self.client.get("/api/projects", headers=headers_b)
        self.assertEqual(b_projects.status_code, 200)
        self.assertEqual(b_projects.json(), [])

        # User B is blocked (404) from every single resource owned by User A
        anl1_id = anl1.json()["analysis_id"]
        blocked_requests = [
            ("GET", f"/api/projects/{proj['id']}"),
            ("DELETE", f"/api/projects/{proj['id']}"),
            ("GET", f"/api/projects/{proj['id']}/versions"),
            ("POST", f"/api/projects/{proj['id']}/versions", {"original_text": "hijack attempt"}),
            ("POST", f"/api/versions/{v1['id']}/analyze", {}),
            ("GET", f"/api/versions/{v1['id']}/analysis"),
            ("POST", f"/api/analyses/{anl1_id}/questions"),
            ("POST", f"/api/projects/{proj['id']}/brief", {}),
            ("GET", f"/api/projects/{proj['id']}/brief"),
            ("PATCH", f"/api/briefs/{brief['id']}", {"content": "tampered"}),
            ("POST", f"/api/projects/{proj['id']}/comparisons", {"old_version_id": v1["id"], "new_version_id": v2["id"], "use_llm": False}),
            ("GET", f"/api/projects/{proj['id']}/comparisons"),
            ("GET", f"/api/comparisons/{cmp_res['comparison_id']}"),
        ]
        for method, url, *body in blocked_requests:
            kwargs = {"headers": headers_b}
            if body:
                kwargs["json"] = body[0]
            resp = self.client.request(method, url, **kwargs)
            self.assertEqual(resp.status_code, 404, f"Expected 404 for {method} {url}, got {resp.status_code}")

    def test_sensitive_fields_encrypted_at_rest_in_database(self) -> None:
        user = self._register("nda@client.io")
        headers = {"Authorization": f"Bearer {user['access_token']}"}
        self.client.cookies.clear()

        secret_request = "TOP SECRET NDA: Project Falcon launches Q3 with Acme Corp."
        secret_brief = "# Project Falcon Brief\nConfidential budget and Acme Corp deliverables."

        proj = self.client.post("/api/projects", json={"name": "Falcon"}, headers=headers).json()
        ver = self.client.post(
            f"/api/projects/{proj['id']}/versions",
            json={"original_text": secret_request},
            headers=headers,
        ).json()

        mock_llm = LLMExtractionResult(
            project_name="Falcon",
            requirements=[
                LLMRequirementItem(
                    title="Q3 launch",
                    category="deadline",
                    status="confirmed",
                    source_quote="launches Q3",
                    reason=None,
                )
            ],
            questions=[],
        )
        with patch("app.services.analysis_service.GeminiProvider") as MockProvider:
            inst = MockProvider.return_value
            inst.last_used_model = "mock-gemini"
            inst.extract_requirements.return_value = mock_llm
            self.assertEqual(
                self.client.post(f"/api/versions/{ver['id']}/analyze", json={}, headers=headers).status_code,
                200,
            )

        brief = self.client.post(f"/api/projects/{proj['id']}/brief", json={}, headers=headers).json()
        patched = self.client.patch(
            f"/api/briefs/{brief['id']}",
            json={"content": secret_brief},
            headers=headers,
        )
        self.assertEqual(patched.status_code, 200)

        # Inspect raw SQLite columns directly (bypassing ORM TypeDecorator)
        with self.engine.connect() as conn:
            raw_request = conn.execute(
                text("SELECT original_text FROM request_versions WHERE id = :id"),
                {"id": ver["id"]},
            ).scalar_one()
            raw_brief = conn.execute(
                text("SELECT content FROM briefs WHERE id = :id"),
                {"id": brief["id"]},
            ).scalar_one()
            stored_pw_hash = conn.execute(
                text("SELECT password_hash FROM users WHERE id = :id"),
                {"id": user["user"]["id"]},
            ).scalar_one()

        self.assertNotIn("TOP SECRET NDA", raw_request)
        self.assertNotIn("Acme Corp", raw_request)
        self.assertTrue(raw_request.startswith("gAAAA"))
        self.assertEqual(decrypt_text(raw_request), secret_request)

        self.assertNotIn("Project Falcon Brief", raw_brief)
        self.assertNotIn("Acme Corp", raw_brief)
        self.assertTrue(raw_brief.startswith("gAAAA"))
        self.assertEqual(decrypt_text(raw_brief), secret_brief)

        self.assertTrue(stored_pw_hash.startswith("$2"))

        # Verify tampering with ciphertext fails authenticated decryption
        with self.engine.begin() as conn:
            tampered = raw_brief[:-4] + ("AAAA" if not raw_brief.endswith("AAAA") else "BBBB")
            conn.execute(
                text("UPDATE briefs SET content = :val WHERE id = :id"),
                {"val": tampered, "id": brief["id"]},
            )
        with self.assertRaises(InvalidToken):
            decrypt_text(tampered)


if __name__ == "__main__":
    unittest.main()
