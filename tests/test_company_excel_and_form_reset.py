"""Test company-specific Excel isolation and bill form auto-reset flow."""

import os
from pathlib import Path
import shutil
import pytest
from datetime import date
import openpyxl

from src.tally_service import (
    get_data_dir,
    sanitize_company_folder_name,
    get_company_excel_path,
    append_bill_to_excel,
    append_payment_to_excel,
    is_excel_file_locked,
)


def test_sanitize_company_folder_name():
    assert sanitize_company_folder_name("Demo") == "Demo"
    assert sanitize_company_folder_name("Demo_new") == "Demo_new"
    assert sanitize_company_folder_name("Demo / Branch: 1") == "Demo _ Branch_ 1"
    assert sanitize_company_folder_name("Company.Ltd.") == "Company.Ltd"
    assert sanitize_company_folder_name("") == "Default_Company"
    assert sanitize_company_folder_name("   ") == "Default_Company"


def test_get_company_excel_path():
    p_bill = get_company_excel_path("Demo_new", "bill")
    p_pay = get_company_excel_path("Demo_new", "payment")
    base = get_data_dir() / "data" / "input"
    assert p_bill == base / "Demo_new" / "Bill_Entry.xlsx"
    assert p_pay == base / "Demo_new" / "Payment_Entry.xlsx"

    # When no company is provided, fallback to root input
    p_root_bill = get_company_excel_path(None, "bill")
    assert p_root_bill == base / "Bill_Entry.xlsx"


def test_company_excel_isolation():
    test_comp = "Test_Demo_New"
    comp_dir = get_data_dir() / "data" / "input" / test_comp

    # Ensure clean state before test
    if comp_dir.exists():
        shutil.rmtree(comp_dir)

    try:
        # 1. Append bill to Test_Demo_New
        bill_res = append_bill_to_excel(
            date_val=date(2026, 11, 11),
            item_name="Air Conditioner 2 Ton",
            vendor_name="Pravin Kumar LLP",
            amount=50000.0,
            company=test_comp,
        )
        assert bill_res["success"] is True
        assert Path(bill_res["file"]) == comp_dir / "Bill_Entry.xlsx"
        assert (comp_dir / "Bill_Entry.xlsx").exists()

        # 2. Append payment to Test_Demo_New
        pay_res = append_payment_to_excel(
            date_val=date(2026, 11, 11),
            vendor_name="Pravin Kumar LLP",
            bank_or_cash="HDFC Bank",
            amount=50000.0,
            company=test_comp,
        )
        assert pay_res["success"] is True
        assert Path(pay_res["file"]) == comp_dir / "Payment_Entry.xlsx"
        assert (comp_dir / "Payment_Entry.xlsx").exists()

        # 3. Verify content of Bill_Entry.xlsx
        wb_b = openpyxl.load_workbook(comp_dir / "Bill_Entry.xlsx")
        sheet_name = "Nov-2026"
        assert sheet_name in wb_b.sheetnames
        ws_b = wb_b[sheet_name]
        rows_b = list(ws_b.iter_rows(values_only=True))
        # Row 0: Header, Row 1: Item debit, Row 2: Vendor credit
        assert rows_b[0] == ("Date", "Particulars", "Debit", "Credit")
        assert rows_b[1][1] == "Air Conditioner 2 Ton"
        assert rows_b[1][2] == 50000.0
        assert rows_b[2][1] == "To Pravin Kumar LLP"
        assert rows_b[2][3] == 50000.0
        wb_b.close()

        # 4. Verify content of Payment_Entry.xlsx
        wb_p = openpyxl.load_workbook(comp_dir / "Payment_Entry.xlsx")
        assert sheet_name in wb_p.sheetnames
        ws_p = wb_p[sheet_name]
        rows_p = list(ws_p.iter_rows(values_only=True))
        assert rows_p[0] == ("Date", "Particulars", "Debit", "Credit")
        assert rows_p[1][1] == "Pravin Kumar LLP"
        assert rows_p[1][2] == 50000.0
        assert rows_p[2][1] == "HDFC Bank"
        assert rows_p[2][3] == 50000.0
        wb_p.close()

        # 5. Verify file locking check on company path
        assert is_excel_file_locked(comp_dir / "Bill_Entry.xlsx") is False
        assert is_excel_file_locked(comp_dir / "Payment_Entry.xlsx") is False

    finally:
        # Cleanup test folder
        if comp_dir.exists():
            shutil.rmtree(comp_dir)


def test_form_auto_reset_simulation():
    """Simulate Streamlit bill_form_id auto-reset mechanism."""
    session_state = {
        "bill_form_id": 0,
        "company": "Demo_new",
    }

    # Turn 1: User types in fields
    form_id_1 = session_state["bill_form_id"]
    widget_keys_turn_1 = {
        "ref": f"b_ref_{form_id_1}",
        "amt": f"b_amt_{form_id_1}",
        "vendor": f"b_v_choice_{form_id_1}",
    }
    assert widget_keys_turn_1["ref"] == "b_ref_0"
    assert widget_keys_turn_1["amt"] == "b_amt_0"

    # Simulate user filled values in session_state widgets
    session_state["b_ref_0"] = "0001"
    session_state["b_amt_0"] = 15000.0

    # Bill is successfully saved -> increment form_id
    session_state["bill_form_id"] += 1

    # Turn 2: New form rendered with updated form_id
    form_id_2 = session_state["bill_form_id"]
    widget_keys_turn_2 = {
        "ref": f"b_ref_{form_id_2}",
        "amt": f"b_amt_{form_id_2}",
        "vendor": f"b_v_choice_{form_id_2}",
    }
    assert widget_keys_turn_2["ref"] == "b_ref_1"
    assert widget_keys_turn_2["amt"] == "b_amt_1"

    # In turn 2, the widget keys are fresh and have no residual user values
    assert "b_ref_1" not in session_state
    assert "b_amt_1" not in session_state
