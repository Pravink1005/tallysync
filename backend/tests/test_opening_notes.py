"""Opening balances, credit / debit notes and bill-wise off (v2.0.15)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from fastapi import HTTPException

from backend.app.services import supplier_report, tally_gateway, unpaid_bills
from src import tally_service

# As exported by a real TallyPrime (ledger masters with bill-wise opening balances)
LEDGERS = """<ENVELOPE><BODY><DATA><COLLECTION>
  <LEDGER NAME="QA Old Supplier"><ISBILLWISEON>Yes</ISBILLWISEON><OPENINGBALANCE>11000.00</OPENINGBALANCE>
    <BILLALLOCATIONS.LIST><BILLDATE>20260301</BILLDATE><NAME>OLD-1</NAME>
      <BILLCREDITPERIOD TYPE="Due Date" JD="46081" P=""></BILLCREDITPERIOD><OPENINGBALANCE>8000.00</OPENINGBALANCE></BILLALLOCATIONS.LIST>
    <BILLALLOCATIONS.LIST><BILLDATE>20260331</BILLDATE><NAME>OLD-2</NAME><OPENINGBALANCE>3000.00</OPENINGBALANCE></BILLALLOCATIONS.LIST>
    <BILLALLOCATIONS.LIST><BILLDATE>20260331</BILLDATE><NAME>ADV-9</NAME><OPENINGBALANCE>-500.00</OPENINGBALANCE></BILLALLOCATIONS.LIST>
  </LEDGER>
  <LEDGER NAME="QA Old Customer"><ISBILLWISEON>Yes</ISBILLWISEON><OPENINGBALANCE>-20000.00</OPENINGBALANCE>
    <BILLALLOCATIONS.LIST><BILLDATE>20260401</BILLDATE><NAME>OB-INV-1</NAME><OPENINGBALANCE>-20000.00</OPENINGBALANCE></BILLALLOCATIONS.LIST>
  </LEDGER>
  <LEDGER NAME="Cash Customer"><ISBILLWISEON>No</ISBILLWISEON><OPENINGBALANCE>-1500.00</OPENINGBALANCE><BILLALLOCATIONS.LIST> </BILLALLOCATIONS.LIST></LEDGER>
  <LEDGER NAME="Someone Else"><OPENINGBALANCE>999.00</OPENINGBALANCE></LEDGER>
</COLLECTION></DATA></BODY></ENVELOPE>"""


def test_opening_bills_supplier_side():
    out = tally_service._opening_bills(ET.fromstring(LEDGERS), {"qa old supplier"}, "supplier")["qa old supplier"]
    assert [(t["ref"], t["date"], t["bill_amount"], t["paid_amount"], t["is_opening"]) for t in out] == [
        ("OLD-1", "20260301", 8000.0, 0.0, True), ("OLD-2", "20260331", 3000.0, 0.0, True),
        ("ADV-9", "20260331", 0.0, 500.0, True)]  # a debit opening bill on a supplier = advance paid
    assert out[0]["allocations"][0]["type"] == "New Ref" and out[2]["allocations"][0]["type"] == "Advance"


def test_opening_bills_customer_side_and_plain_opening_balance():
    out = tally_service._opening_bills(ET.fromstring(LEDGERS), {"qa old customer", "cash customer"}, "customer")
    assert [(t["ref"], t["bill_amount"]) for t in out["qa old customer"]] == [("OB-INV-1", 20000.0)]
    # no bill-wise details: one 'Opening balance' row so the total is right
    assert [(t["ref"], t["bill_amount"], t["date"]) for t in out["cash customer"]] == [("Opening balance", 1500.0, "")]
    assert "someone else" not in out


def test_payment_against_an_opening_bill_is_matched():
    rows = unpaid_bills.from_transactions("PK", {"QA Old Supplier": tally_service._opening_bills(
        ET.fromstring(LEDGERS), {"qa old supplier"}, "supplier")["qa old supplier"] + [
        {"type": "Payment", "voucher_no": "9", "ref": "", "date": "20261102", "bill_amount": 0.0, "paid_amount": 3000.0,
         "is_note": False, "ledgers": [], "narration": "", "allocations": [{"name": "OLD-2", "amount": 3000.0}]}]}, groups={})
    assert [(r["ref"], r["amount"], r["is_opening"]) for r in rows] == [("OLD-1", 8000.0, True)]


def test_opening_bill_cannot_be_edited_from_tallyflow():
    msg = unpaid_bills.change_problem({"is_opening": True, "paid_amount": 0, "original_amount": 8000}, "OLD-1", "edited")
    assert "opening balance" in msg and "Change it in the ledger in Tally" in msg


# ----------------------------------------------------------------------------- notes

NOTES_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
  <VOUCHER><DATE>20261101</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><VOUCHERNUMBER>4</VOUCHERNUMBER><REFERENCE>FEE-1</REFERENCE>
    <ALLLEDGERENTRIES.LIST><LEDGERNAME>QA Student</LEDGERNAME><AMOUNT>-5000.00</AMOUNT>
      <BILLALLOCATIONS.LIST><NAME>FEE-1</NAME><BILLTYPE>New Ref</BILLTYPE><AMOUNT>-5000.00</AMOUNT></BILLALLOCATIONS.LIST></ALLLEDGERENTRIES.LIST></VOUCHER>
  <VOUCHER><DATE>20261102</DATE><VOUCHERTYPENAME>Credit Note</VOUCHERTYPENAME><VOUCHERNUMBER>1</VOUCHERNUMBER>
    <ALLLEDGERENTRIES.LIST><LEDGERNAME>QA Sales Returns</LEDGERNAME><AMOUNT>-1000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
    <ALLLEDGERENTRIES.LIST><LEDGERNAME>QA Student</LEDGERNAME><AMOUNT>1000.00</AMOUNT>
      <BILLALLOCATIONS.LIST><NAME>FEE-1</NAME><BILLTYPE>Agst Ref</BILLTYPE><AMOUNT>1000.00</AMOUNT></BILLALLOCATIONS.LIST></ALLLEDGERENTRIES.LIST></VOUCHER>
  <VOUCHER><DATE>20261102</DATE><VOUCHERTYPENAME>Receipt</VOUCHERTYPENAME><VOUCHERNUMBER>7</VOUCHERNUMBER>
    <ALLLEDGERENTRIES.LIST><LEDGERNAME>QA Student</LEDGERNAME><AMOUNT>2000.00</AMOUNT>
      <BILLALLOCATIONS.LIST><NAME>FEE-1</NAME><BILLTYPE>Agst Ref</BILLTYPE><AMOUNT>2000.00</AMOUNT></BILLALLOCATIONS.LIST></ALLLEDGERENTRIES.LIST>
    <ALLLEDGERENTRIES.LIST><LEDGERNAME>Canara Bank</LEDGERNAME><AMOUNT>-2000.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
</COLLECTION></DATA></BODY></ENVELOPE>"""


