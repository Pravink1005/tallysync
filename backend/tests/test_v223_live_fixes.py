"""Fixes from the v2.2.2 live Tally report."""
import xml.etree.ElementTree as ET

from backend.app.services import customer_posting
from backend.app.services.bank_recon import _rs
from src.tally_service import _plain_voucher_xml


def test_rupees_in_indian_grouping():
    assert _rs(496650) == "Rs. 4,96,650.00"
    assert _rs(12345678.9) == "Rs. 1,23,45,678.90"
    assert _rs(-1234.5) == "-Rs. 1,234.50"
    assert _rs(None) == "Rs. 0.00"


def test_out_of_range_date_has_no_educational_mode_tip():
    e = customer_posting._tally_err({"line_error": "The date 27-3-2026 is Out of Range!"}, "invoice")
    assert "Books beginning from" in e.detail and "Educational" not in e.detail
    e = customer_posting._tally_err({"line_error": "Voucher date is missing"}, "invoice")
    assert "Educational" in e.detail


def _bank_allocs(xml: bytes):
    return ET.fromstring(xml).findall(".//BANKALLOCATIONS.LIST")


def test_bank_charges_without_reference_still_get_bank_details():
    x = _plain_voucher_xml("QA Co", "Payment", "2026-11-15", [("Bank Charges", 500), ("Input CGST", 45), ("Input SGST", 45)],
                           [("HDFC Bank", 590)], bank={"ledger": "HDFC Bank", "number": "", "mode": "", "always": True})
    (b,) = _bank_allocs(x)
    assert b.findtext("TRANSACTIONTYPE") == "Others" and b.find("INSTRUMENTNUMBER") is None
    assert b.findtext("AMOUNT") == "590.00" and b.findtext("DATE") == "20261115"
    # with a reference: the number, as before
    x = _plain_voucher_xml("QA Co", "Receipt", "2026-11-29", [("HDFC Bank", 1240)], [("Bank Interest", 1240)],
                           bank={"ledger": "HDFC Bank", "number": "INT123", "mode": "", "always": True})
    (b,) = _bank_allocs(x)
    assert b.findtext("INSTRUMENTNUMBER") == "INT123" and b.findtext("AMOUNT") == "-1240.00"
    # other callers (no 'always', no number): no bank details, as before
    x = _plain_voucher_xml("QA Co", "Payment", "2026-11-15", [("GST", 10)], [("HDFC Bank", 10)], bank={"ledger": "HDFC Bank", "number": ""})
    assert not _bank_allocs(x)
