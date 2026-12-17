"""Unit tests for MCA Audit Trail queries, PDF/Excel streaming, and User Management CRUD."""

from __future__ import annotations

import io
import openpyxl
import pytest
from fastapi.testclient import TestClient


def test_audit_logs_requires_admin(client: TestClient, customer_a_headers: dict):
    """Customer accounts receive 403 Forbidden on audit trail logs."""
    res = client.get("/api/audit/logs", headers=customer_a_headers)
    assert res.status_code == 403
    assert "Administrative privileges required" in res.json()["detail"]


def test_audit_logs_pagination_and_query(client: TestClient, superadmin_headers: dict):
    """Admin can query audit logs with server-side pagination."""
    res = client.get("/api/audit/logs?page=1&page_size=15", headers=superadmin_headers)
    assert res.status_code == 200
    data = res.json()
    assert "items" in data
    assert "total" in data
    assert data["page"] == 1
    assert data["page_size"] == 15
    assert len(data["items"]) <= 15


def test_audit_pdf_stream(client: TestClient, superadmin_headers: dict):
    """GET /api/audit/pdf streams valid PDF binary."""
    res = client.get("/api/audit/pdf", headers=superadmin_headers)
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.content[:4] == b"%PDF"


def test_audit_excel_stream(client: TestClient, superadmin_headers: dict):
    """GET /api/audit/excel streams valid Excel workbook."""
    res = client.get("/api/audit/excel", headers=superadmin_headers)
    assert res.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in res.headers["content-type"]
    wb = openpyxl.load_workbook(io.BytesIO(res.content))
    assert "Audit_Trail" in wb.sheetnames


def test_audit_actions_catalog_requires_admin_and_lists_all_actions(client: TestClient, superadmin_headers: dict, customer_a_headers: dict):
    """GET /api/audit/actions is admin-only and includes Journal, Invoice, BRS, and TDS actions."""
    assert client.get("/api/audit/actions", headers=customer_a_headers).status_code == 403
    res = client.get("/api/audit/actions", headers=superadmin_headers)
    assert res.status_code == 200, res.text
    actions = res.json()["actions"]
    assert actions == sorted(set(actions))
    for expected in ("JOURNAL_CREATED", "JOURNAL_DELETED", "INVOICE_CREATED", "BANK_RECON_FINISHED", "TDS_CHALLAN_PAID"):
        assert expected in actions


def test_user_management_crud_lifecycle(client: TestClient, superadmin_headers: dict, customer_a_headers: dict):
    """Admin-only User Management CRUD with mutual exclusivity and status toggling."""
    # 1. Non-admin blocked
    forbidden_res = client.get("/api/users", headers=customer_a_headers)
    assert forbidden_res.status_code == 403

    # 2. List users
    list_res = client.get("/api/users", headers=superadmin_headers)
    assert list_res.status_code == 200
    users = list_res.json()
    assert any(u["username"] == "superadmin" for u in users)

    # 3. Create new user with specific company and permissions
    create_res = client.post(
        "/api/users",
        json={
            "username": "qa_temp_user",
            "password": "TempUserPass123!",
            "role": "customer",
            "full_name": "Temporary QA User",
            "email": "temp_qa@example.com",
            "company_scope_mode": "specific",
            "assigned_companies": ["QA_Company_A"],
            "feature_access_mode": "specific",
            "permissions": ["unpaid_bills"],
        },
        headers=superadmin_headers,
    )
    assert create_res.status_code == 201
    created_data = create_res.json()
    assert created_data["username"] == "qa_temp_user"
    assert created_data["assigned_companies"] == ["QA_Company_A"]
    assert created_data["permissions"] == ["unpaid_bills"]

    # 4. Patch user: switch to 'ALL' companies
    patch_res = client.patch(
        "/api/users/qa_temp_user",
        json={
            "full_name": "Updated QA User",
            "company_scope_mode": "all",
            "assigned_companies": [],
        },
        headers=superadmin_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["assigned_companies"] == ["ALL"]
    assert patch_res.json()["full_name"] == "Updated QA User"

    # 5. Toggle status (suspend)
    toggle_res = client.post("/api/users/qa_temp_user/toggle", headers=superadmin_headers)
    assert toggle_res.status_code == 200
    assert toggle_res.json()["is_active"] is False

    # 6. Delete user
    del_res = client.delete("/api/users/qa_temp_user", headers=superadmin_headers)
    assert del_res.status_code == 200
    assert del_res.json()["success"] is True

    # Confirm deletion
    get_del = client.patch("/api/users/qa_temp_user", json={"full_name": "Ghost"}, headers=superadmin_headers)
    assert get_del.status_code == 404
