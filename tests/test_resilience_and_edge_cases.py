"""Adversarial resilience and edge-case test suite for TallySync."""

import pytest
from unittest.mock import patch, MagicMock
from decimal import Decimal
import xml.etree.ElementTree as ET
from pathlib import Path

from src.tally_service import (
    parse_response_status,
    send_tally_xml,
    post_single_bill,
    post_single_payment,
    get_tally_snapshot,
    append_bill_to_excel,
    append_payment_to_excel,
)


def test_parse_response_status_empty_and_malformed():
    """Verify that parse_response_status handles empty and malformed responses without crashing."""
    # Empty string
    res_empty = parse_response_status("")
    assert res_empty["success"] is False
    assert res_empty["errors"] >= 1
    assert "Empty" in res_empty["line_error"]

    # Whitespace only
    res_space = parse_response_status("   \n\t  ")
    assert res_space["success"] is False
    assert res_space["errors"] >= 1

    # HTML error page (e.g. 502/504 Bad Gateway from proxy)
    res_html = parse_response_status("<html><body><h1>502 Bad Gateway</h1></body></html>")
    assert res_html["success"] is False
    # HTML parses as XML, but has no CREATED/ALTERED so success must be False
    assert res_html["success"] is False

    # Broken XML
    res_broken = parse_response_status("<ENVELOPE><HEADER><VERSION>1</HEADER>")
    assert res_broken["success"] is False
    assert "Invalid XML" in res_broken["line_error"]


def test_send_tally_xml_network_failure_resilience():
    """Verify that send_tally_xml returns a clean XML error payload on connection refused."""
    # Connecting to invalid closed port
    resp = send_tally_xml(b"<TEST/>", host="127.0.0.1", port=59999, timeout=1)
    assert "<STATUS>Failed</STATUS>" in resp
    assert "<ERRORS>1</ERRORS>" in resp

    # Ensure parse_response_status cleanly handles this returned error payload
    status = parse_response_status(resp)
    assert status["success"] is False
    assert status["errors"] == 1
    assert status["line_error"] is not None


def test_special_characters_in_bill_and_payment():
    """Verify that special characters (&, <, >, quotes) in vendor/item names are safely XML-escaped."""
    vendor_special = "L&T Construction & Materials Ltd"
    item_special = "Steel Beams <Grade-A> & Pipes"
    bill_ref = "INV/2026-27/001 & A"

    with patch("src.tally_service.check_tally_online", return_value=True), \
         patch("src.tally_service.ensure_master_ledger", return_value={"success": True}), \
         patch("src.tally_service.send_tally_xml") as mock_send:
        
        mock_send.return_value = "<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>"

        res = post_single_bill(
            company="Demo",
            date_str="20261111",
            vendor_name=vendor_special,
            item_name=item_special,
            amount=50000.0,
            invoice_no=bill_ref,
        )

        assert res["success"] is True
        # Verify the XML passed to send_tally_xml in the first call (the voucher) is valid XML
        sent_bytes = mock_send.call_args_list[0][0][0]
        parsed_xml = ET.fromstring(sent_bytes)
        assert parsed_xml is not None

        # Verify special characters were properly parsed inside XML
        all_text = ET.tostring(parsed_xml, encoding="unicode")
        assert "L&amp;T Construction &amp; Materials Ltd" in all_text or vendor_special in all_text
        assert "Steel Beams &lt;Grade-A&gt; &amp; Pipes" in all_text or item_special in all_text


def test_corrupt_snapshot_handling(tmp_path):
    """Verify that get_tally_snapshot handles a corrupted JSON file gracefully without throwing."""
    from src.app_paths import get_state_dir
    snap_file = get_state_dir() / "tally_snapshot.json"  # test data dir (see conftest.py)
    snap_file.parent.mkdir(parents=True, exist_ok=True)

    # Write truncated / invalid JSON
    snap_file.write_text("{corrupt: json: [", encoding="utf-8")
    result = get_tally_snapshot()
    assert result is None  # Should return None, never raise JSONDecodeError


def test_excel_append_file_handle_release_on_permission_error(monkeypatch):
    """Verify that openpyxl workbook is properly closed even when save throws PermissionError."""
    import openpyxl

    mock_wb = MagicMock()
    mock_wb.sheetnames = ["Nov-2026"]
    mock_ws = MagicMock()
    mock_ws.max_row = 10
    mock_wb.__getitem__.return_value = mock_ws
    mock_wb.save.side_effect = PermissionError("Permission Denied (Excel Open)")

    monkeypatch.setattr(openpyxl, "load_workbook", lambda *args, **kwargs: mock_wb)
    monkeypatch.setattr(openpyxl, "Workbook", lambda *args, **kwargs: mock_wb)

    res = append_bill_to_excel(
        date_val="2026-11-11",
        item_name="Test Product",
        vendor_name="Test Vendor",
        amount=1000.0,
        file_path="data/input/Test_Entry.xlsx"
    )

    assert res["success"] is False
    assert res["locked"] is True
    # Ensure wb.close() was executed in finally block!
    mock_wb.close.assert_called_once()