@pytest.mark.parametrize("vtype,note", [("Credit Note", True), ("Debit Note", True), ("Sales Return", True),
                                        ("Receipt", False), ("Payment", False), ("Sales", False)])
def test_note_types(vtype, note):
    assert tally_service.is_note_type(vtype) is note


def test_credit_note_settles_the_invoice_but_is_not_money_received():
    tx = tally_service._party_transactions(ET.fromstring(NOTES_XML), {"qa student"}, "customer")["qa student"]
    assert [(t["type"], t["is_note"]) for t in tx] == [("Sales", False), ("Credit Note", True), ("Receipt", False)]
    row = unpaid_bills.from_transactions("PK", {"QA Student": tx}, groups={})[0]
    assert (row["amount"], row["paid_amount"], row["notes_amount"], row["settled_amount"]) == (2000.0, 2000.0, 1000.0, 3000.0)
    assert [(p["type"], p["is_note"]) for p in row["payments"]] == [("Credit Note", True), ("Receipt", False)]


def test_report_paid_is_money_only():
    tx = tally_service._party_transactions(ET.fromstring(NOTES_XML), {"qa student"}, "customer")["qa student"]
    rep = supplier_report.compute("PK", {"QA Student": tx}, "2026-11-01", "2026-11-30", today="2026-11-24")
    b = rep["bills"][0]
    assert (b["amount"], b["paid"], b["notes"], b["balance"]) == (5000.0, 2000.0, 1000.0, 2000.0)
    s = rep["suppliers"][0]
    assert (s["paid_in_period"], s["notes_on_bills"], s["closing_due"]) == (2000.0, 1000.0, 2000.0)


# ----------------------------------------------------------------------------- bill-wise off

def test_receipt_and_invoice_without_bill_allocations_when_billwise_is_off(monkeypatch):
    sent = []
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    tally_service.post_single_receipt("PK", "2026-11-02", "Walk In", 500, "Cash", invoice_ref="W-1", billwise=False)
    assert ET.fromstring(sent[-1]).find(".//BILLALLOCATIONS.LIST") is None
    tally_service.post_sales_invoice("PK", "2026-11-01", "Walk In", "INV/1", "Sales", 500, [], 30, billwise=False)
    assert ET.fromstring(sent[-1]).find(".//BILLALLOCATIONS.LIST") is None
    tally_service.post_single_receipt("PK", "2026-11-02", "Asha", 500, "Cash", invoice_ref="W-1")
    assert ET.fromstring(sent[-1]).find(".//BILLALLOCATIONS.LIST") is not None


def test_masters_list_parties_with_billwise_off(monkeypatch):
    ledgers = """<ENVELOPE><BODY><DATA><COLLECTION>
      <LEDGER NAME="Walk In"><PARENT>Sundry Debtors</PARENT><ISBILLWISEON>No</ISBILLWISEON></LEDGER>
      <LEDGER NAME="Asha"><PARENT>Sundry Debtors</PARENT><ISBILLWISEON>Yes</ISBILLWISEON></LEDGER>
      <LEDGER NAME="Rent"><PARENT>Indirect Expenses</PARENT><ISBILLWISEON>No</ISBILLWISEON></LEDGER>
    </COLLECTION></DATA></BODY></ENVELOPE>"""
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)
    monkeypatch.setattr(tally_service, "get_open_companies", lambda h=None, p=None: ["PK"])
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k:
                        "<ENVELOPE/>" if b"TFGroups" in x else ledgers)
    assert tally_service.get_master_ledgers("PK")["billwise_off"] == ["Walk In"]  # only parties, not Rent


def test_unpaid_invoices_flag_billwise_off(client, superadmin_headers, monkeypatch):
    tally_gateway.clear_read_cache()
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["QA_Company_A"])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"customers": ["Walk In"], "billwise_off": ["Walk In"]})
    monkeypatch.setattr(tally_gateway, "fetch_customer_transactions", lambda c, n: {"Walk In": [
        {"type": "Sales", "voucher_no": "3", "ref": "W-1", "date": "20261101", "bill_amount": 900.0, "paid_amount": 0.0,
         "is_note": False, "ledgers": [], "narration": "", "allocations": []}]})
    try:
        body = client.get("/api/customers/unpaid?company=QA_Company_A", headers=superadmin_headers).json()
        assert body["items"][0]["billwise_off"] is True
        st = client.get("/api/customers/Walk%20In/statement?company=QA_Company_A", headers=superadmin_headers).json()
        assert st["billwise_off"] is True and st["total_notes"] == 0
    finally:
        tally_gateway.clear_read_cache()
