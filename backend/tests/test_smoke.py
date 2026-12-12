import json
import sys
from pathlib import Path

# Allow running directly via `python tests/test_smoke.py` from `backend/`
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

SAMPLE_CLIENT_TEXT = (
    "Hey team, we need a customer portal with email and password login "
    "plus a clean admin dashboard. Make sure the dashboard loads super fast "
    "and works on mobile. We will decide on the launch deadline next week."
)

SAMPLE_REVISED_TEXT = (
    "Hey team, update on the customer portal: keep email and password login, "
    "and also add Google SSO login. The admin dashboard now needs CSV export "
    "and role-based permissions. Target launch date is May 15."
)


def run_smoke_test() -> None:
    print("1. Checking /health...")
    health = client.get("/health")
    assert health.status_code == 200, f"Health check failed: {health.text}"

    print("1b. Authenticating smoke test user...")
    smoke_creds = {"email": "smoke-test@briefready.local", "password": "smoke-test-password-123"}
    reg_res = client.post("/api/auth/register", json=smoke_creds)
    if reg_res.status_code == 409:
        reg_res = client.post("/api/auth/login", json=smoke_creds)
    assert reg_res.status_code in (200, 201), f"Auth failed: {reg_res.text}"
    headers = {"Authorization": f"Bearer {reg_res.json()['access_token']}"}

    print("2. Creating test project...")
    proj_res = client.post("/api/projects", json={"name": "Smoke Test Portal"}, headers=headers)
    assert proj_res.status_code == 200, f"Create project failed: {proj_res.text}"
    project_id = proj_res.json()["id"]

    print(f"3. Storing immutable request version in {project_id}...")
    ver_res = client.post(
        f"/api/projects/{project_id}/versions",
        json={"original_text": SAMPLE_CLIENT_TEXT},
        headers=headers,
    )
    assert ver_res.status_code == 200, f"Create version failed: {ver_res.text}"
    version_id = ver_res.json()["id"]

    print(f"4. Running Gemini extraction + evidence validation on {version_id}...")
    anl_res = client.post(
        f"/api/versions/{version_id}/analyze",
        json={"force_reanalysis": False},
        headers=headers,
    )
    assert anl_res.status_code == 200, f"Analysis failed ({anl_res.status_code}): {anl_res.text}"
    data = anl_res.json()

    print("5. Verifying SQLite persistence via GET /analysis...")
    reload_res = client.get(f"/api/versions/{version_id}/analysis", headers=headers)
    assert reload_res.status_code == 200, f"Reload failed: {reload_res.text}"
    assert reload_res.json()["analysis_id"] == data["analysis_id"]

    # Deterministic checks
    reqs = data["requirements"]
    assert len(reqs) >= 3, f"Expected at least 3 requirements, got {len(reqs)}"

    verified_count = 0
    for r in reqs:
        if r["evidence_verified"]:
            verified_count += 1
            span = r["evidence_spans"][0]
            extracted_slice = SAMPLE_CLIENT_TEXT[span["start"] : span["end"]]
            assert extracted_slice == r["source_quote"], (
                f"Offset mismatch on {r['id']}: slice={extracted_slice!r} != quote={r['source_quote']!r}"
            )

    assert verified_count >= 1, "No quotes were verified against source text."
    assert len(data["questions"]) >= 1, "Expected at least 1 clarification question."

    # Save real verified output as a fixture for Member 2 & Member 3
    fixture_path = BACKEND_ROOT.parent / "fixtures" / "live_smoke_analysis.json"
    fixture_path.parent.mkdir(parents=True, exist_ok=True)
    fixture_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    print("\n--- SMOKE TEST PASSED ---")
    print(f"Status: {data['status']} | Summary: {data['summary']}")
    for r in reqs:
        span_info = (
            f"[{r['evidence_spans'][0]['start']}:{r['evidence_spans'][0]['end']}]"
            if r["evidence_spans"]
            else "[no-span]"
        )
        print(f"  {r['id']} [{r['status'].upper()}] verified={r['evidence_verified']} {span_info} -> {r['title']}")
    print(f"\nGenerated {len(data['questions'])} clarification questions.")
    print(f"Saved live JSON fixture to: {fixture_path}")

    print("\n6a. Creating revised v2 version...", flush=True)
    v2_res = client.post(
        f"/api/projects/{project_id}/versions",
        json={"original_text": SAMPLE_REVISED_TEXT},
        headers=headers,
    )
    assert v2_res.status_code == 200, f"Create v2 failed: {v2_res.text}"
    v2_id = v2_res.json()["id"]

    print(f"6b. Analyzing v2 version {v2_id}...", flush=True)
    v2_anl_res = client.post(f"/api/versions/{v2_id}/analyze", json={"force_reanalysis": False}, headers=headers)
    assert v2_anl_res.status_code == 200, f"v2 analysis failed: {v2_anl_res.text}"

    print("6c. Running live Scope Comparison (v1 vs v2)...", flush=True)
    cmp_res = client.post(
        f"/api/projects/{project_id}/comparisons",
        json={"old_version_id": version_id, "new_version_id": v2_id, "use_llm": True},
        headers=headers,
    )
    assert cmp_res.status_code == 200, f"Comparison failed ({cmp_res.status_code}): {cmp_res.text}"
    cmp_data = cmp_res.json()

    reload_cmp = client.get(f"/api/comparisons/{cmp_data['comparison_id']}", headers=headers)
    assert reload_cmp.status_code == 200, f"Comparison reload failed: {reload_cmp.text}"
    assert len(cmp_data["changes"]) >= 2, "Expected scope comparison changes."

    cmp_fixture_path = BACKEND_ROOT.parent / "fixtures" / "live_smoke_comparison.json"
    cmp_fixture_path.write_text(json.dumps(cmp_data, indent=2), encoding="utf-8")

    print("\n--- SCOPE COMPARISON PASSED ---")
    print(f"Summary: {cmp_data['summary']}")
    for ch in cmp_data["changes"]:
        print(f"  [{ch['type'].upper()}] {ch['title']} -> {ch.get('explanation')}")
    print(f"Saved live comparison fixture to: {cmp_fixture_path}")


if __name__ == "__main__":
    run_smoke_test()