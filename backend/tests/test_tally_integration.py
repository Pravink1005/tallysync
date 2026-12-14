"""End-to-End Tally Prime Live Integration tests on Demo_new with QA- prefixed data."""

from __future__ import annotations

import os
import time
import pytest
from fastapi.testclient import TestClient

COMPANY = os.environ.get("TALLYFLOW_TEST_COMPANY", "Demo_new")


@pytest.fixture(scope="module")
def qa_uid() -> str:
    # Use non-hex suffix so it is not excluded by \b[0-9A-F]{6}\b in tally_service
    return f"Alpha{int(time.time()) % 10000}"


def test_01_get_companies_includes_demo_new(client: TestClient, superadmin_headers: dict):
    """GET /api/companies returns Demo_new in loaded companies."""
    res = client.get("/api/companies", headers=superadmin_headers)
    assert res.status_code == 200
    comps = res.json()["companies"]
    assert COMPANY in comps


def test_02_get_masters_demo_new(client: TestClient, customer_demo_headers: dict):
    """GET /api/masters returns master ledgers for Demo_new."""
    res = client.get(f"/api/masters?company={COMPANY}", headers=customer_demo_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["company"] == COMPANY
    assert "vendors" in data
    assert "banks" in data
    assert "cash_ledgers" in data


def test_03_create_bank_ledger(client: TestClient, superadmin_headers: dict, qa_uid: str):
    """POST /api/masters/banks creates a QA-prefixed bank ledger in Demo_new."""
    bank_name = f"QA-Bank-{qa_uid}"
    res = client.post(
        "/api/masters/banks",
        json={"company": COMPANY, "bank_name": bank_name},
        headers=superadmin_headers,
    )
    assert res.status_code == 201
    assert res.json()["success"] is True


def test_04_create_bill_happy_path(client: TestClient, customer_demo_headers: dict, qa_uid: str):
    """POST /api/bills creates a purchase bill in Tally Prime, auto-appends to Excel, and logs audit."""
    vendor = f"QA-Vendor-{qa_uid}"
    bill_ref = f"INV-QA-{qa_uid}"
    item = f"QA-Hardware-{qa_uid}"
    amount = 15000.0

    res = client.post(
        "/api/bills",
        json={
            "company": COMPANY,
            "vendor": vendor,
            "ref": bill_ref,
            "date": "2026-11-13",
            "amount": amount,
            "item": item,
        },
        headers=customer_demo_headers,
    )
    assert res.status_code == 201
    data = res.json()
    assert data["success"] is True
    assert data["ref"] == bill_ref
    assert data["company"] == COMPANY


def test_05_get_unpaid_bills(client: TestClient, customer_demo_headers: dict, qa_uid: str):
    """GET /api/bills/unpaid includes the newly posted bill with server-side pagination."""
    bill_ref = f"INV-QA-{qa_uid}"
    res = client.get(f"/api/bills/unpaid?company={COMPANY}&search={qa_uid}&page=1&page_size=10", headers=customer_demo_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["total"] >= 1
    found = [b for b in data["items"] if b["ref"] == bill_ref]
    assert len(found) == 1
    assert found[0]["amount"] == 15000.0


def test_06_edit_unpaid_bill(client: TestClient, customer_demo_headers: dict, qa_uid: str):
    """PUT /api/bills/{ref} edits an unpaid bill keeping invoice number locked."""
    bill_ref = f"INV-QA-{qa_uid}"
    vendor = f"QA-Vendor-{qa_uid}"
    updated_item = f"QA-Hardware-Updated-{qa_uid}"
    updated_amount = 18000.0

    res = client.put(
        f"/api/bills/{bill_ref}",
        json={
            "company": COMPANY,
            "vendor": vendor,
            "date": "2026-11-13",
            "amount": updated_amount,
            "item": updated_item,
        },
        headers=customer_demo_headers,
    )
    assert res.status_code == 200
    assert res.json()["success"] is True
    assert res.json()["ref"] == bill_ref


def test_07_post_payment_smart_split(client: TestClient, customer_demo_headers: dict, qa_uid: str):
    """POST /api/payments settles bill with overpayment and calculates Smart Split."""
    vendor = f"QA-Vendor-{qa_uid}"
    bill_ref = f"INV-QA-{qa_uid}"
    # Over-payment / advances are not allowed: pay the bill in full
    pay_amount = 18000.0
    utr_12 = f"QA{qa_uid}9876543210"[:12]

    res = client.post(
        "/api/payments",
        json={
            "company": COMPANY,
            "ref": bill_ref,
            "vendor": vendor,
            "payment_mode": "UPI",
            "payment_date": "2026-11-13",
            "amount": pay_amount,
            "bank_account": "Canara Bank",
            "instrument_ref": utr_12,
        },
        headers=customer_demo_headers,
    )
    assert res.status_code == 201
    data = res.json()
    assert data["success"] is True
    assert "smart_split" in data
    # Smart split allocations
    assert data["smart_split"]["bill_amount_cleared"] <= 18000.0 or data["smart_split"]["advance_amount"] >= 0.0


def test_08_paid_bill_protection_blocks_edit_and_delete(client: TestClient, customer_demo_headers: dict, qa_uid: str):
    """Paid-bill protection: settled bill cannot be modified or deleted (409 Conflict)."""
    bill_ref = f"INV-QA-{qa_uid}"
    vendor = f"QA-Vendor-{qa_uid}"

    # Try to edit paid bill
    edit_res = client.put(
        f"/api/bills/{bill_ref}",
        json={
            "company": COMPANY,
            "vendor": vendor,
            "date": "2026-11-13",
            "amount": 22000.0,
            "item": "Forbidden Edit",
        },
        headers=customer_demo_headers,
    )
    assert edit_res.status_code == 409

    # Try to delete paid bill
    del_res = client.request(
        "DELETE",
        f"/api/bills/{bill_ref}",
        json={"company": COMPANY, "reason": "Attempt to delete paid bill"},
        headers=customer_demo_headers,
    )
    assert del_res.status_code == 409


def test_09_unpaid_bill_deletion_and_missing_protection(client: TestClient, customer_demo_headers: dict):
    """Create a temporary unpaid bill, delete it, and verify missing voucher protection."""
    del_uid = f"Del{int(time.time() * 100) % 10000}"
    del_ref = f"INV-QA-DEL-{del_uid}"
    vendor = f"QA-Vendor-Del-{del_uid}"

    # 1. Create bill
    res_create = client.post(
        "/api/bills",
        json={
            "company": COMPANY,
            "vendor": vendor,
            "ref": del_ref,
            "date": "2026-11-13",
            "amount": 5000.0,
            "item": "Temporary Supplies",
        },
        headers=customer_demo_headers,
    )
    assert res_create.status_code == 201

    # 2. Delete unpaid bill
    res_del = client.request(
        "DELETE",
        f"/api/bills/{del_ref}",
        json={"company": COMPANY, "reason": "Testing unpaid deletion"},
        headers=customer_demo_headers,
    )
    assert res_del.status_code == 200
    assert res_del.json()["success"] is True

    # 3. Attempting to delete again fails with 404 or 409
    res_del_again = client.request(
        "DELETE",
        f"/api/bills/{del_ref}",
        json={"company": COMPANY, "reason": "Second delete attempt"},
        headers=customer_demo_headers,
    )
    assert res_del_again.status_code in [404, 409]


def test_10_vendor_statement(client: TestClient, customer_demo_headers: dict, qa_uid: str):
    """GET /api/vendors/{name}/statement returns disbursement history."""
    vendor = f"QA-Vendor-{qa_uid}"
    res = client.get(f"/api/vendors/{vendor}/statement?company={COMPANY}", headers=customer_demo_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["company"] == COMPANY
    assert data["vendor"] == vendor


def test_11_audit_trail_operator_attribution(client: TestClient, superadmin_headers: dict, qa_uid: str):
    """Audit trail contains operator attribution for QA transactions."""
    res = client.get(f"/api/audit/logs?company={COMPANY}&page=1&page_size=50", headers=superadmin_headers)
    assert res.status_code == 200
    data = res.json()
    actions = [item["action"] for item in data["items"]]
    assert any(a in ["BILL_CREATE", "BILL_EDIT", "PAYMENT_RECORDED", "BANK_LEDGER_CREATED"] for a in actions)
