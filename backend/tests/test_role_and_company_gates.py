"""Role, Feature Permission, and Company Scope Gate tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_customer_without_pay_bill_permission_blocked(client: TestClient, customer_a_headers: dict):
    """Customer 'qa_customer_a' lacks 'pay_bill' permission and must receive 403 Forbidden."""
    res = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_A",
            "ref": "INV-QA-001",
            "vendor": "QA Supplier",
            "payment_mode": "Cash",
            "payment_date": "2026-11-12",
            "amount": 1500.0,
        },
        headers=customer_a_headers,
    )
    assert res.status_code == 403
    assert "pay_bill" in res.json()["detail"]


def test_customer_without_add_bill_permission_blocked(client: TestClient, customer_b_headers: dict):
    """Customer 'qa_customer_b' lacks 'add_bill' permission and must receive 403 Forbidden on bill write ops."""
    # POST /api/bills
    res = client.post(
        "/api/bills",
        json={
            "company": "QA_Company_B",
            "vendor": "QA Supplier",
            "ref": "INV-QA-002",
            "date": "2026-11-12",
            "amount": 2500.0,
            "item": "Test Item",
        },
        headers=customer_b_headers,
    )
    assert res.status_code == 403
    assert "add_bill" in res.json()["detail"]

    # PUT /api/bills/INV-QA-002
    res_put = client.put(
        "/api/bills/INV-QA-002",
        json={
            "company": "QA_Company_B",
            "vendor": "QA Supplier",
            "date": "2026-11-12",
            "amount": 3000.0,
            "item": "Updated Item",
        },
        headers=customer_b_headers,
    )
    assert res_put.status_code == 403
    assert "add_bill" in res_put.json()["detail"]

    # DELETE /api/bills/INV-QA-002
    res_del = client.request(
        "DELETE",
        "/api/bills/INV-QA-002",
        json={"company": "QA_Company_B", "reason": "Test delete"},
        headers=customer_b_headers,
    )
    assert res_del.status_code == 403
    assert "add_bill" in res_del.json()["detail"]


def test_customer_without_unpaid_bills_permission_blocked(client: TestClient, customer_b_headers: dict):
    """Customer 'qa_customer_b' lacks 'unpaid_bills' permission and must receive 403 on GET /api/bills/unpaid."""
    res = client.get("/api/bills/unpaid?company=QA_Company_B", headers=customer_b_headers)
    assert res.status_code == 403
    assert "unpaid_bills" in res.json()["detail"]


def test_customer_company_scope_enforcement_across_endpoints(client: TestClient, customer_a_headers: dict):
    """Customer assigned ONLY to QA_Company_A must receive 403 when probing QA_Company_B on every endpoint."""
    target_comp = "QA_Company_B"

    # 1. Masters autocomplete
    res = client.get(f"/api/masters?company={target_comp}", headers=customer_a_headers)
    assert res.status_code == 403
    assert "not authorized to access company" in res.json()["detail"]

    # 2. Bank addition
    res = client.post(
        "/api/masters/banks",
        json={"company": target_comp, "bank_name": "QA Bank"},
        headers=customer_a_headers,
    )
    assert res.status_code == 403
    assert "not authorized to access company" in res.json()["detail"]

    # 3. Unpaid bills query
    res = client.get(f"/api/bills/unpaid?company={target_comp}", headers=customer_a_headers)
    assert res.status_code == 403
    assert "not authorized to access company" in res.json()["detail"]

    # 4. Bill creation
    res = client.post(
        "/api/bills",
        json={
            "company": target_comp,
            "vendor": "QA Vendor",
            "ref": "INV-QA-999",
            "date": "2026-11-12",
            "amount": 1000.0,
            "item": "QA Item",
        },
        headers=customer_a_headers,
    )
    assert res.status_code == 403
    assert "not authorized to access company" in res.json()["detail"]

    # 5. Bill edit
    res = client.put(
        "/api/bills/INV-QA-999",
        json={
            "company": target_comp,
            "vendor": "QA Vendor",
            "date": "2026-11-12",
            "amount": 1200.0,
            "item": "QA Item",
        },
        headers=customer_a_headers,
    )
    assert res.status_code == 403
    assert "not authorized to access company" in res.json()["detail"]

    # 6. Bill delete
    res = client.request(
        "DELETE",
        "/api/bills/INV-QA-999",
        json={"company": target_comp, "reason": "Unauthorized probe"},
        headers=customer_a_headers,
    )
    assert res.status_code == 403
    assert "not authorized to access company" in res.json()["detail"]

    # 7. Vendor statement
    res = client.get(f"/api/vendors/QA_Vendor/statement?company={target_comp}", headers=customer_a_headers)
    assert res.status_code == 403


def test_offline_tally_returns_503(client: TestClient, superadmin_headers: dict, monkeypatch):
    """When Tally Prime on port 9000 is offline, operational endpoints return 503 Service Unavailable."""
    monkeypatch.setattr("backend.app.services.tally_gateway.is_tally_reachable", lambda: False)
    # Masters lookup for any company
    res = client.get("/api/masters?company=QA_Company_A", headers=superadmin_headers)
    assert res.status_code == 503
    assert "offline or unreachable" in res.json()["detail"].lower()

    # Bill creation: no longer refused; saved and posted when Tally is back.
    monkeypatch.setattr("backend.app.routers.bills.is_tally_reachable", lambda: False)
    res_bill = client.post(
        "/api/bills",
        json={
            "company": "QA_Company_A",
            "vendor": "QA Vendor",
            "ref": "INV-QA-503",
            "date": "2026-11-12",
            "amount": 1000.0,
            "item": "QA Item",
        },
        headers=superadmin_headers,
    )
    assert res_bill.status_code == 201
    assert res_bill.json()["queued"] is True
    assert client.delete(f"/api/pending/{res_bill.json()['pending_id']}", headers=superadmin_headers).status_code == 200
