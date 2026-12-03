"""Phase 0 of bank reconciliation: the UTR / cheque / challan number goes into Tally's bank details (Bank Allocations)
of receipts, TDS challans and GST payments (Pay Bill already did it), and the bank / cash balances are offered. Tally is faked."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal

import pytest

from backend.tests.test_customers_more import tally  # noqa: F401  (fixture: Receive Payment with a fake Tally)
from src import tally_service

OK = "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS><LASTVCHID>9</LASTVCHID></IMPORTRESULT></DATA></BODY></ENVELOPE>"


@pytest.fixture
def sent(monkeypatch):
    box = []
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: box.append(x) or OK)
    return box


def bank_of(xml: bytes, ledger: str):
    """(ledger line amount, its bank details) of `ledger` in the last voucher sent."""
    v = ET.fromstring(xml)
    for e in v.findall(".//ALLLEDGERENTRIES.LIST"):
        if e.findtext("LEDGERNAME") == ledger:
            b = e.find("BANKALLOCATIONS.LIST")
            return Decimal(e.findtext("AMOUNT")), (None if b is None else {c.tag: c.text for c in b})
    raise AssertionError(f"{ledger} not in the voucher")


def test_a_receipt_into_the_bank_carries_the_utr(sent):
    r = tally_service.post_single_receipt("PK", "2026-12-01", "Asha Traders", 1180, "Canara Bank", invoice_ref="INV-1",
                                          instrument_no="UPI123456789", payment_mode="UPI")
    assert r["success"]
    amt, b = bank_of(sent[-1], "Canara Bank")
    assert amt == Decimal("-1180.00")
    assert b == {"DATE": "20261201", "INSTRUMENTDATE": "20261201", "INSTRUMENTNUMBER": "UPI123456789",
                 "TRANSACTIONTYPE": "Electronic Cheque", "PAYMENTMODE": "Transacted", "AMOUNT": "-1180.00"}   # signed like the bank line


@pytest.mark.parametrize("mode, ttype", [("Bank Cheque", "Cheque"), ("Net Banking (NEFT)", "Inter Bank Transfer")])
def test_cheque_and_neft_receipts_get_their_type_and_date(sent, mode, ttype):
    tally_service.post_single_receipt("PK", "2026-12-01", "Asha Traders", 500, "Canara Bank", instrument_no="004512",
                                      instrument_date="2026-11-28", payment_mode=mode)
    _amt, b = bank_of(sent[-1], "Canara Bank")
    assert (b["TRANSACTIONTYPE"], b["INSTRUMENTNUMBER"], b["INSTRUMENTDATE"]) == (ttype, "004512", "20261128")


def test_a_receipt_without_a_reference_or_in_cash_has_no_bank_details(sent):
    tally_service.post_single_receipt("PK", "2026-12-01", "Asha Traders", 500, "Cash")
    assert bank_of(sent[-1], "Cash")[1] is None


def test_receive_payment_passes_the_utr_only_for_a_bank(client, superadmin_headers, tally, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(tally_service, "post_single_receipt", lambda c, d, cust, amt, acct, **kw: got.append((acct, kw)) or {"success": True, "total_settled": amt})
    base = {"company": "QA_Company_A", "customer": "Asha Traders", "invoice_ref": "INV/2026-27/004", "receipt_date": "2026-12-01"}
    r = client.post("/api/customers/receipts", json={**base, "receipt_mode": "UPI", "amount": 100, "bank_account": "Canara Bank",
                                                      "instrument_ref": "UPI987654321"}, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    acct, kw = got[-1]
    assert acct == "Canara Bank" and (kw["instrument_no"], kw["payment_mode"]) == ("UPI987654321", "UPI")
    client.post("/api/customers/receipts", json={**base, "receipt_mode": "Cash", "amount": 100}, headers=superadmin_headers)
    assert "instrument_no" not in got[-1][1]


def test_a_tds_challan_payment_carries_the_challan_number(sent):
    r = tally_service.post_tds_challan("PK", "2026-12-05", "Canara Bank", [("TDS Payable - Rent", 2286)], challan_no="0510308 05122026 12345")
    assert r["success"]
    amt, b = bank_of(sent[-1], "Canara Bank")
    assert amt == Decimal("2286.00") and b["INSTRUMENTNUMBER"] == "0510308 05122026 12345" and b["TRANSACTIONTYPE"] == "Inter Bank Transfer"
    assert b["AMOUNT"] == "2286.00" and b["DATE"] == "20261205"


def test_a_gst_payment_carries_the_challan_in_its_bank_line_but_the_set_off_journal_does_not(sent):
    r = tally_service.post_gst_payment("PK", "2026-12-20", [("Output CGST", 900)], [("Input IGST", 900)], [("Output CGST", 900), ("Output SGST", 2700)],
                                       "Canara Bank", challan_no="CPIN26120001", month_label="Nov 2026")
    assert r["success"] and len(sent) == 2
    assert all(e.find("BANKALLOCATIONS.LIST") is None for e in ET.fromstring(sent[0]).findall(".//ALLLEDGERENTRIES.LIST"))   # the journal
    amt, b = bank_of(sent[1], "Canara Bank")
    assert amt == Decimal("3600.00") and b["INSTRUMENTNUMBER"] == "CPIN26120001"


def test_bank_and_cash_balances_are_shown_as_money_you_have(monkeypatch):
    ledgers = """<ENVELOPE><BODY><DATA><COLLECTION>
      <LEDGER NAME="Canara Bank"><PARENT>Bank Accounts</PARENT><CLOSINGBALANCE>-58410.00</CLOSINGBALANCE></LEDGER>
      <LEDGER NAME="Canara OD"><PARENT>Bank OD A/c</PARENT><CLOSINGBALANCE>12000.00</CLOSINGBALANCE></LEDGER>
      <LEDGER NAME="Cash"><PARENT>Cash-in-Hand</PARENT><CLOSINGBALANCE>-1500.00</CLOSINGBALANCE></LEDGER>
    </COLLECTION></DATA></BODY></ENVELOPE>"""
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)
    monkeypatch.setattr(tally_service, "get_open_companies", lambda h=None, p=None: ["PK"])
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: "<ENVELOPE/>" if b"TFGroups" in x else ledgers)
    m = tally_service.get_master_ledgers("PK")
    assert m["bank_balances"] == {"Canara Bank": 58410.0, "Canara OD": -12000.0}     # an overdraft is a minus balance
    assert m["cash_balances"] == {"Cash": 1500.0}


def test_a_bank_line_posted_from_reconciliation(sent, monkeypatch):
    monkeypatch.setattr(tally_service, "get_master_ledgers", lambda c, h=None, p=None: {"all_ledgers": ["Input CGST", "Canara Bank"]})
    made = []
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda c, n, g, h=None, p=None, **k: made.append((n, g)) or {"success": True})
    r = tally_service.post_bank_entry("PK", "2026-11-15", "Canara Bank", "out", 590, "Bank Charges", gst_lines=[("CGST", 45), ("SGST", 45)],
                                      reference="CHG123", new_ledger_group="Indirect Expenses")
    assert r["success"] and r["master_id"] == "9" and r["vch_type"] == "Payment"
    assert made == [("Bank Charges", "Indirect Expenses"), ("Input SGST", "Duties & Taxes")]
    v = ET.fromstring(sent[-1])
    assert v.find(".//VOUCHER").get("VCHTYPE") == "Payment" and "[TF-BANK]" in v.findtext(".//NARRATION")
    lines = {e.findtext("LEDGERNAME"): Decimal(e.findtext("AMOUNT")) for e in v.findall(".//ALLLEDGERENTRIES.LIST")}
    assert lines == {"Bank Charges": Decimal("-500.00"), "Input CGST": Decimal("-45.00"), "Input SGST": Decimal("-45.00"), "Canara Bank": Decimal("590.00")}
    assert bank_of(sent[-1], "Canara Bank")[1]["INSTRUMENTNUMBER"] == "CHG123"
    r = tally_service.post_bank_entry("PK", "2026-11-30", "Canara Bank", "in", 1240, "Bank Interest", reference="INT1")
    lines = {e.findtext("LEDGERNAME"): Decimal(e.findtext("AMOUNT")) for e in ET.fromstring(sent[-1]).findall(".//ALLLEDGERENTRIES.LIST")}
    assert r["vch_type"] == "Receipt" and lines == {"Canara Bank": Decimal("-1240.00"), "Bank Interest": Decimal("1240.00")}
    assert bank_of(sent[-1], "Canara Bank")[1]["AMOUNT"] == "-1240.00"
    tally_service.post_bank_entry("PK", "2026-11-30", "Canara Bank", "out", 5000, "Cash", contra=True)
    assert ET.fromstring(sent[-1]).find(".//VOUCHER").get("VCHTYPE") == "Contra"
    assert not tally_service.post_bank_entry("PK", "2026-11-30", "Canara Bank", "in", 100, "X", gst_lines=[("IGST", 18)])["success"]
