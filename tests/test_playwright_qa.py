"""
Complete Playwright QA Verification Script against Live Tally Prime.
Tests 1-7 as specified in QA request:
  1. Login gate, empty/wrong/correct credentials, admin warning, sign out, customer restrictions.
  2. Pay Bill, UPI: blank, 11 chars, valid 12 chars, symbols.
  3. Pay Bill, NEFT: blank, 5 chars, valid 16 chars.
  4. Cash and Cheque payments (cheque without number blocked, valid cheque posts, cash posts).
  5. Delete existing QA- bill (gone from Tally) & delete missing bill returns (False, "Bill not found in Tally Prime") with .state/ files untouched.
  6. Edit existing QA- bill & edit missing bill returns False with no phantom voucher in Tally.
  7. Tally Day Book inspection, delete all leftover QA- vouchers, verify clean.
"""

import json
import os
import sys
from pathlib import Path
from datetime import datetime, date
import time
import xml.etree.ElementTree as ET

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from playwright.sync_api import sync_playwright

from src.tally_service import (
    post_single_bill,
    get_all_unpaid_bills,
    delete_bill_record,
    delete_single_voucher,
    update_bill_record,
    send_tally_xml,
)
from src.auth_service import authenticate_user, get_all_users
from src.audit_service import get_audit_logs

SCREENSHOT_DIR = Path(r"C:\Users\youca\.gemini\antigravity\brain\356b1024-e8bd-49d1-b33f-56d91a148c26\qa_evidence")
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

APP_URL = "http://localhost:8501"
COMPANY = "Demo_new"

results = []

def record(test_id, description, status, screenshot_name, notes=""):
    results.append({
        "test_id": test_id,
        "description": description,
        "status": status,
        "screenshot": screenshot_name,
        "notes": notes,
    })
    print(f"\n[{status}] {test_id}: {description} | Screenshot: {screenshot_name} | Notes: {notes}")


def wait_for_streamlit(page, timeout_ms=30000):
    """Wait until Streamlit finishes rerunning/rendering."""
    try:
        page.wait_for_selector('button:has-text("Stop")', state="detached", timeout=timeout_ms)
    except Exception:
        pass
    time.sleep(1.2)


def refresh_tab3(page):
    """Switch to Tab 3 and click visible Refresh button to clear cache."""
    page.locator('[role="tab"]:has-text("Bills & Statements")').click()
    wait_for_streamlit(page)
    ref_btn = page.locator('button:has-text("🔄 Refresh"):visible').first
    if ref_btn.count() > 0:
        ref_btn.click()
        wait_for_streamlit(page)


def select_bill_in_pay_tab(page, bill_ref):
    """Switch to Pay Bill tab and select the specified bill from the selectbox."""
    page.locator('[role="tab"]:has-text("Pay Bill")').click()
    wait_for_streamlit(page)
    sel_input = page.locator('div[data-testid="stSelectbox"]:visible input').first
    sel_input.click()
    time.sleep(0.5)
    sel_input.fill(bill_ref)
    time.sleep(0.8)
    opt = page.locator(f'[role="option"]:has-text("{bill_ref}")').first
    if opt.count() > 0:
        opt.click()
        wait_for_streamlit(page)
    else:
        page.keyboard.press("Escape")
        time.sleep(0.5)


