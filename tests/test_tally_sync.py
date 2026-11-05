from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from openpyxl import Workbook, load_workbook

# Ensure root workspace directory is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.tally_sync import run_sync
from src.Payment_Entry import generate_payment_entries


class TallySyncTests(unittest.TestCase):
    def setUp(self):
        self._temp_state_dir = tempfile.TemporaryDirectory()
        self._patch_state = patch(
            "src.tally_sync.resolve_state_path",
            side_effect=lambda name: Path(self._temp_state_dir.name) / name,
        )
        self._patch_state.start()

    def tearDown(self):
        self._patch_state.stop()
        self._temp_state_dir.cleanup()

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.generate_payment_entries")
    @patch("src.tally_sync.read_bills")
    @patch("src.tally_sync.read_payments")
    def test_dry_run_executes_without_tally_calls(
        self, mock_read_pay, mock_read_bills, mock_gen, mock_conn
    ):
        mock_gen.return_value = Path("data/input/Payment_Entry.xlsx")
        mock_read_bills.return_value = []
        mock_read_pay.return_value = []

        code = run_sync(
            company="Demo",
            bills_file="data/input/Bill_Entry.xlsx",
            cheques_file="data/input/Cheque_Issue_with_Groups.xlsx",
            dry_run=True,
        )
        self.assertEqual(code, 0)
        self.assertEqual(mock_conn.call_count, 0)
        self.assertEqual(mock_gen.call_count, 1)

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.generate_payment_entries")
    @patch("src.tally_sync.read_bills")
    @patch("src.tally_sync.read_payments")
    def test_dry_run_passes_sheet_filter(
        self, mock_read_pay, mock_read_bills, mock_gen, mock_conn
    ):
        mock_gen.return_value = Path("data/input/Payment_Entry.xlsx")
        mock_read_bills.return_value = []
        mock_read_pay.return_value = []

        code = run_sync(
            company="Demo",
            dry_run=True,
            sheet_name="Jan-2026",
        )
        self.assertEqual(code, 0)
        self.assertEqual(mock_gen.call_args.kwargs.get("sheet_name"), "Jan-2026")
        self.assertEqual(mock_read_bills.call_args.kwargs.get("sheet_name"), "Jan-2026")
        self.assertEqual(mock_read_pay.call_args.kwargs.get("sheet_name"), "Jan-2026")

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.delete_all_vouchers")
    @patch("src.tally_sync.delete_payment_vouchers")
    def test_delete_vouchers_stops_early(self, mock_del_pay, mock_del_bills, mock_conn):
        code = run_sync(
            company="Demo",
            delete_vouchers=True,
        )
        self.assertEqual(code, 0)
        self.assertEqual(mock_del_bills.call_count, 1)
        self.assertEqual(mock_del_pay.call_count, 1)

    def test_payment_entry_multi_sheet_generation(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        b_path = Path(temp_dir.name) / "bills.xlsx"
        c_path = Path(temp_dir.name) / "cheques.xlsx"
        out_path = Path(temp_dir.name) / "payment_out.xlsx"

        # Create multi-tab bills
        wb_b = Workbook()
        ws_b1 = wb_b.active
        ws_b1.title = "Jan-2026"
        ws_b1.append(("Date", "Particulars", "Debit", "Credit"))
        ws_b1.append(("2026-01-05", "Product A", 1000, None))
        ws_b1.append((None, "To Vendor A", None, 1000))

        ws_b2 = wb_b.create_sheet(title="Feb-2026")
        ws_b2.append(("Date", "Particulars", "Debit", "Credit"))
        ws_b2.append(("2026-02-05", "Product B", 2000, None))
        ws_b2.append((None, "To Vendor B", None, 2000))
        wb_b.save(b_path)

        # Create multi-tab cheques
        wb_c = Workbook()
        ws_c1 = wb_c.active
        ws_c1.title = "Jan-2026"
        ws_c1.append(("Date", "Cheque No", "Bank Name", "Amount", "Particulars"))
        ws_c1.append(("2026-01-08", "CHQ01", "SBI", 1000, "Cheque Payment"))

        ws_c2 = wb_c.create_sheet(title="Feb-2026")
        ws_c2.append(("Date", "Cheque No", "Bank Name", "Amount", "Particulars"))
        ws_c2.append(("2026-02-08", "CHQ02", "HDFC Bank", 2000, "Cheque Payment"))
        wb_c.save(c_path)

        # Generate entries for all sheets
        generated = generate_payment_entries(b_path, c_path, out_path)
        self.assertTrue(generated.exists())

        wb_out = load_workbook(generated, read_only=True)
        self.assertEqual(wb_out.sheetnames, ["Jan-2026", "Feb-2026"])
        wb_out.close()

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.close_tally_gracefully")
    @patch("src.tally_sync.launch_tally")
    @patch("src.tally_sync.delete_all_vouchers")
    @patch("src.tally_sync.delete_payment_vouchers")
    def test_owner_rule_tally_already_running_not_closed(
        self, mock_del_pay, mock_del_bills, mock_launch, mock_close, mock_conn
    ):
        mock_conn.return_value = True  # Already running

        code = run_sync(company="Demo", delete_vouchers=True)
        self.assertEqual(code, 0)
        self.assertEqual(mock_launch.call_count, 0)
        self.assertEqual(mock_close.call_count, 0)

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.close_tally_gracefully")
    @patch("src.tally_sync.launch_tally")
    @patch("src.tally_sync.delete_all_vouchers")
    @patch("src.tally_sync.delete_payment_vouchers")
    def test_owner_rule_tally_launched_by_script_is_closed(
        self, mock_del_pay, mock_del_bills, mock_launch, mock_close, mock_conn
    ):
        # 1st call: False (not running), 2nd call: True (after launch)
        mock_conn.side_effect = [False, True, True]
        dummy_proc = MagicMock()
        mock_launch.return_value = dummy_proc

        code = run_sync(company="Demo", delete_vouchers=True, auto_launch=True, auto_close=True)
        self.assertEqual(code, 0)
        self.assertEqual(mock_launch.call_count, 1)
        self.assertEqual(mock_close.call_count, 1)
        mock_close.assert_called_with(dummy_proc)

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.close_tally_gracefully")
    @patch("src.tally_sync.launch_tally")
    @patch("src.tally_sync.delete_all_vouchers")
    @patch("src.tally_sync.delete_payment_vouchers")
    def test_owner_rule_keep_open_preserves_launched_tally(
        self, mock_del_pay, mock_del_bills, mock_launch, mock_close, mock_conn
    ):
        mock_conn.side_effect = [False, True, True]
        dummy_proc = MagicMock()
        mock_launch.return_value = dummy_proc

        # auto_close=False should prevent closing
        code = run_sync(company="Demo", delete_vouchers=True, auto_launch=True, auto_close=False)
        self.assertEqual(code, 0)
        self.assertEqual(mock_launch.call_count, 1)
        self.assertEqual(mock_close.call_count, 0)

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.launch_tally")
    def test_owner_rule_no_auto_launch_fails_if_closed(self, mock_launch, mock_conn):
        mock_conn.return_value = False  # Not running

        code = run_sync(company="Demo", auto_launch=False)
        self.assertEqual(code, 1)
        self.assertEqual(mock_launch.call_count, 0)

    def test_partial_workflow_bill_without_cheque(self) -> None:
        """Verify that when 2 bills exist but only 1 cheque is issued, only 1 payment entry is generated."""
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        b_path = Path(temp_dir.name) / "bills.xlsx"
        c_path = Path(temp_dir.name) / "cheques.xlsx"
        out_path = Path(temp_dir.name) / "payment_out.xlsx"

        # Create 2 bills
        wb_b = Workbook()
        ws_b = wb_b.active
        ws_b.title = "Jan-2026"
        ws_b.append(("Date", "Particulars", "Debit", "Credit"))
        ws_b.append(("2026-01-05", "Product A", 1000, None))
        ws_b.append((None, "To Vendor A", None, 1000))
        ws_b.append(("2026-01-07", "Product B", 2500, None))
        ws_b.append((None, "To Vendor B", None, 2500))
        wb_b.save(b_path)

        # Only 1 cheque issued (Vendor A paid, Vendor B unpaid)
        wb_c = Workbook()
        ws_c = wb_c.active
        ws_c.title = "Jan-2026"
        ws_c.append(("Date", "Cheque No", "Bank Name", "Amount", "Particulars"))
        ws_c.append(("2026-01-08", "CHQ01", "SBI", 1000, "Cheque Payment"))
        wb_c.save(c_path)

        # Step 1: Generate payments
        generated = generate_payment_entries(b_path, c_path, out_path)
        wb_out = load_workbook(generated, read_only=True)
        ws_out = wb_out["Jan-2026"]
        rows = list(ws_out.iter_rows(values_only=True))
        wb_out.close()

        # Header + Vendor A Dr + Bank Cr + Total = 4 rows
        # Vendor B must NOT appear in payments!
        vendors_in_pay = [r[1] for r in rows if r[1] and str(r[1]).startswith("Vendor")]
        self.assertIn("Vendor A", vendors_in_pay)
        self.assertNotIn("Vendor B", vendors_in_pay)
        self.assertEqual(len(vendors_in_pay), 1)

        # Step 2: Now later issue cheque for Vendor B
        wb_c2 = load_workbook(c_path)
        ws_c2 = wb_c2["Jan-2026"]
        ws_c2.append(("2026-01-10", "CHQ02", "HDFC Bank", 2500, "Cheque Payment"))
        wb_c2.save(c_path)
        wb_c2.close()

        # Step 3: Regenerate payments - now both vendors paid!
        generate_payment_entries(b_path, c_path, out_path)
        wb_out2 = load_workbook(out_path, read_only=True)
        ws_out2 = wb_out2["Jan-2026"]
        rows2 = list(ws_out2.iter_rows(values_only=True))
        wb_out2.close()

        vendors_in_pay2 = [r[1] for r in rows2 if r[1] and str(r[1]).startswith("Vendor")]
        self.assertIn("Vendor A", vendors_in_pay2)
        self.assertIn("Vendor B", vendors_in_pay2)
        self.assertEqual(len(vendors_in_pay2), 2)

    @patch("src.tally_bill_import.urlopen")
    def test_bill_retains_identity_when_group_added_later(self, mock_url):
        from decimal import Decimal
        from src.tally_bill_import import Bill, post_bills

        mock_resp = MagicMock()
        mock_resp.read.return_value = b"<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>"
        mock_url.return_value.__enter__.return_value = mock_resp

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        state_file = Path(temp_dir.name) / "test_state.json"

        # Phase 1: Bill posted without group (ref: REF1)
        bill_p1 = Bill(
            date="20260302",
            debit_ledger="Air Cooler Personal 30L",
            vendor_ledger="Carrier Midea India Pvt Ltd",
            amount=Decimal("223700.00"),
            row_start=2,
            row_end=3,
            reference="REF1",
            sheet_name="Mar-2026",
            raw_item_name="Air Cooler Personal 30L",
        )
        post_bills([bill_p1], "Demo", "127.0.0.1", 9000, state_file)
        self.assertEqual(mock_url.call_count, 1)

        # Phase 2: Later group 'Fixed Assets' is added, changing debit_ledger and reference
        bill_p2 = Bill(
            date="20260302",
            debit_ledger="Air Cooler Personal 30L (Fixed Assets)",
            vendor_ledger="Carrier Midea India Pvt Ltd",
            amount=Decimal("223700.00"),
            row_start=2,
            row_end=3,
            reference="REF2_DIFFERENT",
            sheet_name="Mar-2026",
            raw_item_name="Air Cooler Personal 30L",
        )
        # Must detect semantic row match and skip!
        post_bills([bill_p2], "Demo", "127.0.0.1", 9000, state_file)
        # Call count must STILL be 1 (never posted twice!)
        self.assertEqual(mock_url.call_count, 1)

    @patch("src.tally_sync.check_connection")
    @patch("src.tally_sync.fetch_all_vouchers")
    def test_status_only_prints_summary(self, mock_fetch, mock_conn):
        mock_conn.return_value = True
        mock_fetch.return_value = [
            ("20260105", "Journal", "1"),
            ("20260108", "Payment", "1"),
        ]
        code = run_sync(company="Demo", status_only=True)
        self.assertEqual(code, 0)
        self.assertEqual(mock_fetch.call_count, 1)


if __name__ == "__main__":
    unittest.main()

