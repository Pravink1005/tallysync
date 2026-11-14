"""Production Smoke Test Suite for TallyFlow Enterprise Unified Server.

Tests both the compiled React frontend serving and the FastAPI REST API
against live Tally Prime and the active SQLite/PostgreSQL database.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to path
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient
from backend.app.main import app

COMPANY = "Demo_new"


def run_smoke_tests():
    print("=" * 80)
    print("        TALLYFLOW ENTERPRISE - PRODUCTION SMOKE TEST SUITE")
    print("=" * 80)
    print()

    client = TestClient(app)
    passed = 0
    total = 12

    # 1. Test Static React Index Serving (Root Route)
    print("[1/10] Verifying compiled React SPA root (GET /)...", end=" ")
    r = client.get("/")
    assert r.status_code == 200, f"Expected 200, got {r.status_code}"
    assert "text/html" in r.headers.get("content-type", "")
    assert '<div id="root"></div>' in r.text
    print("PASS")
    passed += 1

    # 2. Test SPA Client-Side Fallback Route (GET /login)
    print("[2/10] Verifying SPA fallback routing (GET /login)...", end=" ")
    r = client.get("/login")
    assert r.status_code == 200
    assert '<div id="root"></div>' in r.text
    print("PASS")
    passed += 1

    # 3. Test Static Assets Serving
    print("[3/10] Verifying compiled CSS asset serving...", end=" ")
    # Find compiled CSS file in dist/assets
    assets = list((ROOT_DIR / "frontend" / "dist" / "assets").glob("*.css"))
    assert len(assets) > 0, "No CSS assets found in frontend/dist/assets"
    css_name = assets[0].name
    r = client.get(f"/assets/{css_name}")
    assert r.status_code == 200
    assert "text/css" in r.headers.get("content-type", "")
    print(f"PASS ({css_name})")
    passed += 1

    # 4. Test Public Health Check API
    print("[4/10] Verifying Health Check API (GET /api/health)...", end=" ")
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert "tally_online" in data
    print(f"PASS (Tally Online: {data['tally_online']})")
    passed += 1

    # 5. Test Admin Login & JWT Issuance
    print("[5/10] Verifying Admin Authentication (POST /api/auth/login)...", end=" ")
    r = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin@2026Secure"},
    )
    assert r.status_code == 200, f"Login failed: {r.status_code} {r.text}"
    token_data = r.json()
    assert "access_token" in token_data
    assert token_data["role"] == "admin"
    admin_token = token_data["access_token"]
    headers = {"Authorization": f"Bearer {admin_token}"}
    print("PASS")
    passed += 1

    # 6. Test Current User Profile (GET /api/auth/me)
    print("[6/10] Verifying User Profile endpoint (GET /api/auth/me)...", end=" ")
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 200
    me = r.json()
    assert me["username"] == "admin"
    assert me["role"] == "admin"
    print("PASS")
    passed += 1

    # 7. Test Company Scope (GET /api/companies)
    print("[7/10] Verifying Company Scope query (GET /api/companies)...", end=" ")
    r = client.get("/api/companies", headers=headers)
    assert r.status_code == 200
    comps_data = r.json()
    comps = comps_data.get("companies", [])
    assert isinstance(comps, list)
    print(f"PASS (Loaded companies: {comps})")
    passed += 1

    # 8. Test Master Ledgers Autocomplete (GET /api/masters)
    print("[8/10] Verifying Masters Autocomplete (GET /api/masters?company=Demo_new)...", end=" ")
    r = client.get(f"/api/masters?company={COMPANY}", headers=headers)
    assert r.status_code == 200
    masters = r.json()
    assert "vendors" in masters
    assert "items" in masters
    assert "banks" in masters
    print(f"PASS ({len(masters.get('vendors', []))} vendors, {len(masters.get('items', []))} items)")
    passed += 1

    # 9. Test Paginated Unpaid Bills (GET /api/bills/unpaid)
    print("[9/10] Verifying Paginated Unpaid Bills (GET /api/bills/unpaid)...", end=" ")
    r = client.get(f"/api/bills/unpaid?company={COMPANY}&page=1&page_size=10", headers=headers)
    assert r.status_code == 200
    bills = r.json()
    assert "items" in bills
    assert "total" in bills
    print(f"PASS ({bills.get('total', 0)} total unpaid bills)")
    passed += 1

    # 10. Test Audit Logs Pagination (GET /api/audit/logs)
    print("[10/12] Verifying MCA Rule 3(1) Audit Logs (GET /api/audit/logs)...", end=" ")
    r = client.get(f"/api/audit/logs?company={COMPANY}&page=1&page_size=15", headers=headers)
    assert r.status_code == 200
    logs = r.json()
    assert "items" in logs
    assert "total" in logs
    print(f"PASS ({logs.get('total', 0)} audit records logged)")
    passed += 1

    # 11. Test User List (GET /api/users)
    print("[11/12] Verifying User Registry retrieval (GET /api/users)...", end=" ")
    r = client.get("/api/users", headers=headers)
    assert r.status_code == 200
    user_list = r.json()
    assert len(user_list) >= 1
    admin_u = next((u for u in user_list if u["username"] == "admin"), None)
    assert admin_u is not None
    assert admin_u["role"] == "admin"
    print(f"PASS ({len(user_list)} registered users)")
    passed += 1

    # 12. Test Updating User Full Name & Permissions (PATCH /api/users/{username})
    print("[12/12] Verifying User Update & Admin Name Change (PATCH /api/users/admin)...", end=" ")
    r = client.patch(
        "/api/users/admin",
        json={"full_name": "System Administrator"},
        headers=headers,
    )
    assert r.status_code == 200
    updated_admin = r.json()
    assert updated_admin["full_name"] == "System Administrator"
    print("PASS")
    passed += 1

    print()
    print("=" * 80)
    print(f"       RESULT: {passed}/{total} PRODUCTION SMOKE TESTS PASSED (100% PASS)")
    print("=" * 80)
    print()


if __name__ == "__main__":
    run_smoke_tests()
