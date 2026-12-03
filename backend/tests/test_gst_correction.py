"""GST correction: a bill booked with its GST inside the item ledger gets one Journal that moves the GST to the Input
GST ledgers. The bill and its payment stay; the GST summary then counts it as input GST. Tally is faked."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import Decimal

import pytest

from backend.app.models import AppSetting, GstPayment, TdsEntry
from backend.app.services import gst_summary as gs
from backend.app.services import tally_gateway
from src import tally_service
from src.audit_service import get_audit_logs

CO = "QA_Company_A"
SUP = "Pravin Kumar"
BILL = {"type": "Journal", "voucher_no": "4", "master_id": "7", "ref": "4245", "date": "20261201", "bill_amount": 117714.0, "paid_amount": 0.0,
        "ledger_amounts": [["Goods/Services", -120000.0], [SUP, 117714.0], ["TDS Payable - 393(1) Sl. 2(ii)(a)", 2286.0]],
        "allocations": [{"name": "4245", "type": "New Ref", "amount": 117714.0}]}
PAY = {"type": "Payment", "voucher_no": "4", "master_id": "8", "ref": "125478925123", "date": "20261201", "bill_amount": 0.0, "paid_amount": 117714.0,
       "ledger_amounts": [[SUP, -117714.0], ["Canara Bank", 117714.0]], "allocations": [{"name": "4245", "type": "Agst Ref", "amount": 117714.0}]}


@pytest.fixture
def tally(monkeypatch, TestingSessionLocal):
    state = {"tx": [dict(BILL), dict(PAY)], "posted": [], "deleted": []}
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.query(GstPayment).delete()
        db.query(AppSetting).filter(AppSetting.key.like("gst_fix|%")).delete(synchronize_session=False)
        db.add(TdsEntry(id="TDS-GSTFIX", company=CO, supplier=SUP, group_key="p", pan="ABCPK1234K", tax_year="2026-27", bill_date="2026-12-01",
                        invoice_no="4245", gross_amount=120000, gst_amount=5714.29, base_amount=114285.71, taxable_base=114285.71, mode="DEDUCT",
                        outcome="DEDUCTED", rate=2, reason="r", tds_amount=2286, net_payable=117714, choice="{}", warnings="[]", snapshot="{}",
                        status="posted", created_by="t", created_at=datetime.now(), tds_ledger="TDS Payable", section_label="Rent"))
        db.commit()
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"vendors": [SUP, "Blue Star"], "customers": []})
    monkeypatch.setattr(tally_gateway, "fetch_supplier_transactions", lambda c, names: {n: [dict(t) for t in state["tx"]] for n in names})
    monkeypatch.setattr(tally_gateway, "execute_tally_write", lambda f, *a, **k: f(*a, **k))

    def post(company, date, item, lines, ref, supplier, taxable, host=None, port=None):
        state["posted"].append({"date": date, "item": item, "lines": lines, "ref": ref, "supplier": supplier, "taxable": taxable})
        return {"success": True, "master_id": "99", "total": sum(a for _k, a in lines),
                "lines": [(f"Input {k}", a) for k, a in lines]}
    monkeypatch.setattr(tally_service, "post_gst_correction", post)
    monkeypatch.setattr(tally_service, "get_gst_vouchers", lambda *a, **k: [{"master_id": "99", "number": "41"}])

    def delete(company, vch_date, vch_type, vch_no, host=None, port=None, master_id=""):
        assert master_id, "a Tally voucher must only ever be deleted by its MasterID"
        state["deleted"].append((vch_type, master_id))
        return {"deleted": 1}
    monkeypatch.setattr(tally_service, "delete_single_voucher", delete)
    yield state


Q = f"company={CO}&supplier={SUP.replace(' ', '%20')}&ref=4245"


def test_preview_shows_the_bill_even_when_it_is_paid(client, superadmin_headers, tally):
    p = client.get(f"/api/reports/gst-correction?{Q}", headers=superadmin_headers).json()
    b = p["bill"]
    assert (b["voucher_no"], b["date"], b["item_ledger"], b["item_amount"], b["paid"]) == ("4", "2026-12-01", "Goods/Services", 120000.0, 117714.0)
    assert (p["gst"], p["taxable"], p["rate"], p["gst_kind"], p["gst_paid_for_month"]) == (5714.29, 114285.71, 5.0, "intra", False)
    assert tally["posted"] == []                                                              # a preview posts nothing


def test_post_moves_the_gst_once_and_can_be_undone(client, superadmin_headers, tally):
    body = {"company": CO, "supplier": SUP, "ref": "4245", "gst_kind": "intra", "gst": 5714.29}
    r = client.post("/api/reports/gst-correction", json=body, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    (p,) = tally["posted"]
    assert (p["date"], p["item"], p["lines"], p["ref"], p["taxable"]) == ("2026-12-01", "Goods/Services", [("CGST", 2857.15), ("SGST", 2857.14)], "4245", 114285.71)
    assert "Journal 41" in r.json()["message"]
    assert client.post("/api/reports/gst-correction", json=body, headers=superadmin_headers).status_code == 409   # never twice
    assert client.get(f"/api/reports/gst-correction?{Q}", headers=superadmin_headers).json()["done"]["voucher_no"] == "41"
    assert "moved from Goods/Services" in get_audit_logs(company=CO, action="GST_CORRECTION_POSTED", limit=5)[0]["diff_summary"]
    r = client.request("DELETE", "/api/reports/gst-correction", json={"company": CO, "supplier": SUP, "ref": "4245", "reason": "test"}, headers=superadmin_headers)
    assert r.status_code == 200 and tally["deleted"] == [("Journal", "99")]
    assert client.post("/api/reports/gst-correction", json=body, headers=superadmin_headers).status_code == 200      # can be made again


def test_igst_is_one_line(client, superadmin_headers, tally):
    client.post("/api/reports/gst-correction", json={"company": CO, "supplier": SUP, "ref": "4245", "gst_kind": "inter", "gst": 5714.29}, headers=superadmin_headers)
    assert tally["posted"][0]["lines"] == [("IGST", 5714.29)]


@pytest.mark.parametrize("change, code, text", [
    ({"gst": 0}, 422, "more than 0"), ({"gst": 120000}, 422, "less than the item amount"), ({"gst_kind": "both"}, 422, "CGST + SGST"),
    ({"date": "2026-11-15"}, 422, "before the bill"), ({"ref": "NOPE"}, 404, "not in Tally"), ({"supplier": "Nobody"}, 404, "not a supplier"),
])
def test_bad_input_is_refused_before_tally(client, superadmin_headers, tally, change, code, text):
    body = {"company": CO, "supplier": SUP, "ref": "4245", "gst_kind": "intra", "gst": 5714.29, **change}
    r = client.post("/api/reports/gst-correction", json=body, headers=superadmin_headers)
    assert r.status_code == code and text in r.json()["detail"] and tally["posted"] == []


def test_a_bill_that_already_has_gst_lines_or_a_paid_gst_month_is_refused(client, superadmin_headers, tally, TestingSessionLocal):
    body = {"company": CO, "supplier": SUP, "ref": "4245", "gst_kind": "intra", "gst": 5714.29}
    with TestingSessionLocal() as db:
        db.add(GstPayment(company=CO, month="2026-12", plan="{}", cash=0, carry="{}", paid_by="t"))
        db.commit()
    r = client.post("/api/reports/gst-correction", json=body, headers=superadmin_headers)
    assert r.status_code == 409 and "already paid" in r.json()["detail"]
    assert client.post("/api/reports/gst-correction", json={**body, "date": "2027-01-01"}, headers=superadmin_headers).status_code == 200
    tally["tx"][0]["ledger_amounts"] = BILL["ledger_amounts"] + [["Input CGST", -10.0]]
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("gst_fix|%")).delete(synchronize_session=False)
        db.commit()
    r = client.post("/api/reports/gst-correction", json={**body, "date": "2027-01-01"}, headers=superadmin_headers)
    assert r.status_code == 409 and "already has GST lines" in r.json()["detail"]


def test_needs_the_reports_permission(client, customer_a_headers, tally):
    assert client.post("/api/reports/gst-correction", json={"company": CO, "supplier": SUP, "ref": "4245", "gst": 1}, headers=customer_a_headers).status_code in (401, 403)


# ----------------------------------------------------------------------------- the Tally voucher and the GST summary

def test_the_journal_debits_input_gst_and_credits_the_item_ledger(monkeypatch):
    sent, ledgers = [], []
    monkeypatch.setattr(tally_service, "get_master_ledgers", lambda c, h=None, p=None: {"all_ledgers": ["Input CGST @2.5%", "Output CGST"]})
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda c, n, g, h=None, p=None, **k: ledgers.append((n, g)))
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS><LASTVCHID>99</LASTVCHID></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    r = tally_service.post_gst_correction("PK", "2026-12-01", "Goods/Services", [("CGST", 2857.14), ("SGST", 2857.15)], "4245", SUP, 114285.71)
    assert r["success"] and r["master_id"] == "99"
    v = ET.fromstring(sent[-1]).find(".//VOUCHER")
    lines = [(e.findtext("LEDGERNAME"), Decimal(e.findtext("AMOUNT"))) for e in v.findall(".//ALLLEDGERENTRIES.LIST")]
    assert lines == [("Input CGST @2.5%", Decimal("-2857.14")), ("Input SGST", Decimal("-2857.15")), ("Goods/Services", Decimal("5714.29"))]
    assert v.findtext("REFERENCE") == "4245" and "[TF-GSTFIX taxable=114285.71]" in v.findtext("NARRATION") and v.findtext("DATE") == "20261201"
    assert ledgers == [("Input SGST", "Duties & Taxes")]                                     # the existing Input CGST ledger is used


def test_the_gst_summary_counts_the_correction_as_input_gst_of_that_purchase():
    fix = {"date": "2026-12-01", "type": "Journal", "number": "41", "master_id": "99", "ref": "4245", "party": "",
           "lines": [("Input CGST", -2857.14), ("Input SGST", -2857.15), ("Goods/Services", 5714.29)],
           "narration": "GST correction for bill 4245 of Pravin Kumar: GST Rs. 5,714.29 was inside Goods/Services; moved to Input GST [TF-GSTFIX taxable=114285.71]"}
    rep = gs.compute(CO, [fix], [SUP], "2026-12-01", "2026-12-31", [])
    (month,) = rep["months"]
    assert round(month["input"]["total"] if "total" in month["input"] else sum(month["input"].values()), 2) == 5714.29
    assert rep["settlements"] == [] and rep["checks"] == []
    (row,) = [r for r in rep["by_rate"] if r["side"] == "input"]
    assert (row["rate"], round(row["taxable"], 2)) == (5, 114285.71)
    assert rep["vouchers"][0]["party"] == SUP


# ----------------------------------------------------------------------------- Pay Bill: the expected Tally voucher number

def test_the_next_payment_number_is_the_highest_plus_one():
    from src.tally_service import next_voucher_number
    assert next_voucher_number(["3", "14", "16", "PAY-ABC"]) == "17" and next_voucher_number([]) == "1"


def test_pay_bill_gets_the_expected_payment_number_of_the_tax_year(client, superadmin_headers, monkeypatch):
    asked = []
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_service, "get_voucher_numbers", lambda c, t, f, to, h=None, p=None: asked.append((c, t, f, to)) or ["5", "9"])
    tally_gateway.clear_read_cache()
    r = client.get(f"/api/payments/next-number?company={CO}&date=2027-02-10", headers=superadmin_headers).json()
    assert r["next"] == "10" and r["expected"] is True and asked == [(CO, "Payment", "2026-04-01", "2027-03-31")]
    monkeypatch.setattr(tally_service, "get_voucher_numbers", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("offline")))
    tally_gateway.clear_read_cache()
    assert client.get(f"/api/payments/next-number?company={CO}", headers=superadmin_headers).json()["next"] is None


def test_numbers_of_payments_deleted_since_are_not_given_again(client, superadmin_headers, monkeypatch, TestingSessionLocal):
    from backend.app.models import VoucherRecord
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_service, "get_voucher_numbers", lambda *a, **k: ["5", "9"])       # what Tally still has
    with TestingSessionLocal() as db:                                                            # TallyFlow posted 17, then it was deleted
        db.add(VoucherRecord(id="TF-NUMTEST1", company=CO, kind="payment", ref="X", vendor="Blue Star", status="deleted",
                             vch_type="Payment", vch_no="17", vch_date="20261130", folder="", details="{}", created_by="t"))
        db.commit()
    try:
        tally_gateway.clear_read_cache()
        assert client.get(f"/api/payments/next-number?company={CO}&date=2026-12-01", headers=superadmin_headers).json()["next"] == "18"
    finally:
        with TestingSessionLocal() as db:
            db.query(VoucherRecord).filter(VoucherRecord.id == "TF-NUMTEST1").delete()
            db.commit()


def test_a_bill_corrected_in_a_later_month_is_no_longer_shown_as_gst_inside(client, superadmin_headers, tally, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: [CO])
    monkeypatch.setattr(tally_gateway, "fetch_gst_vouchers", lambda c, f, t: [])          # December has no GST line for bill 4245
    url = f"/api/reports/gst-summary?company={CO}&date_from=2026-12-01&date_to=2026-12-31"
    inside = lambda: [c["ref"] for c in client.get(url, headers=superadmin_headers).json()["checks"] if c["kind"] == "inside"]  # noqa: E731
    assert inside() == ["4245"]
    body = {"company": CO, "supplier": SUP, "ref": "4245", "gst_kind": "intra", "gst": 5714.29, "date": "2027-01-02"}   # December's GST was paid
    assert client.post("/api/reports/gst-correction", json=body, headers=superadmin_headers).status_code == 200
    assert inside() == []
