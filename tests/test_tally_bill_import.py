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

from src.tally_bill_import import ledger_envelope, post_bills, read_bills, response_values, sync_ledgers, tally_envelope


class BillImportTests(unittest.TestCase):
    def create_workbook(self, rows: list[tuple[object, ...]]) -> Path:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        path = Path(temporary_directory.name) / "bills.xlsx"
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(("Date", "Particulars", "Debit", "Credit"))
        for row in rows:
            worksheet.append(row)
        workbook.save(path)
        return path

    def test_reads_paired_debit_credit_rows(self) -> None:
        path = self.create_workbook(
            [
                (date(2026, 1, 7), "Split AC", 127600, None),
                (None, "To Akta Enterprises", None, 127600),
                (None, "Total", None, None),
            ]
        )
        bills = read_bills(path)
        self.assertEqual(len(bills), 1)
        self.assertEqual(bills[0].date, "20260107")
        self.assertEqual(bills[0].vendor_ledger, "Akta Enterprises")
        self.assertEqual(bills[0].amount, Decimal("127600"))

    def test_rejects_unbalanced_pair(self) -> None:
        path = self.create_workbook(
            [
                ("2026-01-07", "Split AC", 100, None),
                (None, "To Vendor", None, 99),
            ]
        )
        with self.assertRaisesRegex(ValueError, "do not match"):
            read_bills(path)

    def test_xml_contains_balanced_journal_entries(self) -> None:
        path = self.create_workbook(
            [
                ("2026-01-07", "Split & AC", 100, None),
                (None, "To Vendor <One>", None, 100),
            ]
        )
        bill = read_bills(path)[0]
        root = ET.fromstring(tally_envelope("Demo", [bill]))
        self.assertEqual(root.findtext("./HEADER/TALLYREQUEST"), "Import")
        self.assertEqual(root.findtext("./HEADER/TYPE"), "Data")
        self.assertEqual(root.findtext("./HEADER/ID"), "Vouchers")
        self.assertIsNotNone(root.find("./BODY/DESC"))
        self.assertIsNotNone(root.find("./BODY/DATA/TALLYMESSAGE/VOUCHER"))
        self.assertIsNone(root.find("./BODY/IMPORTDATA"))
        self.assertEqual(root.findtext(".//SVCURRENTCOMPANY"), "Demo")
        self.assertEqual(root.findtext(".//VOUCHERTYPENAME"), "Journal")
        self.assertEqual(
            root.find(".//VOUCHER").attrib["OBJVIEW"], "Accounting Voucher View"
        )
        amounts = [node.text for node in root.findall(".//AMOUNT")]
        self.assertEqual(amounts, ["-100.00", "100.00"])
        self.assertEqual(root.findtext(".//LEDGERNAME"), "Split & AC")

    def test_parses_tally_response_counts(self) -> None:
        created, errors, line_error = response_values(
            b"<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>"
        )
        self.assertEqual((created, errors, line_error), (1, 0, None))

    def test_confirmed_post_is_not_sent_twice(self) -> None:
        path = self.create_workbook(
            [
                ("2026-01-07", "Split AC", 100, None),
                (None, "To Vendor", None, 100),
            ]
        )
        bill = read_bills(path)[0]
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            response = BytesIO(b"<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>")
            with patch("src.tally_bill_import.urlopen", return_value=response) as send:
                self.assertEqual(post_bills([bill], "Demo", "127.0.0.1", 9000, state_path), 0)
                self.assertEqual(post_bills([bill], "Demo", "127.0.0.1", 9000, state_path), 0)
                self.assertEqual(send.call_count, 1)

    def test_unreadable_response_stays_unconfirmed(self) -> None:
        path = self.create_workbook(
            [
                ("2026-01-07", "Split AC", 100, None),
                (None, "To Vendor", None, 100),
            ]
        )
        bill = read_bills(path)[0]
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            response = BytesIO(b"not XML")
            with patch("src.tally_bill_import.urlopen", return_value=response) as send:
                self.assertEqual(post_bills([bill], "Demo", "127.0.0.1", 9000, state_path), 1)
                self.assertEqual(post_bills([bill], "Demo", "127.0.0.1", 9000, state_path), 1)
                self.assertEqual(send.call_count, 1)

    def test_unrecognized_response_includes_body_in_diagnostic(self) -> None:
        path = self.create_workbook(
            [
                ("2026-01-07", "Split AC", 100, None),
                (None, "To Vendor", None, 100),
            ]
        )
        bill = read_bills(path)[0]
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            response_body = b"<RESPONSE><STATUS>1</STATUS></RESPONSE>"
            response = BytesIO(response_body)
            output = StringIO()
            with patch("src.tally_bill_import.urlopen", return_value=response):
                with redirect_stdout(output):
                    failures = post_bills(
                        [bill], "Demo", "127.0.0.1", 9000, state_path
                    )
            self.assertEqual(failures, 1)
            self.assertIn(response_body.decode(), output.getvalue())

    def test_parses_tally_exceptions_as_errors(self) -> None:
        created, errors, line_error = response_values(
            b"<RESPONSE><CREATED>0</CREATED><ERRORS>0</ERRORS><EXCEPTIONS>1</EXCEPTIONS><LINEERROR>Ledger does not exist</LINEERROR></RESPONSE>"
        )
        self.assertEqual((created, errors, line_error), (0, 1, "Ledger does not exist"))

    def test_ledger_envelope_creates_masters(self) -> None:
        path = self.create_workbook(
            [
                ("2026-01-07", "Split AC", 100, None),
                (None, "To Vendor One", None, 100),
            ]
        )
        bills = read_bills(path)
        root = ET.fromstring(ledger_envelope("Demo", bills))
        self.assertEqual(root.findtext("./HEADER/ID"), "All Masters")
        names = [n.text for n in root.findall(".//LEDGER/NAME")]
        self.assertIn("Split AC", names)
        self.assertIn("Vendor One", names)

    def test_groups_file_assigns_debit_groups(self) -> None:
        path = self.create_workbook(
            [
                ("2026-01-07", "Split AC", 100, None),
                (None, "To Vendor One", None, 100),
            ]
        )
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        grp_path = Path(temp_dir.name) / "cheques.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(("Cheque No", "Group"))
        ws.append((1001, "Fixed Assets"))
        wb.save(grp_path)

        bills = read_bills(path, grp_path)
        self.assertEqual(bills[0].debit_group, "Fixed Assets")
        self.assertEqual(bills[0].debit_ledger, "Split AC (Fixed Assets)")

        root = ET.fromstring(ledger_envelope("Demo", bills))
        parent = root.find(".//LEDGER[NAME='Split AC (Fixed Assets)']/PARENT")
        self.assertIsNotNone(parent)
        self.assertEqual(parent.text, "Fixed Assets")

    def test_multi_sheet_month_tabs(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / "multi_bills.xlsx"
        wb = Workbook()
        # Sheet 1: Jan-2026
        ws1 = wb.active
        ws1.title = "Jan-2026"
        ws1.append(("Date", "Particulars", "Debit", "Credit"))
        ws1.append(("2026-01-10", "Split AC", 50000, None))
        ws1.append((None, "To Vendor Jan", None, 50000))

        # Sheet 2: Feb-2026
        ws2 = wb.create_sheet(title="Feb-2026")
        ws2.append(("Date", "Particulars", "Debit", "Credit"))
        ws2.append(("2026-02-15", "Office Chairs", 30000, None))
        ws2.append((None, "To Vendor Feb", None, 30000))

        wb.save(path)

        # 1. Read all sheets by default
        all_bills = read_bills(path)
        self.assertEqual(len(all_bills), 2)
        self.assertEqual(all_bills[0].sheet_name, "Jan-2026")
        self.assertEqual(all_bills[0].vendor_ledger, "Vendor Jan")
        self.assertEqual(all_bills[1].sheet_name, "Feb-2026")
        self.assertEqual(all_bills[1].vendor_ledger, "Vendor Feb")

        # 2. Filter to specific sheet
        feb_bills = read_bills(path, sheet_name="Feb-2026")
        self.assertEqual(len(feb_bills), 1)
        self.assertEqual(feb_bills[0].sheet_name, "Feb-2026")
        self.assertEqual(feb_bills[0].amount, Decimal("30000"))

        # 3. Invalid sheet raises ValueError
        with self.assertRaisesRegex(ValueError, "not found"):
            read_bills(path, sheet_name="Mar-2026")


if __name__ == "__main__":
    unittest.main()

