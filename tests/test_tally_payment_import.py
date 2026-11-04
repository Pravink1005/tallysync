from datetime import date
from decimal import Decimal
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

# Ensure root workspace directory is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openpyxl import Workbook

from src.tally_payment_import import (
    payment_envelope,
    payment_master_envelope,
    post_payments,
    read_payments,
    response_values,
    sync_payment_masters,
)


class PaymentImportTests(unittest.TestCase):
    def create_payment_workbook(self, rows: list[tuple[object, ...]]) -> Path:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        path = Path(temporary_directory.name) / "payments.xlsx"
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(("Date", "Particulars", "Debit", "Credit"))
        for row in rows:
            worksheet.append(row)
        workbook.save(path)
        return path

    def create_cheque_workbook(self, rows: list[tuple[object, ...]]) -> Path:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        path = Path(temporary_directory.name) / "cheques.xlsx"
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(("Date", "Cheque date", "Cheque No", "Bank Name", "Branch", "Authorised person", "Amount", "Group"))
        for row in rows:
            worksheet.append(row)
        workbook.save(path)
        return path

    def test_reads_paired_vendor_bank_rows(self) -> None:
        path = self.create_payment_workbook(
            [
                (date(2026, 1, 10), "Akta Enterprises", 127600, None),
                (None, "TMB", None, 127600),
                (None, "Total", None, None),
            ]
        )
        payments = read_payments(path)
        self.assertEqual(len(payments), 1)
        self.assertEqual(payments[0].date, "20260110")
        self.assertEqual(payments[0].vendor_ledger, "Akta Enterprises")
        self.assertEqual(payments[0].bank_ledger, "TMB")
        self.assertEqual(payments[0].amount, Decimal("127600"))

    def test_rejects_unbalanced_pair(self) -> None:
        path = self.create_payment_workbook(
            [
                ("2026-01-10", "Vendor A", 100, None),
                (None, "Bank B", None, 99),
            ]
        )
        with self.assertRaisesRegex(ValueError, "do not match"):
            read_payments(path)

    def test_merges_cheque_details(self) -> None:
        p_path = self.create_payment_workbook(
            [
                (date(2026, 1, 10), "Vendor A", 50000, None),
                (None, "SBI", None, 50000),
            ]
        )
        c_path = self.create_cheque_workbook(
            [
                ("2026-01-10", "2026-01-08", 100006, "SBI", "Main", "Manager", 50000, "Direct Expenses"),
            ]
        )
        payments = read_payments(p_path, c_path)
        self.assertEqual(len(payments), 1)
        self.assertEqual(payments[0].cheque_no, "100006")
        self.assertEqual(payments[0].cheque_date, "20260108")
        self.assertEqual(payments[0].branch, "Main")
        self.assertEqual(payments[0].authorised_person, "Manager")

    def test_xml_contains_payment_voucher_and_allocations(self) -> None:
        p_path = self.create_payment_workbook(
            [
                ("2026-01-10", "Vendor & Co", 500, None),
                (None, "HDFC Bank", None, 500),
            ]
        )
        payment = read_payments(p_path)[0]
        xml_bytes = payment_envelope("Demo", [payment])
        root = ET.fromstring(xml_bytes)
        self.assertEqual(root.findtext("./HEADER/TALLYREQUEST"), "Import")
        self.assertEqual(root.findtext(".//VOUCHERTYPENAME"), "Payment")
        self.assertEqual(root.find(".//VOUCHER").attrib["OBJVIEW"], "Accounting Voucher View")
        amounts = [node.text for node in root.findall(".//AMOUNT")]
        self.assertEqual(amounts, ["-500.00", "500.00"])

    def test_payment_master_envelope_creates_bank_under_bank_accounts(self) -> None:
        p_path = self.create_payment_workbook(
            [
                ("2026-01-10", "Vendor A", 100, None),
                (None, "Axis Bank", None, 100),
            ]
        )
        payment = read_payments(p_path)[0]
        xml_bytes = payment_master_envelope("Demo", [payment])
        root = ET.fromstring(xml_bytes)
        ledgers = {l.findtext("NAME"): l.findtext("PARENT") for l in root.findall(".//LEDGER")}
        self.assertEqual(ledgers["Axis Bank"], "Bank Accounts")
        self.assertEqual(ledgers["Vendor A"], "Sundry Creditors")

    def test_parses_tally_response_counts(self) -> None:
        created, errors, line_error = response_values(
            b"<RESPONSE><CREATED>5</CREATED><ERRORS>0</ERRORS></RESPONSE>"
        )
        self.assertEqual(created, 5)
        self.assertEqual(errors, 0)
        self.assertIsNone(line_error)

    def test_multi_sheet_payment_tabs(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        p_path = Path(temp_dir.name) / "multi_payments.xlsx"
        wb = Workbook()

        # Sheet 1: Jan-2026
        ws1 = wb.active
        ws1.title = "Jan-2026"
        ws1.append(("Date", "Particulars", "Debit", "Credit"))
        ws1.append(("2026-01-10", "Vendor Jan", 50000, None))
        ws1.append((None, "HDFC Bank", None, 50000))

        # Sheet 2: Feb-2026
        ws2 = wb.create_sheet(title="Feb-2026")
        ws2.append(("Date", "Particulars", "Debit", "Credit"))
        ws2.append(("2026-02-15", "Vendor Feb", 30000, None))
        ws2.append((None, "ICICI Bank", None, 30000))

        wb.save(p_path)

        # 1. Read all sheets by default
        all_payments = read_payments(p_path)
        self.assertEqual(len(all_payments), 2)
        self.assertEqual(all_payments[0].sheet_name, "Jan-2026")
        self.assertEqual(all_payments[0].vendor_ledger, "Vendor Jan")
        self.assertEqual(all_payments[1].sheet_name, "Feb-2026")
        self.assertEqual(all_payments[1].vendor_ledger, "Vendor Feb")

        # 2. Filter to specific sheet
        feb_payments = read_payments(p_path, sheet_name="Feb-2026")
        self.assertEqual(len(feb_payments), 1)
        self.assertEqual(feb_payments[0].sheet_name, "Feb-2026")
        self.assertEqual(feb_payments[0].amount, Decimal("30000"))

        # 3. Invalid sheet raises ValueError
        with self.assertRaisesRegex(ValueError, "not found"):
            read_payments(p_path, sheet_name="InvalidSheet")


if __name__ == "__main__":
    unittest.main()

