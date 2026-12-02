"""Edit / delete bill endpoints (Tally calls mocked). Guards against the
v2.0.6 regression where both endpoints crashed with NameError."""

from __future__ import annotations

from fastapi.testclient import TestClient

from fastapi import HTTPException

from backend.app.routers import bills as bills_router


def _refuse(company, ref, action, vendor=None):
    raise HTTPException(409, f"Bill '{ref}' cannot be {action}")

OPEN_BILL = {"company": "Acme", "vendor": "Ravi Traders", "ref": "INV-9", "date": "2026-11-17",
             "amount": 1000.0, "item": "Chairs"}


def test_edit_open_bill(client: TestClient, superadmin_headers, monkeypatch):
    calls = []
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: OPEN_BILL)
    monkeypatch.setattr(bills_router, "update_bill_transaction",
                        lambda **kw: calls.append(kw) or (True, "Bill #INV-9 updated"))
    res = client.put("/api/bills/INV-9", json={"company": "Acme", "vendor": "Ravi Traders", "item": "Chairs",
                                               "group": "Fixed Assets", "amount": 1200, "date": "2026-11-17"},
                     headers=superadmin_headers)
    assert res.status_code == 200, res.text
    assert calls and calls[0]["amount"] == 1200 and calls[0]["orig_ref"] == "INV-9"


def test_edit_paid_or_unknown_bill_is_refused(client: TestClient, superadmin_headers, monkeypatch):
    monkeypatch.setattr(bills_router, "open_bill_for_change", _refuse)
    res = client.put("/api/bills/INV-9", json={"company": "Acme", "vendor": "X", "item": "Chairs",
                                               "amount": 5, "date": "2026-11-17"}, headers=superadmin_headers)
    assert res.status_code == 409


def test_delete_open_bill(client: TestClient, superadmin_headers, monkeypatch):
    calls = []
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: OPEN_BILL)
    monkeypatch.setattr(bills_router, "delete_bill_transaction",
                        lambda **kw: calls.append(kw) or (True, "Bill #INV-9 deleted"))
    res = client.request("DELETE", "/api/bills/INV-9", json={"company": "Acme", "reason": "Entered twice"},
                         headers=superadmin_headers)
    assert res.status_code == 200, res.text
    assert calls and calls[0]["ref"] == "INV-9"


def test_delete_not_found_in_tally(client: TestClient, superadmin_headers, monkeypatch):
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: OPEN_BILL)
    monkeypatch.setattr(bills_router, "delete_bill_transaction", lambda **kw: (False, "Bill not found in Tally Prime"))
    res = client.request("DELETE", "/api/bills/INV-9", json={"company": "Acme", "reason": "Entered twice"},
                         headers=superadmin_headers)
    assert res.status_code == 404
