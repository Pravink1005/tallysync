"""Cash rules: single payment limit (hard, no exceptions) + day notice (s.40A(3)) + CA report."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from backend.app.models import AppSetting, PendingEntry
from backend.app.routers import payments as payments_router
from backend.app.services import cash_limit, tally_gateway
from src import tally_connection as tc
from src import tally_service

PAY = {"company": "QA_Company_B", "vendor": "Ravi Traders", "ref": "On Account", "payment_mode": "Cash",
       "payment_date": "2026-11-21", "amount": 4000}


class Tally:
    def __init__(self):
        self.online = True
        self.txns = []      # supplier statement transactions already in Tally
        self.posted = []


@pytest.fixture
def tally(monkeypatch, tmp_path, TestingSessionLocal):
    t = Tally()
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        db.query(AppSetting).delete()
        db.commit()
    monkeypatch.setattr(tc, "_config_file", lambda: tmp_path / "tally_connection.json")
    monkeypatch.setattr(tc, "_state", {"host": "127.0.0.1", "port": 9000, "user_chosen": False, "exe": ""})
    monkeypatch.setattr(tc, "_loaded", True)
    reachable = lambda: t.online  # noqa: E731
    monkeypatch.setattr(payments_router, "is_tally_reachable", reachable)
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", reachable)
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"cash": ["Cash", "Petty Cash"]})
    monkeypatch.setattr(tally_gateway, "fetch_vendor_statement", lambda c, v: {"transactions": list(t.txns)})
    monkeypatch.setattr(tally_gateway, "clear_read_cache", lambda: None)
    monkeypatch.setattr(tally_gateway, "find_existing_bill", lambda c, v, r: None)

    def fake_payment(**kw):
        t.posted.append(kw)
        return True, "Payment recorded", {}
    monkeypatch.setattr(payments_router, "create_payment_transaction", fake_payment)
    monkeypatch.setattr(tally_gateway, "create_payment_transaction", fake_payment)
    return t


def cash_txn(amount, date="20261121", ledger="Cash"):
    return {"date": date, "paid_amount": amount, "bill_amount": 0, "ledgers": ["Ravi Traders", ledger]}


def test_default_rules(client, customer_b_headers, tally):
    rule = client.get("/api/settings/cash-limit", headers=customer_b_headers).json()
    assert rule == {"single_limit": 10000.0, "day_notice": True, "day_limit": 10000.0}


# ---- single payment: hard limit, nobody can bypass -------------------------
def test_exactly_10000_is_allowed(client, customer_b_headers, tally):
    assert client.post("/api/payments", json={**PAY, "amount": 10000}, headers=customer_b_headers).status_code == 201


def test_above_10000_blocked_for_staff(client, customer_b_headers, tally):
    res = client.post("/api/payments", json={**PAY, "amount": 10000.5}, headers=customer_b_headers)
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "cash_limit" and "cannot be more than Rs. 10,000" in res.json()["detail"]["message"]
    assert tally.posted == []


def test_above_10000_blocked_for_admin_too_even_when_confirming(client, superadmin_headers, tally):
    res = client.post("/api/payments", json={**PAY, "amount": 15000, "confirm_over_limit": True}, headers=superadmin_headers)
    assert res.status_code == 409 and res.json()["detail"]["code"] == "cash_limit"
    assert tally.posted == []


def test_above_10000_blocked_offline_too(client, customer_b_headers, tally):
    tally.online = False
    res = client.post("/api/payments", json={**PAY, "amount": 12000}, headers=customer_b_headers)
    assert res.status_code == 409


def test_non_cash_has_no_limit(client, customer_b_headers, tally):
    upi = {**PAY, "payment_mode": "UPI", "instrument_ref": "ABC123456789", "bank_account": "HDFC Bank", "amount": 90000}
    assert client.post("/api/payments", json=upi, headers=customer_b_headers).status_code == 201


def test_editing_a_waiting_cash_payment_above_limit_is_refused(client, customer_b_headers, tally, TestingSessionLocal):
    from backend.app.models import User as _U
    with TestingSessionLocal() as db:
        u = db.query(_U).filter(_U.username == "qa_customer_b").first()
        if "pending" not in (u.permissions or ""):
            u.permissions = (u.permissions or "") + ",pending"
            db.commit()
    tally.online = False
    body = client.post("/api/payments", json=PAY, headers=customer_b_headers).json()
    res = client.put(f"/api/pending/{body['pending_id']}", json={**PAY, "amount": 20000}, headers=customer_b_headers)
    assert res.status_code == 409 and "cannot be more than" in res.json()["detail"]


# ---- day notice: information, user confirms -------------------------------
def test_three_payments_of_10000_same_day_allowed_with_confirmation(client, customer_b_headers, tally, monkeypatch):
    logged = []
    monkeypatch.setattr(cash_limit, "log_activity", lambda **kw: logged.append(kw))
    tally.txns = [cash_txn(10000), cash_txn(10000)]
    res = client.post("/api/payments", json={**PAY, "amount": 10000}, headers=customer_b_headers)
    assert res.status_code == 409
    d = res.json()["detail"]
    assert d["code"] == "cash_day_notice" and d["total"] == 30000 and "40A(3)" in d["message"]
    res = client.post("/api/payments", json={**PAY, "amount": 10000, "confirm_over_limit": True}, headers=customer_b_headers)
    assert res.status_code == 201 and len(tally.posted) == 1
    assert logged[-1]["action"] == "CASH_DAY_NOTICE_CONFIRMED" and logged[-1]["new_values"]["day_total"] == 30000


def test_no_notice_within_day_limit(client, customer_b_headers, tally):
    tally.txns = [cash_txn(6000)]
    assert client.post("/api/payments", json=PAY, headers=customer_b_headers).status_code == 201  # 10000 total


def test_other_days_and_bank_payments_do_not_count(client, customer_b_headers, tally):
    tally.txns = [cash_txn(9000, date="20261120"), cash_txn(50000, ledger="HDFC Bank")]
    assert client.post("/api/payments", json=PAY, headers=customer_b_headers).status_code == 201


def test_petty_cash_counts(client, customer_b_headers, tally):
    tally.txns = [cash_txn(7000, ledger="Petty Cash")]
    assert client.post("/api/payments", json=PAY, headers=customer_b_headers).json()["detail"]["code"] == "cash_day_notice"


def test_offline_cash_waiting_counts_for_notice(client, customer_b_headers, tally):
    tally.online = False
    assert client.post("/api/payments", json={**PAY, "amount": 8000}, headers=customer_b_headers).json()["queued"]
    res = client.post("/api/payments", json={**PAY, "amount": 5000}, headers=customer_b_headers)
    assert res.json()["detail"]["code"] == "cash_day_notice" and "could not be checked" in res.json()["detail"]["message"]
    assert client.post("/api/payments", json={**PAY, "amount": 5000, "confirm_over_limit": True},
                       headers=customer_b_headers).json()["queued"]


def test_waiting_cash_posts_without_new_checks(client, superadmin_headers, customer_b_headers, tally):
    tally.online = False
    client.post("/api/payments", json={**PAY, "amount": 9000}, headers=customer_b_headers)
    tally.online = True
    tally.txns = [cash_txn(9000)]  # cash entered in Tally meanwhile: only information now
    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 1


def test_day_notice_can_be_turned_off(client, superadmin_headers, customer_b_headers, tally):
    client.put("/api/settings/cash-limit", json={"single_limit": 10000, "day_notice": False, "day_limit": 10000},
               headers=superadmin_headers)
    tally.txns = [cash_txn(10000)]
    assert client.post("/api/payments", json=PAY, headers=customer_b_headers).status_code == 201


# ---- rule changes ----------------------------------------------------------
def test_only_admin_changes_rules_and_it_is_audited(client, superadmin_headers, customer_b_headers, tally, monkeypatch):
    logged = []
    monkeypatch.setattr(cash_limit, "log_activity", lambda **kw: logged.append(kw))
    new = {"single_limit": 5000, "day_notice": True, "day_limit": 10000}
    assert client.put("/api/settings/cash-limit", json=new, headers=customer_b_headers).status_code == 403
    assert client.put("/api/settings/cash-limit", json=new, headers=superadmin_headers).status_code == 200
    assert "10,000 -> Rs. 5,000" in logged[-1]["diff_summary"]
    assert client.post("/api/payments", json={**PAY, "amount": 6000}, headers=customer_b_headers).status_code == 409


def test_cash_status(client, customer_b_headers, tally):
    tally.txns = [cash_txn(6000)]
    st = client.get("/api/payments/cash-status", params={"company": "QA_Company_B", "vendor": "Ravi Traders",
                                                         "date": "2026-11-21"}, headers=customer_b_headers).json()
    assert st["paid_today"] == 6000 and st["single_limit"] == 10000 and st["day_notice"] is True


# ---- CA report ---------------------------------------------------------------
def test_cash_payments_read_from_tally_xml(monkeypatch):
    reply = """<ENVELOPE><BODY><DATA><COLLECTION>
      <VOUCHER><DATE>20261121</DATE><VOUCHERTYPENAME>Payment</VOUCHERTYPENAME><VOUCHERNUMBER>7</VOUCHERNUMBER>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Ravi Traders</LEDGERNAME><AMOUNT>-10000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Cash</LEDGERNAME><AMOUNT>10000.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
      <VOUCHER><DATE>20261121</DATE><VOUCHERTYPENAME>Payment</VOUCHERTYPENAME><VOUCHERNUMBER>8</VOUCHERNUMBER>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Ravi Traders</LEDGERNAME><AMOUNT>-5000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>HDFC Bank</LEDGERNAME><AMOUNT>5000.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
      <VOUCHER><DATE>20261121</DATE><VOUCHERTYPENAME>Receipt</VOUCHERTYPENAME><VOUCHERNUMBER>9</VOUCHERNUMBER>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Cash</LEDGERNAME><AMOUNT>-3000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Customer X</LEDGERNAME><AMOUNT>3000.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
    </COLLECTION></DATA></BODY></ENVELOPE>"""
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: True)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda *a, **k: reply)
    rows = tally_service.get_cash_payments("Acme", "20261101", "20261130", {"cash"})
    assert rows == [{"date": "20261121", "party": "Ravi Traders", "amount": 10000.0, "voucher_no": "7", "type": "Payment"}]


def test_ca_report_lists_supplier_days_above_limit(client, superadmin_headers, customer_b_headers, tally, monkeypatch):
    tally.txns = [cash_txn(10000), cash_txn(10000)]
    client.post("/api/payments", json={**PAY, "amount": 10000, "confirm_over_limit": True}, headers=customer_b_headers)
    monkeypatch.setattr(tally_gateway, "_tally_host", lambda: "127.0.0.1")
    monkeypatch.setattr(tally_gateway, "_tally_port", lambda: 9000)
    monkeypatch.setattr(tally_service, "get_cash_payments", lambda c, f, t, n, host=None, port=None: [
        {"date": "20261121", "party": "Ravi Traders", "amount": 10000.0, "voucher_no": str(i), "type": "Payment"}
        for i in range(3)] + [{"date": "20261121", "party": "Small Shop", "amount": 900.0, "voucher_no": "9", "type": "Payment"}])
    params = {"company": "QA_Company_B", "date_from": "2026-11-01", "date_to": "2026-11-30"}
    assert client.get("/api/reports/cash-day", params=params, headers=customer_b_headers).status_code == 403
    rep = client.get("/api/reports/cash-day", params=params, headers=superadmin_headers).json()
    assert len(rep["rows"]) == 1
    row = rep["rows"][0]
    assert (row["supplier"], row["payments"], row["total"], row["date_display"]) == ("Ravi Traders", 3, 30000.0, "21-11-2026")
    assert row["confirmed_by"] == ["qa_customer_b"]
    xl = client.get("/api/reports/cash-day", params={**params, "format": "xlsx"}, headers=superadmin_headers)
    assert xl.status_code == 200 and xl.content[:2] == b"PK"
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(xl.content)).active
    assert ws["B5"].value == "Ravi Traders" and ws["D5"].value == 30000


@pytest.fixture(autouse=True)
def _payment_rule_off_here(monkeypatch):
    """These tests are about something else (cash limit, queue order, folders); the no-advance rule has its own tests (test_no_advance_payments.py)."""
    from backend.app.routers import payments as _payments
    monkeypatch.setattr(_payments, "require_open_bill", lambda db, req: None)
