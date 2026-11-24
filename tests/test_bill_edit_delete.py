import pytest
from unittest.mock import patch
from src.tally_service import (
    delete_bill_record,
    update_bill_record,
    post_single_bill,
    post_single_payment,
    get_all_unpaid_bills
)

def test_delete_bill_record_mocked():
    with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
         patch("src.tally_service.delete_single_voucher", return_value={"success": True, "deleted": 1}):
        
        success, msg = delete_bill_record(
            company="Demo",
            bill_ref="INV-TEST-001",
            vch_date="20261110",
            vch_no="10"
        )
        assert success is True
        assert "deleted successfully" in msg

def test_update_bill_record_mocked():
    with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
         patch("src.tally_service.delete_single_voucher", return_value={"success": True, "deleted": 1}), \
         patch("src.tally_service.post_single_bill", return_value={"success": True, "created": 1}):
        
        success, msg = update_bill_record(
            company="Demo",
            old_bill_ref="INV-OLD-123",
            old_vch_date="20261110",
            old_vch_no="12",
            new_vendor="Blue Star India Pvt Ltd",
            new_item="Air Conditioner",
            new_category="Purchase Accounts",
            new_amount=15000.0,
            new_date="20261110",
            new_bill_ref="INV-NEW-123"
        )
        assert success is True
        assert "successfully updated" in msg
        assert "15,000.00" in msg

def test_delete_bill_cleans_state_ui_log(tmp_path):
    import json
    from pathlib import Path

    from src.app_paths import get_state_dir
    log_file = get_state_dir() / "ui_vouchers_log.json"  # test data dir (see conftest.py)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    initial_data = [
        {"ref": "INV-TO-DELETE", "vendor": "Some Vendor", "amount": 100.0},
        {"ref": "INV-TO-KEEP", "vendor": "Other Vendor", "amount": 200.0},
    ]
    with open(log_file, "w", encoding="utf-8") as f:
        json.dump(initial_data, f)

    with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
         patch("src.tally_service.delete_single_voucher", return_value={"success": True, "deleted": 1}):
        success, _ = delete_bill_record(company="Demo", bill_ref="INV-TO-DELETE")
        assert success is True

    with open(log_file, "r", encoding="utf-8") as f:
        remaining = json.load(f)

    assert len(remaining) == 1
    assert remaining[0]["ref"] == "INV-TO-KEEP"
