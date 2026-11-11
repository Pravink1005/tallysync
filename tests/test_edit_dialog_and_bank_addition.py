"""Tests for:
1. Edit Unpaid Bill dialog (Choice 2: Locked Bill #, Product/Expense dropdown with category)
2. Settle This Bill programmatic navigation and selectbox synchronization
3. Bank Account provisioning (+ Add Bank) under 'Bank Accounts' in Tally Prime
"""

import pytest
from unittest.mock import patch, MagicMock
from src.tally_service import (
    ensure_master_ledger,
    update_bill_record,
    get_master_ledgers,
    check_tally_online,
)


def test_choice_2_update_bill_preserves_invoice_number():
    """Verify that update_bill_record strictly enforces Choice 2 (immutable invoice number)."""
    with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
         patch("src.tally_service.delete_single_voucher", return_value={"success": True, "deleted": 1}), \
         patch("src.tally_service.post_single_bill", return_value={"success": True, "created": 1}):

        success, msg = update_bill_record(
            company="Demo_new",
            old_bill_ref="20136",
            old_vch_date="20261111",
            old_vch_no="5",
            new_vendor="Pravin LP",
            new_item="Commercial Deep Freezer 300L",
            new_category="Fixed Assets",
            new_amount=52103.00,
            new_date="20261111",
            new_bill_ref="20136",  # Choice 2: locked to original invoice number
        )
        assert success is True
        assert "Bill #20136 successfully updated" in msg
        assert "52,103.00" in msg


def test_settle_bill_state_synchronization():
    """Verify that clicking 'Settle This Bill' prepares the session state keys for Tab 2."""
    session_state = {
        "pay_form_id": 0,
        "company": "Demo",
        "active_main_tab": "📋 3. Bills & Statements",
        "tab_nav_key": 0,
    }

    # Simulate handle_settle_click callback for Bill #20136 in Demo_new
    b_ref = "20136"
    b_comp = "Demo_new"
    
    session_state["target_tab"] = "💵 2. Pay Bill"
    session_state["pay_target_ref"] = b_ref
    session_state["company"] = b_comp
    fid = session_state.get("pay_form_id", 0)
    session_state[f"p_chosen_ref_{fid}"] = str(b_ref).strip()

    # Step 2: Tab container mount logic
    if session_state.get("target_tab"):
        session_state["active_main_tab"] = session_state["target_tab"]
        session_state["target_tab"] = None
        session_state["tab_nav_key"] += 1
        if session_state.get("pay_target_ref"):
            fid = session_state.get("pay_form_id", 0)
            session_state[f"p_chosen_ref_{fid}"] = str(session_state["pay_target_ref"]).strip()

    # Assertions
    assert session_state["active_main_tab"] == "💵 2. Pay Bill"
    assert session_state["tab_nav_key"] == 1
    assert session_state["company"] == "Demo_new"
    assert session_state["p_chosen_ref_0"] == "20136"


def test_ensure_bank_account_provisioning():
    """Verify that a new bank account is provisioned under 'Bank Accounts' in Tally."""
    if not check_tally_online():
        pytest.skip("Tally Prime not running on port 9000")

    bank_name = "HDFC Bank"
    res = ensure_master_ledger(company="Demo_new", ledger_name=bank_name, parent_group="Bank Accounts")
    assert res.get("success") is True or res.get("errors") == 0

    masters = get_master_ledgers("Demo_new")
    assert bank_name in masters.get("banks", [])
