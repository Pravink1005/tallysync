"""Warn before posting the same supplier bill (same bill number) twice."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.routers import bills as bills_router
from backend.app.services import tally_gateway

BILL = {"company": "Acme", "vendor": "Ravi Traders", "ref": "INV-77", "date": "2026-11-17",
        "amount": 5000, "item": "Office chairs", "group": "Fixed Assets"}


def _online(monkeypatch, existing, posted):
    monkeypatch.setattr(bills_router, "is_tally_reachable", lambda: True)
    monkeypatch.setattr(bills_router, "find_existing_bill", lambda c, v, r: existing)
    monkeypatch.setattr(bills_router, "create_bill_transaction", lambda **kw: posted.append(kw) or (True, "posted"))


def test_duplicate_bill_is_refused_with_details(client: TestClient, superadmin_headers, monkeypatch):
    posted = []
    _online(monkeypatch, {"date": "2026-11-01", "amount": 5000.0, "voucher_no": "12", "ref": "INV-77"}, posted)
    res = client.post("/api/bills", json=BILL, headers=superadmin_headers)
    assert res.status_code == 409
    detail = res.json()["detail"]
    assert detail["code"] == "duplicate_bill" and "already in Tally" in detail["message"]
    assert posted == []


def test_duplicate_can_be_posted_when_user_confirms(client: TestClient, superadmin_headers, monkeypatch):
    posted = []
    _online(monkeypatch, {"date": "2026-11-01", "amount": 5000.0}, posted)
    res = client.post("/api/bills", json={**BILL, "allow_duplicate": True}, headers=superadmin_headers)
    assert res.status_code == 201 and len(posted) == 1


def test_new_bill_number_posts_normally(client: TestClient, superadmin_headers, monkeypatch):
    posted = []
    _online(monkeypatch, None, posted)
    assert client.post("/api/bills", json=BILL, headers=superadmin_headers).status_code == 201
    assert len(posted) == 1


def test_check_failure_does_not_block_posting(client: TestClient, superadmin_headers, monkeypatch):
    posted = []
    _online(monkeypatch, None, posted)

    def boom(c, v, r):
        raise RuntimeError("Tally busy")
    monkeypatch.setattr(bills_router, "find_existing_bill", boom)
    assert client.post("/api/bills", json=BILL, headers=superadmin_headers).status_code == 201


def test_find_existing_bill_matches_reference_or_bill_allocation(monkeypatch):
    statement = {"transactions": [
        {"date": "2026-11-01", "ref": "inv 77", "bill_amount": 5000, "allocations": []},
        {"date": "2026-11-02", "ref": "", "bill_amount": 900, "allocations": [{"name": "B-9"}]},
        {"date": "2026-11-03", "ref": "PAY-1", "bill_amount": 0, "paid_amount": 100, "allocations": [{"name": "X-1"}]},
    ]}
    monkeypatch.setattr(tally_gateway, "fetch_vendor_statement", lambda c, v: statement)
    assert tally_gateway.find_existing_bill("Acme", "Ravi", "INV-77") is None  # different number
    assert tally_gateway.find_existing_bill("Acme", "Ravi", "INV 77")["date"] == "2026-11-01"  # spaces/case ignored
    assert tally_gateway.find_existing_bill("Acme", "Ravi", "b-9")["amount"] == 900  # bill-wise reference
    assert tally_gateway.find_existing_bill("Acme", "Ravi", "X-1") is None  # payments are not bills