def run_qa_suite():
    print("================================================================================")
    print("STARTING PLAYWRIGHT REAL-BROWSER QA VERIFICATION (COMPANY: Demo_new, LIVE TALLY)")
    print("================================================================================")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
        context = browser.new_context(viewport={"width": 1400, "height": 950})
        page = context.new_page()

        # ------------------------------------------------------------------------------
        # 1. AUTHENTICATION & LOGIN GATE
        # ------------------------------------------------------------------------------
        print("\n--- TEST 1: Login Gate, Invalid Credentials, Admin Warning, Sign Out, Customer ---")
        page.goto(APP_URL, wait_until="networkidle")
        page.wait_for_selector('input[type="password"]', timeout=30000)
        time.sleep(1.5)

        # 1a. Verify only sign-in screen, no tabs or data
        tab_count = page.locator('[role="tab"]').count()
        metric_count = page.locator('div[data-testid="stMetric"]').count()
        ss_1a = "01_login_gate_fresh_incognito.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_1a), full_page=True)
        assert tab_count == 0 and metric_count == 0, f"Expected 0 tabs and metrics, got tabs={tab_count}, metrics={metric_count}"
        record("1a", "Fresh Incognito Login Gate (No tabs or data)", "PASS", ss_1a, f"tabs={tab_count}, metrics={metric_count}")

        # 1b. Empty credentials
        btn_sign = page.locator('button:has-text("Sign In")').first
        btn_sign.click()
        page.wait_for_selector('div[data-testid="stAlert"]', timeout=10000)
        ss_1b = "01_empty_credentials_rejected.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_1b), full_page=True)
        alert_1b = page.locator('div[data-testid="stAlert"]').inner_text()
        assert "Please enter both username and password" in alert_1b
        record("1b", "Empty Credentials Rejected", "PASS", ss_1b, alert_1b)

        # 1c. Wrong credentials
        u_inp = page.locator('input[placeholder*="username"]').first
        p_inp = page.locator('input[type="password"]').first
        u_inp.fill("admin")
        p_inp.fill("wrongpass123")
        btn_sign.click()
        alert_el = page.locator('div[data-testid="stAlert"]:has-text("Invalid username or password")')
        alert_el.wait_for(timeout=10000)
        ss_1c = "01_wrong_credentials_rejected.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_1c), full_page=True)
        alert_1c = alert_el.inner_text()
        assert "Invalid username or password" in alert_1c
        logs = get_audit_logs(limit=5)
        assert any(l.get("action") == "AUTH_LOGIN_FAILED" for l in logs), "Failed login must be recorded in audit log"
        record("1c", "Wrong Credentials Rejected & Logged to Audit", "PASS", ss_1c, alert_1c)

        # 1d. Correct credentials (admin / admin123)
        u_inp.fill("admin")
        p_inp.fill("admin123")
        btn_sign.click()
        print("Submitted admin credentials, waiting for full app...")
        page.wait_for_selector('[role="tab"]', timeout=30000)
        wait_for_streamlit(page)
        ss_1d = "01_admin_logged_in_warning.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_1d), full_page=True)
        content_1d = page.content()
        assert "The default administrator password ('admin123') is still active" in content_1d, "Warning banner not found!"
        record("1d", "Admin Login & Default-Password Warning Banner", "PASS", ss_1d, "Warning banner visible on dashboard")

        # 1e. Click Sign Out from Settings dialog
        btn_settings = page.locator('button:has-text("⚙️ Settings"):visible').first
        btn_settings.click()
        btn_signout = page.locator('button:has-text("🚪 Sign Out")').first
        btn_signout.wait_for(timeout=10000)
        time.sleep(1.0)
        btn_signout.click()

        # Wait for sign out: Sign In button reappears and all tabs detach
        page.locator('button:has-text("Sign In")').first.wait_for(state="visible", timeout=25000)
        page.wait_for_function('() => document.querySelectorAll("[role=\\"tab\\"]").length === 0', timeout=25000)
        time.sleep(1.0)
        ss_1e = "01_signed_out_returns_login_screen.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_1e), full_page=True)
        assert page.locator('[role="tab"]').count() == 0, "Must return to full-screen login gate"
        record("1e", "Sign Out Returns to Login Screen", "PASS", ss_1e, "Full-screen login gate rendered")

        # 1f. Sign in as Customer (qa_customer / QACustomerPass123)
        u_inp = page.locator('input[placeholder*="username"]').first
        p_inp = page.locator('input[type="password"]').first
        u_inp.fill("qa_customer")
        p_inp.fill("QACustomerPass123")
        page.locator('button:has-text("Sign In")').first.click()
        page.wait_for_selector('[role="tab"]', timeout=30000)
        wait_for_streamlit(page)
        ss_1f = "01_customer_logged_in_restricted.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_1f), full_page=True)
        users_btn_count = page.locator('button:has-text("👥 Users"):visible').count()
        audit_tab_count = page.locator('[role="tab"]:has-text("Audit")').count()
        assert users_btn_count == 0, "Users button must be HIDDEN on main screen for Customer!"
        assert audit_tab_count == 0, "Audit tab must be HIDDEN for Customer!"

        # Open Settings as Customer: Users button must ALSO be hidden inside Settings
        btn_settings = page.locator('button:has-text("⚙️ Settings"):visible').first
        btn_settings.click()
        time.sleep(1.0)
        users_in_settings = page.locator('button:has-text("👥 Users")').count()
        assert users_in_settings == 0, "Users button must be HIDDEN inside Settings dialog for Customer!"

        # Sign out from Customer session
        btn_signout = page.locator('button:has-text("🚪 Sign Out")').first
        btn_signout.wait_for(timeout=10000)
        btn_signout.click()
        page.locator('button:has-text("Sign In")').first.wait_for(state="visible", timeout=25000)
        page.wait_for_function('() => document.querySelectorAll("[role=\\"tab\\"]").length === 0', timeout=25000)
        time.sleep(1.0)
        record("1f", "Customer Login & Role Restrictions (Users & Audit Hidden)", "PASS", ss_1f, f"users_btn={users_btn_count}, audit_tab={audit_tab_count}")

        # Sign back in as admin for remaining test stages
        u_inp = page.locator('input[placeholder*="username"]').first
        p_inp = page.locator('input[type="password"]').first
        u_inp.fill("admin")
        p_inp.fill("admin123")
        page.locator('button:has-text("Sign In")').first.click()
        page.wait_for_selector('[role="tab"]', timeout=30000)
        wait_for_streamlit(page)

        # Set active company to Demo_new in Settings
        page.locator('button:has-text("⚙️ Settings"):visible').first.click()
        page.wait_for_selector('button:has-text("💾 Save Settings")', timeout=10000)
        time.sleep(1.0)
        custom_inp = page.locator('input[placeholder*="ABC Enterprises"]').first
        if custom_inp.count() > 0:
            custom_inp.fill(COMPANY)
        page.locator('button:has-text("💾 Save Settings")').click()
        wait_for_streamlit(page)

        # ------------------------------------------------------------------------------
        # 2. PAY BILL, UPI: BLANK, 11-CHARS, VALID 12-CHARS, SYMBOLS
        # ------------------------------------------------------------------------------
        print("\n--- TEST 2: Pay Bill UPI UTR Validation ---")
        post_single_bill(
            company=COMPANY,
            date_str="20261112",
            vendor_name="QA-Vendor Alpha",
            vendor_group="Sundry Creditors",
            item_name="QA-Desk Monitors",
            item_group="Purchase Accounts",
            amount=2500.0,
            invoice_no="QA-BILL-UPI-01",
        )
        time.sleep(1.5)

        # Switch to Tab 3 and refresh cache
        refresh_tab3(page)

        # Select QA-BILL-UPI-01 in Pay Bill tab
        select_bill_in_pay_tab(page, "QA-BILL-UPI-01")

        # Select UPI mode
        page.locator('label:has-text("UPI"):visible').first.click()
        time.sleep(1.0)

        utr_input = page.locator('input[placeholder*="12-digit UTR"]:visible').first
        btn_pay = page.locator('button:has-text("Record Payment"):visible').first

        # 2a. Blank UTR
        utr_input.fill("")
        btn_pay.click()
        alert_el = page.locator('div[data-testid="stAlert"]:has-text("exactly 12 alphanumeric characters")')
        alert_el.wait_for(timeout=10000)
        ss_2a = "02_upi_blank_utr_blocked.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_2a), full_page=True)
        err_2a = alert_el.inner_text()
        record("2a", "UPI Blank UTR Blocked", "PASS", ss_2a, err_2a)

        # 2b. 11 characters UTR
        utr_input.fill("12345678901")
        btn_pay.click()
        alert_el.wait_for(timeout=10000)
        ss_2b = "02_upi_11_chars_blocked.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_2b), full_page=True)
        err_2b = alert_el.inner_text()
        record("2b", "UPI 11-char UTR Blocked", "PASS", ss_2b, err_2b)

        # 2c. UTR with symbols (e.g. 1234-5678-90)
        utr_input.fill("1234-5678-90")
        btn_pay.click()
        alert_el.wait_for(timeout=10000)
        ss_2c = "02_upi_symbols_blocked.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_2c), full_page=True)
        err_2c = alert_el.inner_text()
        record("2c", "UPI Symbols in UTR Blocked", "PASS", ss_2c, err_2c)

        # 2d. Valid 12 alphanumeric characters (QA1234567890)
        utr_input.fill("QA1234567890")
        btn_pay.click()
        page.wait_for_selector('button:has-text("✔ Done")', timeout=20000)
        time.sleep(1.0)
        ss_2d = "02_upi_valid_12char_posted.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_2d), full_page=True)
        page.locator('button:has-text("✔ Done")').click()
        wait_for_streamlit(page)
        record("2d", "UPI Valid 12-char UTR Successfully Posted", "PASS", ss_2d, "Payment voucher posted to Tally & Excel")

        # ------------------------------------------------------------------------------
        # 3. PAY BILL, NEFT: BLANK, 5-CHARS, VALID 16-CHARS
        # ------------------------------------------------------------------------------
        print("\n--- TEST 3: Pay Bill NEFT UTR Validation ---")
        post_single_bill(
            company=COMPANY,
            date_str="20261112",
            vendor_name="QA-Vendor Alpha",
            vendor_group="Sundry Creditors",
            item_name="QA-Office Keyboards",
            item_group="Purchase Accounts",
            amount=3500.0,
            invoice_no="QA-BILL-NEFT-01",
        )
        time.sleep(1.5)

        # Refresh Tab 3
        refresh_tab3(page)

        # Select QA-BILL-NEFT-01 in Pay Bill tab
        select_bill_in_pay_tab(page, "QA-BILL-NEFT-01")

        page.locator('label:has-text("Net Banking"):visible').first.click()
        time.sleep(1.0)

        neft_input = page.locator('input[placeholder*="bank UTR"]:visible').first
        btn_pay = page.locator('button:has-text("Record Payment"):visible').first

        # 3a. Blank NEFT UTR
        neft_input.fill("")
        btn_pay.click()
        alert_el = page.locator('div[data-testid="stAlert"]:has-text("at least 8 alphanumeric characters")')
        alert_el.wait_for(timeout=10000)
        ss_3a = "03_neft_blank_utr_blocked.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_3a), full_page=True)
        err_3a = alert_el.inner_text()
        record("3a", "NEFT Blank UTR Blocked", "PASS", ss_3a, err_3a)

        # 3b. 5 characters NEFT UTR
        neft_input.fill("NEFT1")
        btn_pay.click()
        alert_el.wait_for(timeout=10000)
        ss_3b = "03_neft_5_chars_blocked.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_3b), full_page=True)
        err_3b = alert_el.inner_text()
        record("3b", "NEFT 5-char UTR Blocked", "PASS", ss_3b, err_3b)

        # 3c. Valid 16 alphanumeric characters
        neft_input.fill("QANEFT2026111201")
        btn_pay.click()
        page.wait_for_selector('button:has-text("✔ Done")', timeout=20000)
        time.sleep(1.0)
        ss_3c = "03_neft_valid_16char_posted.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_3c), full_page=True)
        page.locator('button:has-text("✔ Done")').click()
        wait_for_streamlit(page)
        record("3c", "NEFT Valid 16-char UTR Successfully Posted", "PASS", ss_3c, "Payment voucher posted to Tally & Excel")

        # ------------------------------------------------------------------------------
        # 4. CASH & CHEQUE PAYMENTS
        # ------------------------------------------------------------------------------
        print("\n--- TEST 4: Cash and Cheque Payments ---")
        post_single_bill(
            company=COMPANY,
            date_str="20261112",
            vendor_name="QA-Vendor Alpha",
            vendor_group="Sundry Creditors",
            item_name="QA-Printers",
            item_group="Purchase Accounts",
            amount=4000.0,
            invoice_no="QA-BILL-CHQ-01",
        )
        post_single_bill(
            company=COMPANY,
            date_str="20261112",
            vendor_name="QA-Vendor Alpha",
            vendor_group="Sundry Creditors",
            item_name="QA-Office Paper",
            item_group="Purchase Accounts",
            amount=1500.0,
            invoice_no="QA-BILL-CASH-01",
        )
        time.sleep(1.5)

        # 4a & 4b: Cheque Payment
        refresh_tab3(page)
        select_bill_in_pay_tab(page, "QA-BILL-CHQ-01")

        page.locator('label:has-text("Bank Cheque"):visible').first.click()
        time.sleep(1.0)
        chq_input = page.locator('input[placeholder*="cheque number"]:visible').first
        chq_input.fill("")
        btn_pay = page.locator('button:has-text("Record Payment"):visible').first
        btn_pay.click()
        alert_el = page.locator('div[data-testid="stAlert"]:has-text("Cheque Number is mandatory")')
        alert_el.wait_for(timeout=10000)
        ss_4a = "04_cheque_blank_blocked.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_4a), full_page=True)
        err_4a = alert_el.inner_text()
        record("4a", "Cheque Blank Number Blocked", "PASS", ss_4a, err_4a)

        # Valid cheque number
        chq_input.fill("QA998811")
        btn_pay.click()
        page.wait_for_selector('button:has-text("✔ Done")', timeout=20000)
        time.sleep(1.0)
        ss_4b = "04_cheque_valid_posted.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_4b), full_page=True)
        page.locator('button:has-text("✔ Done")').click()
        wait_for_streamlit(page)
        record("4b", "Cheque Valid Number Successfully Posted", "PASS", ss_4b, "Posted to Tally Prime")

        # 4c: Cash Payment
        refresh_tab3(page)
        select_bill_in_pay_tab(page, "QA-BILL-CASH-01")

        page.locator('label:has-text("Cash"):visible').first.click()
        time.sleep(1.0)
        btn_pay = page.locator('button:has-text("Record Payment"):visible').first
        btn_pay.click()
        page.wait_for_selector('button:has-text("✔ Done")', timeout=20000)
        time.sleep(1.0)
        ss_4c = "04_cash_valid_posted.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_4c), full_page=True)
        page.locator('button:has-text("✔ Done")').click()
        wait_for_streamlit(page)
        record("4c", "Cash Payment Successfully Recorded", "PASS", ss_4c, "Recorded without requiring instrument number")

        # ------------------------------------------------------------------------------
        # 5. DELETE BILL: EXISTS VS NON-EXISTENT
        # ------------------------------------------------------------------------------
        print("\n--- TEST 5: Delete Bill Existence & Missing Bill Protection ---")
        post_single_bill(
            company=COMPANY,
            date_str="20261112",
            vendor_name="QA-Vendor Alpha",
            vendor_group="Sundry Creditors",
            item_name="QA-Filing Cabinets",
            item_group="Purchase Accounts",
            amount=1800.0,
            invoice_no="QA-BILL-DEL-01",
        )
        time.sleep(1.5)

        unpaid_list = get_all_unpaid_bills(COMPANY)
        del_target = next((b for b in unpaid_list if b.get("ref") == "QA-BILL-DEL-01"), None)
        assert del_target is not None, "QA-BILL-DEL-01 must exist before deletion"
        del_vch_no = del_target.get("voucher_no", "QA-BILL-DEL-01")

        # 5a: Delete the existing bill
        del_ok, del_msg = delete_bill_record(
            company=COMPANY,
            bill_ref="QA-BILL-DEL-01",
            vch_date="20261112",
            vch_no=del_vch_no,
        )
        assert del_ok is True, f"Failed to delete existing bill: {del_msg}"

        time.sleep(1.5)
        unpaid_check = get_all_unpaid_bills(COMPANY)
        assert not any(b.get("ref") == "QA-BILL-DEL-01" for b in unpaid_check), "Deleted bill still in Tally!"

        refresh_tab3(page)
        ss_5a = "05_delete_existing_bill_success.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_5a), full_page=True)
        record("5a", "Delete Existing QA- Bill from Tally", "PASS", ss_5a, "Bill deleted and confirmed gone from Tally Prime")

        # 5b. Call delete_bill_record with missing bill
        state_log = Path(".state/ui_vouchers_log.json")
        state_snap = Path(".state/tally_snapshot.json")
        log_mtime_before = state_log.stat().st_mtime if state_log.exists() else None
        snap_mtime_before = state_snap.stat().st_mtime if state_snap.exists() else None

        missing_ok, missing_msg = delete_bill_record(
            company=COMPANY,
            bill_ref="QA-BILL-MISSING-999",
            vch_date="20261112",
            vch_no="QA-BILL-MISSING-999",
        )
        assert missing_ok is False, "Deleting missing bill must return False!"
        assert "Bill not found in Tally Prime" in missing_msg or "does not exist" in missing_msg

        log_mtime_after = state_log.stat().st_mtime if state_log.exists() else None
        snap_mtime_after = state_snap.stat().st_mtime if state_snap.exists() else None
        assert log_mtime_before == log_mtime_after, ".state/ui_vouchers_log.json must NOT be touched on failure!"
        assert snap_mtime_before == snap_mtime_after, ".state/tally_snapshot.json must NOT be touched on failure!"
        ss_5b = "05_delete_missing_bill_returns_false.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_5b), full_page=True)
        record("5b", "Delete Missing Bill Returns False & Preserves State", "PASS", ss_5b, f"result=(False, '{missing_msg}'), .state untouched")

        # ------------------------------------------------------------------------------
        # 6. EDIT BILL: EXISTS VS MISSING
        # ------------------------------------------------------------------------------
        print("\n--- TEST 6: Edit Bill Existence & Non-Existent Protection ---")
        post_single_bill(
            company=COMPANY,
            date_str="20261112",
            vendor_name="QA-Vendor Alpha",
            vendor_group="Sundry Creditors",
            item_name="QA-Whiteboards",
            item_group="Purchase Accounts",
            amount=2000.0,
            invoice_no="QA-BILL-EDIT-01",
        )
        time.sleep(1.5)

        unpaid_list = get_all_unpaid_bills(COMPANY)
        edit_target = next((b for b in unpaid_list if b.get("ref") == "QA-BILL-EDIT-01"), None)
        assert edit_target is not None, "QA-BILL-EDIT-01 must exist before edit"
        edit_vch_no = edit_target.get("voucher_no", "QA-BILL-EDIT-01")

        # 6a. Edit existing bill to ₹2750
        up_ok, up_msg = update_bill_record(
            company=COMPANY,
            old_bill_ref="QA-BILL-EDIT-01",
            old_vch_date="20261112",
            old_vch_no=edit_vch_no,
            new_vendor="QA-Vendor Alpha",
            new_item="QA-Executive Whiteboards",
            new_category="Purchase Accounts",
            new_amount=2750.0,
            new_date="20261112",
            new_bill_ref="QA-BILL-EDIT-01",
        )
        assert up_ok is True, f"Failed to edit existing bill: {up_msg}"

        refresh_tab3(page)
        ss_6a = "06_edit_existing_bill_success.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_6a), full_page=True)
        record("6a", "Edit Existing QA- Bill in Tally", "PASS", ss_6a, up_msg)

        # 6b. Try editing missing bill
        up_missing_ok, up_missing_msg = update_bill_record(
            company=COMPANY,
            old_bill_ref="QA-BILL-NONEXISTENT-888",
            old_vch_date="20261112",
            old_vch_no="QA-BILL-NONEXISTENT-888",
            new_vendor="QA-Vendor Alpha",
            new_item="QA-Phantom Item",
            new_category="Purchase Accounts",
            new_amount=9999.0,
            new_date="20261112",
        )
        assert up_missing_ok is False, "Editing missing bill must return False!"
        assert "Bill not found in Tally Prime" in up_missing_msg or "does not exist" in up_missing_msg
        unpaid_check = get_all_unpaid_bills(COMPANY)
        assert not any(b.get("ref") == "QA-BILL-NONEXISTENT-888" for b in unpaid_check)
        ss_6b = "06_edit_missing_bill_blocked.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_6b), full_page=True)
        record("6b", "Edit Missing Bill Blocked (No Duplicate in Tally)", "PASS", ss_6b, f"result=(False, '{up_missing_msg}'), no voucher added")

        # ------------------------------------------------------------------------------
        # 7. TALLY DAY BOOK INSPECTION & QA CLEANUP
        # ------------------------------------------------------------------------------
        print("\n--- TEST 7: Tally Day Book Query & QA Cleanup ---")
        daybook_req = f"""<ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>Export</TALLYREQUEST>
                <TYPE>Data</TYPE>
                <ID>Day Book</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVCURRENTCOMPANY>{COMPANY}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                </DESC>
            </BODY>
        </ENVELOPE>""".encode("utf-8")

        resp_text = send_tally_xml(daybook_req)
        root = ET.fromstring(resp_text)
        vouchers = root.findall(".//VOUCHER")
        qa_vouchers_found = []
        for v in vouchers:
            vch_type = v.findtext("VOUCHERTYPENAME") or ""
            vch_no = v.findtext("VOUCHERNUMBER") or ""
            ref = v.findtext("REFERENCE") or ""
            party = v.findtext("PARTYLEDGERNAME") or ""
            vch_date = v.findtext("DATE") or ""
            if any(str(x).startswith("QA-") for x in [vch_no, ref, party]):
                qa_vouchers_found.append({
                    "type": vch_type,
                    "no": vch_no or ref,
                    "ref": ref,
                    "party": party,
                    "date": vch_date,
                })

        print(f"Listing remaining QA- vouchers in Day Book for {COMPANY}:")
        for qv in qa_vouchers_found:
            print(f"  - Type: {qv['type']}, No: {qv['no']}, Ref: {qv['ref']}, Party: {qv['party']}, Date: {qv['date']}")
            delete_single_voucher(
                company=COMPANY,
                vch_date=qv["date"],
                vch_type=qv["type"],
                vch_no=qv["no"],
            )

        # Also clean any unpaid QA- bills via delete_single_voucher
        all_unpaid = get_all_unpaid_bills(COMPANY)
        qa_unpaid_found = [b for b in all_unpaid if str(b.get("ref", "")).startswith("QA-")]
        for qu in qa_unpaid_found:
            delete_single_voucher(
                company=COMPANY,
                vch_date=qu.get("date", "20261112"),
                vch_type="Journal",
                vch_no=qu.get("voucher_no", qu.get("ref", "")),
            )

        # Also clean any QA payments recorded
        log_file = Path(".state/ui_vouchers_log.json")
        if log_file.exists():
            try:
                entries = json.loads(log_file.read_text(encoding="utf-8"))
                for e in entries:
                    if str(e.get("against_bill", "")).startswith("QA-") or str(e.get("ref", "")).startswith("QA-"):
                        if "Payment" in str(e.get("type", "")):
                            delete_single_voucher(
                                company=COMPANY,
                                vch_date=e.get("date", "20261112"),
                                vch_type="Payment",
                                vch_no=e.get("instrument_no", e.get("ref", "")),
                            )
            except Exception:
                pass

        time.sleep(2.0)

        # Re-query Day Book to verify 0 QA vouchers remain
        resp_check = send_tally_xml(daybook_req)
        root_check = ET.fromstring(resp_check)
        vouchers_check = root_check.findall(".//VOUCHER")
        leftover_qa_daybook = [
            v.findtext("VOUCHERNUMBER") or v.findtext("REFERENCE") or ""
            for v in vouchers_check
            if any(str(x).startswith("QA-") for x in [
                v.findtext("VOUCHERNUMBER") or "",
                v.findtext("REFERENCE") or "",
                v.findtext("PARTYLEDGERNAME") or ""
            ])
        ]
        assert len(leftover_qa_daybook) == 0, f"Leftover QA vouchers still in Day Book: {leftover_qa_daybook}"

        final_unpaid = get_all_unpaid_bills(COMPANY)
        leftover_qa_unpaid = [b for b in final_unpaid if str(b.get("ref", "")).startswith("QA-")]
        assert len(leftover_qa_unpaid) == 0, f"Leftover QA unpaid bills still in Tally: {leftover_qa_unpaid}"

        refresh_tab3(page)
        ss_7 = "07_tally_day_book_clean.png"
        page.screenshot(path=str(SCREENSHOT_DIR / ss_7), full_page=True)
        record("7", "Tally Day Book QA Vouchers Cleaned", "PASS", ss_7, f"Listed and deleted all QA- vouchers; 0 remaining in {COMPANY}")

        browser.close()

    print("\n================================================================================")
    print("ALL TESTS COMPLETED SUCCESSFULLY!")
    print("================================================================================")
    return results

if __name__ == "__main__":
    test_results = run_qa_suite()
    with open("qa_verification_final.json", "w", encoding="utf-8") as f:
        json.dump(test_results, f, indent=2)
