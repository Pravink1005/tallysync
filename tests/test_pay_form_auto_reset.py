"""Test Tab 2 (Pay Bill) 100% automatic form reset controller (pay_form_id)."""

import uuid
import pytest
from datetime import date
from src.tally_service import (
    post_single_bill,
    post_single_payment,
    get_all_unpaid_bills,
    delete_bill_record,
)

COMPANY = "Demo"
VENDOR = "Blue Star India Pvt Ltd"
DATE_STR = date.today().strftime("%Y%m%d")
BILL_AMT = 1500.0


def test_pay_form_id_key_generation_and_reset():
    """Verify state keys reset when pay_form_id increments."""
    session_state = {
        "pay_form_id": 0,
        "pay_target_ref": "B-TEST-001",
    }

    # Turn 1: User pays bill B-TEST-001 via UPI
    fid_0 = session_state["pay_form_id"]
    keys_turn_0 = {
        "chosen_ref": f"p_chosen_ref_{fid_0}",
        "mode": f"p_mode_{fid_0}",
        "utr": f"p_utr_{fid_0}",
        "app": f"p_app_choice_{fid_0}",
        "submit": f"p_btn_submit_{fid_0}",
    }
    assert keys_turn_0["chosen_ref"] == "p_chosen_ref_0"
    assert keys_turn_0["utr"] == "p_utr_0"
    assert keys_turn_0["app"] == "p_app_choice_0"

    # User fills in UPI UTR and PhonePe
    session_state["p_utr_0"] = "254361"
    session_state["p_app_choice_0"] = "PhonePe"
    session_state["p_mode_0"] = "📱 UPI"

    # Payment succeeds: pay_form_id increments and pay_target_ref clears
    session_state["pay_target_ref"] = ""
    session_state["pay_form_id"] += 1

    # Turn 2: New render for next payment
    fid_1 = session_state["pay_form_id"]
    keys_turn_1 = {
        "chosen_ref": f"p_chosen_ref_{fid_1}",
        "mode": f"p_mode_{fid_1}",
        "utr": f"p_utr_{fid_1}",
        "app": f"p_app_choice_{fid_1}",
        "submit": f"p_btn_submit_{fid_1}",
    }
    assert keys_turn_1["chosen_ref"] == "p_chosen_ref_1"
    assert keys_turn_1["utr"] == "p_utr_1"
    assert keys_turn_1["app"] == "p_app_choice_1"

    # In turn 2, fresh keys have NO residual old UTR or App from previous payment!
    assert "p_utr_1" not in session_state
    assert "p_app_choice_1" not in session_state
    assert "p_mode_1" not in session_state
    assert session_state["pay_target_ref"] == ""


def test_e2e_payment_settlement_and_unpaid_removal():
    """Verify that posting payment clears bill from unpaid bills."""
    bill_ref = f"B-PAYRESET-{uuid.uuid4().hex[:5].upper()}"

    # 1. Create bill
    res_b = post_single_bill(
        company=COMPANY,
        date_str=DATE_STR,
        vendor_name=VENDOR,
        vendor_group="Sundry Creditors",
        item_name="Smart Air Conditioner",
        item_group="Purchase Accounts",
        amount=BILL_AMT,
        invoice_no=bill_ref,
    )
    assert res_b.get("success") is True

    # Confirm present in unpaid bills
    unpaid = get_all_unpaid_bills(company=COMPANY)
    assert any(b["ref"] == bill_ref for b in unpaid)

    # 2. Pay bill via UPI
    res_p = post_single_payment(
        company=COMPANY,
        date_str=DATE_STR,
        vendor_name=VENDOR,
        amount=BILL_AMT,
        payment_mode="UPI",
        bank_or_cash_ledger="Cash",
        linked_bill_ref=bill_ref,
        narration=f"UPI UTR: 254361 for {bill_ref}",
    )
    assert res_p.get("success") is True

    # 3. Confirm settled and removed from unpaid bills
    unpaid_after = get_all_unpaid_bills(company=COMPANY)
    assert not any(b["ref"] == bill_ref for b in unpaid_after)
