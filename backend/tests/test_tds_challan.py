"""Paying TDS to the government from What to Pay: the month by section, the Tally voucher, and the checks before it."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import Decimal

import pytest

from backend.app.models import TdsDeposit, TdsEntry
from backend.app.services import tally_gateway, to_pay
from src import tally_service

CO = "QA_Company_A"


def entry(i, d, tds, ledger, label, status="posted", supplier="Blue Star"):
    return TdsEntry(id=i, company=CO, supplier=supplier, group_key=supplier.lower(), tax_year="2026-27", bill_date=d, invoice_no="B-" + i,
                    gross_amount=10000, gst_amount=0, base_amount=10000, mode="DEDUCT", outcome="DEDUCTED", rate=2, reason="r", tds_amount=tds,
                    net_payable=10000 - tds, choice="{}", warnings="[]", snapshot="{}", status=status, created_by="t", created_at=datetime.now(),
                    tds_ledger=ledger, section_label=label)


@pytest.fixture
def month(TestingSessionLocal, monkeypatch):
    posted = []
    monkeypatch.setattr(tally_gateway, "pay_tds_challan_transaction",
                        lambda company, date, bank, lines, challan, label, user, role: posted.append((company, date, bank, lines, challan, label)) or (True, "posted", {"success": True}))
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.query(TdsDeposit).delete()
        db.add_all([entry("A", "2026-11-03", 200, "TDS Payable - Rent", "Rent - Sl. 2(ii)(a)"), entry("B", "2026-11-20", 300, "TDS Payable - Rent", "Rent - Sl. 2(ii)(a)", supplier="Kokila"),
                    entry("C", "2026-11-25", 1000, "TDS Payable - Contractor", "Contractor - Sl. 6(i)(b)"), entry("D", "2026-12-01", 999, "TDS Payable - Rent", "Rent")])
        db.commit()
    yield posted
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.query(TdsDeposit).delete()
        db.commit()


BODY = {"company": CO, "month": "2026-11", "bank_account": "Canara Bank", "paid_on": "2026-12-05", "challan_no": "0510308 05122026 12345"}


def test_the_month_is_shown_by_section_before_paying(client, superadmin_headers, month):
    m = client.get(f"/api/reports/to-pay/tds-month?company={CO}&month=2026-11", headers=superadmin_headers).json()
    assert m["total"] == 1500 and m["due_date"] == "2026-12-07" and m["pending"] == 0 and not m["paid"]
    assert [(l["ledger"], l["amount"], l["bills"], l["suppliers"]) for l in m["lines"]] == [
        ("TDS Payable - Contractor", 1000.0, 1, ["Blue Star"]), ("TDS Payable - Rent", 500.0, 2, ["Blue Star", "Kokila"])]


def test_paying_posts_one_payment_and_marks_the_month_paid(client, superadmin_headers, month):
    r = client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    (company, d, bank, lines, challan, label), = month
    assert (company, d, bank, challan, label) == (CO, "2026-12-05", "Canara Bank", "0510308 05122026 12345", "Nov 2026")
    assert sorted(lines) == [("TDS Payable - Contractor", 1000.0), ("TDS Payable - Rent", 500.0)]
    body = r.json()
    assert body["paid"] and body["challan_no"] == "0510308 05122026 12345" and body["bank_account"] == "Canara Bank"
    rep = client.get(f"/api/reports/to-pay?company={CO}&kind=government", headers=superadmin_headers).json()
    nov = next(i for i in rep["items"] if i["ref"] == "2026-11")
    assert nov["status"] == "paid" and rep["totals"]["total"] == 999                     # only December is still to pay
    again = client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=superadmin_headers)
    assert again.status_code == 409 and "already marked paid" in again.json()["detail"] and len(month) == 1   # never twice


def test_a_month_with_bills_still_in_pending_cannot_be_paid_yet(client, superadmin_headers, month, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.add(entry("P", "2026-11-28", 50, "TDS Payable - Rent", "Rent", status="pending"))
        db.commit()
    r = client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=superadmin_headers)
    assert r.status_code == 409 and "waiting in Pending" in r.json()["detail"] and not month


@pytest.mark.parametrize("change,code,text", [
    ({"challan_no": "12"}, 422, "challan number"),
    ({"month": "2026-10"}, 422, "no TDS recorded"),
    ({"bank_account": " "}, 422, "bank"),
])
def test_bad_input_is_refused_before_tally(client, superadmin_headers, month, change, code, text):
    r = client.post("/api/reports/to-pay/tds-pay", json={**BODY, **change}, headers=superadmin_headers)
    assert r.status_code == code and text in r.json()["detail"] and not month


def test_a_refused_tally_post_marks_nothing_paid(client, superadmin_headers, month, monkeypatch, TestingSessionLocal):
    monkeypatch.setattr(tally_gateway, "pay_tds_challan_transaction", lambda *a, **k: (False, "Tally did not accept the TDS payment: bad ledger", {}))
    r = client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=superadmin_headers)
    assert r.status_code == 400 and "bad ledger" in r.json()["detail"]
    with TestingSessionLocal() as db:
        assert db.query(TdsDeposit).count() == 0


def test_needs_the_reports_permission(client, customer_a_headers, month):
    assert client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=customer_a_headers).status_code == 403


def test_the_tally_voucher_debits_each_tds_ledger_and_credits_the_bank(monkeypatch):
    sent = []
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    res = tally_service.post_tds_challan("PK", "2026-12-05", "Canara Bank", [("TDS Payable - Rent", 500), ("TDS Payable - Contractor", 1000)], challan_no="CIN-1")
    assert res["success"] and res["amount"] == 1500
    v = ET.fromstring(sent[-1]).find(".//VOUCHER")
    assert v.get("VCHTYPE") == "Payment" and v.findtext("DATE") == "20261205" and v.findtext("REFERENCE") == "CIN-1"
    rows = [(e.findtext("LEDGERNAME"), e.findtext("ISDEEMEDPOSITIVE"), Decimal(e.findtext("AMOUNT"))) for e in v.findall("ALLLEDGERENTRIES.LIST")]
    assert rows == [("TDS Payable - Rent", "Yes", Decimal("-500.00")), ("TDS Payable - Contractor", "Yes", Decimal("-1000.00")), ("Canara Bank", "No", Decimal("1500.00"))]
    assert sum(a for _, _, a in rows) == 0
    assert tally_service.post_tds_challan("PK", "2026-12-05", "", [("X", 5)])["success"] is False
    assert tally_service.post_tds_challan("PK", "2026-12-05", "Bank", [])["success"] is False


# ---- one challan per supplier: Nov 2026 has Blue Star (200 rent + 1000 contractor) and Kokila (300 rent) ----

def _nov(client, headers):
    rep = client.get(f"/api/reports/to-pay?company={CO}&kind=government", headers=headers).json()
    return rep, next(i for i in rep["items"] if i["ref"] == "2026-11")


def test_one_supplier_can_be_paid_on_its_own_challan(client, superadmin_headers, month):
    m = client.get(f"/api/reports/to-pay/tds-month?company={CO}&month=2026-11&supplier=Kokila", headers=superadmin_headers).json()
    assert m["total"] == 300 and [(l["ledger"], l["amount"]) for l in m["lines"]] == [("TDS Payable - Rent", 300.0)]
    r = client.post("/api/reports/to-pay/tds-pay", json={**BODY, "supplier": "Kokila", "challan_no": "KOKILA-CIN-1"}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    (_c, _d, _b, lines, challan, label), = month
    assert lines == [("TDS Payable - Rent", 300.0)] and challan == "KOKILA-CIN-1" and label == "Nov 2026 (Kokila)"   # only Kokila's TDS is debited
    assert "for Kokila" in r.json()["message"] and r.json()["paid"]

    rep, nov = _nov(client, superadmin_headers)
    assert nov["status"] != "paid" and nov["amount"] == 1200 and nov["total_tds"] == 1500           # Blue Star's 1,200 is still to pay
    sup = {s["supplier"]: s for s in nov["suppliers"]}
    assert sup["Kokila"]["paid"] and sup["Kokila"]["challan_no"] == "KOKILA-CIN-1" and not sup["Blue Star"]["paid"]
    assert rep["totals"]["total"] == 1200 + 999

    again = client.post("/api/reports/to-pay/tds-pay", json={**BODY, "supplier": "Kokila"}, headers=superadmin_headers)
    assert again.status_code == 409 and "for Kokila" in again.json()["detail"]


def test_paying_each_supplier_pays_the_month(client, superadmin_headers, month):
    for who, cin in (("Kokila", "CIN-KOK-01"), ("Blue Star", "CIN-BLUE-01")):
        assert client.post("/api/reports/to-pay/tds-pay", json={**BODY, "supplier": who, "challan_no": cin}, headers=superadmin_headers).status_code == 200
    assert [sorted(p[3]) for p in month] == [[("TDS Payable - Rent", 300.0)], [("TDS Payable - Contractor", 1000.0), ("TDS Payable - Rent", 200.0)]]
    rep, nov = _nov(client, superadmin_headers)
    assert nov["status"] == "paid" and nov["amount"] == 1500 and rep["totals"]["total"] == 999
    m = client.get(f"/api/reports/to-pay/tds-month?company={CO}&month=2026-11", headers=superadmin_headers).json()
    assert m["paid"] and not m["lines"]
    again = client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=superadmin_headers)
    assert again.status_code == 409 and "supplier by supplier" in again.json()["detail"]   # nothing left for a month payment


def test_paying_the_month_after_one_supplier_pays_only_the_rest(client, superadmin_headers, month):
    client.post("/api/reports/to-pay/tds-pay", json={**BODY, "supplier": "Kokila", "challan_no": "CIN-KOK-01"}, headers=superadmin_headers)
    m = client.get(f"/api/reports/to-pay/tds-month?company={CO}&month=2026-11", headers=superadmin_headers).json()
    assert m["total"] == 1200 and not m["paid"]
    assert client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=superadmin_headers).status_code == 200
    assert sorted(month[1][3]) == [("TDS Payable - Contractor", 1000.0), ("TDS Payable - Rent", 200.0)]     # Kokila is not paid twice
    _rep, nov = _nov(client, superadmin_headers)
    sup = {s["supplier"]: s for s in nov["suppliers"]}
    assert nov["status"] == "paid" and sup["Kokila"]["challan_no"] == "CIN-KOK-01" and sup["Blue Star"]["challan_no"] == BODY["challan_no"]


def test_a_pending_bill_of_another_supplier_does_not_block_this_one(client, superadmin_headers, month, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.add(entry("P", "2026-11-28", 50, "TDS Payable - Rent", "Rent", status="pending", supplier="Kokila"))
        db.commit()
    assert client.post("/api/reports/to-pay/tds-pay", json={**BODY, "supplier": "Kokila"}, headers=superadmin_headers).status_code == 409
    assert client.post("/api/reports/to-pay/tds-pay", json={**BODY, "supplier": "Blue Star"}, headers=superadmin_headers).status_code == 200


def test_ticking_one_supplier_and_unticking_the_month(client, superadmin_headers, month):
    client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-11", "paid": True, "supplier": "Kokila"}, headers=superadmin_headers)
    _rep, nov = _nov(client, superadmin_headers)
    assert nov["amount"] == 1200 and {s["supplier"]: s["paid"] for s in nov["suppliers"]} == {"Blue Star": False, "Kokila": True}
    client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-11", "paid": False}, headers=superadmin_headers)
    _rep, nov = _nov(client, superadmin_headers)
    assert nov["amount"] == 1500 and not any(s["paid"] for s in nov["suppliers"]) and not month


def test_unticking_a_paid_month_keeps_the_challan_in_the_audit_log(client, superadmin_headers, month, monkeypatch, TestingSessionLocal):
    from src import audit_service
    logged = []
    monkeypatch.setattr(audit_service, "log_activity", lambda **kw: logged.append(kw))
    assert client.post("/api/reports/to-pay/tds-pay", json=BODY, headers=superadmin_headers).status_code == 200
    with TestingSessionLocal() as db:
        db.query(TdsDeposit).update({"tally_ref": "131"})
        db.commit()
    _rep, nov = _nov(client, superadmin_headers)
    assert nov["tally_ref"] == "131"                                                    # the screen can warn the payment is in Tally
    r = client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-11", "paid": False, "reason": "wrong month"}, headers=superadmin_headers)
    assert r.status_code == 200
    (kw,) = [k for k in logged if k["action"] == "TDS_MARKED_NOT_PAID"]
    old = kw["old_values"]["payments"][0]
    assert (old["challan_no"], old["bank"], old["paid_on"], old["tally_ref"]) == ("0510308 05122026 12345", "Canara Bank", "2026-12-05", "131")
    assert "still there" in kw["diff_summary"] and "wrong month" in kw["diff_summary"]


def test_unticking_a_plain_tick_writes_no_audit_row(client, superadmin_headers, month, monkeypatch):
    from src import audit_service
    logged = []
    monkeypatch.setattr(audit_service, "log_activity", lambda **kw: logged.append(kw))
    client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-11", "paid": True}, headers=superadmin_headers)
    client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-11", "paid": False}, headers=superadmin_headers)
    assert not [k for k in logged if k["action"] == "TDS_MARKED_NOT_PAID"]              # nothing was lost: no challan was saved
