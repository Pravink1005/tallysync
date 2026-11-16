"""Unit and integration tests for Multi-Group Debit Ledgers (Fixed Assets, Direct/Indirect Expenses, Duties & Taxes, Sundry Creditors)."""

from __future__ import annotations

import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

from backend.app.main import app
from src.tally_service import get_master_ledgers, post_single_payment


def test_get_master_ledgers_multi_group_offline():
    """Verify get_master_ledgers provides categorized groups in offline fallback."""
    with patch("src.tally_service.check_tally_online", return_value=False):
        res = get_master_ledgers("Demo_new")
        assert "fixed_assets" in res
        assert "direct_expenses" in res
        assert "indirect_expenses" in res
        assert "duties_and_taxes" in res
        assert "debit_ledgers" in res

        # Ensure debit_ledgers has items with 'name' and 'group'
        assert len(res["debit_ledgers"]) > 0
        groups = {item["group"] for item in res["debit_ledgers"]}
        assert "Fixed Assets" in groups
        assert "Indirect Expenses" in groups
        assert "Duties & Taxes" in groups


@pytest.mark.live_tally  # reads real ledgers from the Demo_new company
def test_api_masters_endpoint_returns_debit_ledgers():
    """Verify GET /api/masters includes all 5 core Tally groups."""
    client = TestClient(app)
    # Login as admin
    login_res = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026Secure"})
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    res = client.get("/api/masters?company=Demo_new", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert "fixed_assets" in data
    assert "direct_expenses" in data
    assert "indirect_expenses" in data
    assert "duties_and_taxes" in data
    assert "debit_ledgers" in data
    assert len(data["debit_ledgers"]) > 0


def test_api_create_custom_ledger():
    """Verify POST /api/masters/ledgers creates a ledger under selected Tally group."""
    client = TestClient(app)
    login_res = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026Secure"})
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    with patch("backend.app.routers.masters.create_ledger_transaction", return_value=True):
        res = client.post(
            "/api/masters/ledgers",
            json={
                "company": "Demo_new",
                "ledger_name": "Office Ergonomic Chairs",
                "parent_group": "Fixed Assets",
            },
            headers=headers,
        )
        assert res.status_code == 201
        data = res.json()
        assert data["success"] is True
        assert "Office Ergonomic Chairs" in data["message"]
        assert "Fixed Assets" in data["message"]


def test_post_payment_with_asset_debit_group():
    """Verify post_single_payment handles debit_group='Fixed Assets' cleanly."""
    with patch("src.tally_service.check_tally_online", return_value=True), \
         patch("src.tally_service.ensure_master_ledger", return_value={"success": True}), \
         patch("src.tally_service.send_tally_xml", return_value="<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>"), \
         patch("src.tally_service.log_ui_voucher", return_value=True), \
         patch("src.tally_service.capture_tally_snapshot", return_value=None):

        res = post_single_payment(
            company="Demo_new",
            date_str="20261116",
            vendor_name="Apple MacBook Pro M3",
            amount=85000.0,
            payment_mode="Net Banking",
            bank_or_cash_ledger="Canara Bank",
            cheque_no="NEFT12345678",
            debit_group="Fixed Assets",
        )
        assert res.get("success") is True


def test_api_create_custom_group():
    """Verify POST /api/masters/groups creates an Account Group in Tally Prime."""
    client = TestClient(app)
    login_res = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026Secure"})
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    with patch("backend.app.routers.masters.create_group_transaction", return_value=True):
        res = client.post(
            "/api/masters/groups",
            json={
                "company": "Demo_new",
                "group_name": "Administrative Expenses",
                "parent_group": "Indirect Expenses",
            },
            headers=headers,
        )
        assert res.status_code == 201
        data = res.json()
        assert data["success"] is True
        assert "Administrative Expenses" in data["message"]
