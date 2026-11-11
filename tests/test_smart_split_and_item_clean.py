import pytest
from decimal import Decimal
from unittest.mock import patch, MagicMock
from src.tally_service import (
    extract_clean_item_name,
    post_single_payment,
    get_master_ledgers,
    get_pending_bills_for_vendor,
)


def test_extract_clean_item_name():
    # Extracts clean item from various narration formats
    assert extract_clean_item_name("Bill from Pravin LP for Book [Inv: 36521]") == "Book"
    assert extract_clean_item_name("Bill from Pravin LP for Commercial Deep Freezer 300L") == "Commercial Deep Freezer 300L"
    assert extract_clean_item_name("Bill from ABC for B [Inv: 123]") == "Goods/Services"
    assert extract_clean_item_name("B") == "Goods/Services"
    assert extract_clean_item_name("") == "Goods/Services"
    assert extract_clean_item_name(None) == "Goods/Services"


def test_smart_split_payment_generation():
    # Verify Smart Split generates Agst Ref for due and Advance for excess
    with patch("src.tally_service.send_tally_xml") as mock_send:
        mock_send.return_value = "<RESPONSE><STATUS>1</STATUS><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>"

        res = post_single_payment(
            company="Demo_new",
            date_str="20261111",
            vendor_name="Pravin LP",
            amount=50000.0,
            payment_mode="Cash",
            bank_or_cash_ledger="Cash",
            linked_bill_ref="36521",
            bill_due_amount=15000.0,
            host="127.0.0.1",
            port=9000
        )

        assert res["success"] is True
        assert res.get("bill_cleared_amount") == 15000.0
        assert res.get("advance_amount") == 35000.0

        # Inspect the generated voucher XML passed to Tally
        vch_calls = [c[0][0].decode("utf-8") for c in mock_send.call_args_list if b"<VOUCHER" in c[0][0]]
        assert len(vch_calls) >= 1
        sent_xml = vch_calls[0]
        assert "<BILLTYPE>Agst Ref</BILLTYPE>" in sent_xml
        assert "<AMOUNT>-15000.00</AMOUNT>" in sent_xml
        assert "<BILLTYPE>Advance</BILLTYPE>" in sent_xml
        assert "<AMOUNT>-35000.00</AMOUNT>" in sent_xml
        assert "<NAME>ADV-36521</NAME>" in sent_xml


def test_single_letter_exclusion_in_masters():
    # Single character items should never appear in items list
    with patch("src.tally_service.check_tally_online", return_value=False):
        masters = get_master_ledgers("Demo_new")
        items = masters.get("items", [])
        assert "B" not in items
        assert "A" not in items
        for itm in items:
            assert len(itm) > 1
