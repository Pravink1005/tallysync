"""Unit & Live Integration tests for tally_service."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import unittest
from decimal import Decimal

from src.tally_service import (
    check_tally_online,
    ensure_tally_running,
    get_master_ledgers,
    ensure_master_ledger,
    post_single_bill,
    post_single_payment,
    get_vendor_statement,
    get_all_vouchers_summary,
)


class TestTallyService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Ensure Tally Prime is active on port 9000
        cls.online = ensure_tally_running(host="127.0.0.1", port=9000, timeout=20)
        assert cls.online, "Tally Prime failed to start or is not accessible on port 9000"

    def test_01_summary_query(self):
        summary = get_all_vouchers_summary("Demo")
        self.assertTrue(summary["online"])
        self.assertEqual(summary["company"], "Demo")
        self.assertGreaterEqual(summary["total_vouchers"], 0)
        print(f"\n[TEST 01] Current Tally Vouchers: Total={summary['total_vouchers']} (Journals={summary['journal_count']}, Payments={summary['payment_count']})")

    def test_02_get_master_ledgers(self):
        masters = get_master_ledgers("Demo")
        self.assertIn("Canara Bank", masters["banks"])
        self.assertIn("Cash", masters["cash"])
        self.assertIsInstance(masters["vendors"], list)
        print(f"[TEST 02] Masters Loaded: {len(masters['all_ledgers'])} ledgers, {len(masters['vendors'])} vendors, {len(masters['banks'])} banks")

    def test_03_create_new_master_ledger(self):
        res = ensure_master_ledger("Demo", "Test Carrier Midea India Pvt Ltd", "Sundry Creditors")
        self.assertTrue(res["success"] or res["errors"] == 0)
        print(f"[TEST 03] Master Provisioned: Test Carrier Midea India Pvt Ltd (Sundry Creditors)")

    def test_04_post_bill_and_cheque_reconciliation(self):
        import uuid
        uid = uuid.uuid4().hex[:6].upper()
        vendor = f"Test Vendor {uid}"
        item = f"Split AC 2.0 Ton {uid}"

        # 1. Post a new Bill for an AC
        bill_res = post_single_bill(
            company="Demo",
            date_str="20260315",
            vendor_name=vendor,
            vendor_group="Sundry Creditors",
            item_name=item,
            item_group="Fixed Assets",
            amount=42500.00,
            invoice_no=f"INV-TEST-{uid}",
            narration="Test Purchase of Split AC",
        )
        self.assertTrue(bill_res["success"], f"Failed to post bill: {bill_res.get('line_error')}")
        print(f"[TEST 04A] Bill Posted: Rs. 42,500.00 for {vendor} (Journal Vch Created)")

        # 2. Check vendor statement (Should show Rs. 42,500 pending)
        stmt1 = get_vendor_statement("Demo", vendor)
        self.assertEqual(len(stmt1["transactions"]), 1)
        self.assertEqual(stmt1["closing_balance"], 42500.00)
        self.assertFalse(stmt1["is_settled"])
        print(f"[TEST 04B] Vendor Statement (Post-Bill): Liability = Rs. {stmt1['closing_balance']:,.2f} [UNSETTLED]")

        # 3. Post a Payment settling the bill via Cheque
        pay_res = post_single_payment(
            company="Demo",
            date_str="20260318",
            vendor_name=vendor,
            amount=42500.00,
            payment_mode="Cheque",
            bank_or_cash_ledger="Canara Bank",
            cheque_no=f"CHQ{uid}",
            cheque_date_str="20260318",
            branch="MG Road",
            authorised_person="Director",
        )
        self.assertTrue(pay_res["success"], f"Failed to post payment: {pay_res.get('line_error')}")
        print(f"[TEST 04C] Payment Posted: Rs. 42,500.00 via Cheque #CHQ{uid} on Canara Bank")

        # 4. Check vendor statement again (Should now be 0.00 - Perfectly Settled!)
        stmt2 = get_vendor_statement("Demo", vendor)
        self.assertEqual(len(stmt2["transactions"]), 2)
        self.assertEqual(stmt2["closing_balance"], 0.00)
        self.assertTrue(stmt2["is_settled"])
        print(f"[TEST 04D] Vendor Statement (Post-Payment): Liability = Rs. {stmt2['closing_balance']:,.2f} [100% SETTLED!]")

    def test_05_multi_mode_cash_and_gpay(self):
        # Test Cash payment (no bank allocation)
        c_vendor = f"Test Local Stationery Mart {int(__import__('time').time()) % 100000}"
        c_bill = post_single_bill("Demo", "20260320", c_vendor, "Sundry Creditors", "Office Supplies (Direct Expenses)", "Direct Expenses", 1500.00)
        self.assertTrue(c_bill["success"])
        c_pay = post_single_payment("Demo", "20260320", c_vendor, 1500.00, "Cash", "Cash")
        self.assertTrue(c_pay["success"])
        c_stmt = get_vendor_statement("Demo", c_vendor)
        self.assertEqual(c_stmt["closing_balance"], 0.00)
        print("[TEST 05A] Cash Mode Test: Bill Rs. 1,500 + Cash Payment Rs. 1,500 -> Balance Rs. 0.00")

        # Test GPay / UPI payment
        u_vendor = f"Test Digital Cloud Hosting {int(__import__('time').time()) % 100000}"
        u_bill = post_single_bill("Demo", "20260322", u_vendor, "Sundry Creditors", "Software Cloud Subscriptions", "Indirect Expenses", 3500.00)
        self.assertTrue(u_bill["success"])
        u_pay = post_single_payment("Demo", "20260322", u_vendor, 3500.00, "GPay / UPI", "Canara Bank", cheque_no="UPI-REF-98124098")
        self.assertTrue(u_pay["success"])
        u_stmt = get_vendor_statement("Demo", u_vendor)
        self.assertEqual(u_stmt["closing_balance"], 0.00)
        print("[TEST 05B] GPay / UPI Mode Test: Bill Rs. 3,500 + UPI Payment Rs. 3,500 -> Balance Rs. 0.00")


if __name__ == "__main__":
    unittest.main()
