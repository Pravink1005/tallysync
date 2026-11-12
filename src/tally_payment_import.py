"""Preview and import balanced payment entries from Payment_Entry.xlsx into Tally Prime."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import socket
from pathlib import Path
import sys
from urllib.error import URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from openpyxl import load_workbook


@dataclass(frozen=True)
class ChequeDetail:
    date: str
    cheque_date: str
    cheque_no: str
    bank_name: str
    branch: str
    authorised_person: str
    amount: Decimal


@dataclass(frozen=True)
class Payment:
    date: str
    vendor_ledger: str
    bank_ledger: str
    amount: Decimal
    row_start: int
    row_end: int
    reference: str
    cheque_no: str | None = None
    cheque_date: str | None = None
    branch: str | None = None
    authorised_person: str | None = None
    sheet_name: str = ""


def parse_date(value: object, row_number: int) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y%m%d")
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    text = str(value).strip()
    for date_format in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, date_format).strftime("%Y%m%d")
        except ValueError:
            pass
    raise ValueError(f"Row {row_number}: unsupported or missing payment date {value!r}")


def parse_amount(value: object, row_number: int) -> Decimal:
    try:
        amount = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"Row {row_number}: invalid amount {value!r}") from None
    if not amount.is_finite() or amount <= 0:
        raise ValueError(f"Row {row_number}: amount must be a positive number")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError(f"Row {row_number}: amount cannot have more than 2 decimal places")
    return amount


def _parse_payment_sheet(
    sheet,
    sheet_name: str,
    cheque_details: list[ChequeDetail],
) -> list[Payment]:
    headings = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    column_indices = {
        str(heading).strip().casefold(): index
        for index, heading in enumerate(headings)
        if heading is not None
    }
    for name in ("date", "particulars", "debit", "credit"):
        if name not in column_indices:
            raise ValueError(f"Sheet '{sheet_name}': Missing required heading {name!r}")

    rows = [
        (row_number, row)
        for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2)
        if any(cell is not None and str(cell).strip() != "" for cell in row)
    ]

    payments: list[Payment] = []
    index = 0
    payment_index = 0
    while index < len(rows):
        debit_row_number, debit_row = rows[index]
        vendor_raw = debit_row[column_indices["particulars"]]
        if vendor_raw is not None and str(vendor_raw).strip().casefold() == "total":
            index += 1
            continue

        if index + 1 >= len(rows):
            raise ValueError(
                f"Sheet '{sheet_name}' Row {debit_row_number}: expected paired credit row for vendor {vendor_raw!r}"
            )

        credit_row_number, credit_row = rows[index + 1]
        bank_raw = credit_row[column_indices["particulars"]]

        debit_date = parse_date(debit_row[column_indices["date"]], debit_row_number)
        if not vendor_raw:
            raise ValueError(f"Sheet '{sheet_name}' Row {debit_row_number}: missing vendor particulars")
        if not bank_raw:
            raise ValueError(f"Sheet '{sheet_name}' Row {credit_row_number}: missing bank particulars")

        vendor = str(vendor_raw).strip()
        bank = str(bank_raw).strip()
        for prefix in ("To ", "to ", "By ", "by "):
            if vendor.startswith(prefix):
                vendor = vendor[len(prefix):].strip()
            if bank.startswith(prefix):
                bank = bank[len(prefix):].strip()

        debit_amount = parse_amount(debit_row[column_indices["debit"]], debit_row_number)
        credit_amount = parse_amount(credit_row[column_indices["credit"]], credit_row_number)

        if debit_amount != credit_amount:
            raise ValueError(
                f"Sheet '{sheet_name}' Rows {debit_row_number}-{credit_row_number}: debit {debit_amount} "
                f"and credit {credit_amount} do not match"
            )

        chq_detail = cheque_details[payment_index] if payment_index < len(cheque_details) else None
        chq_no = chq_detail.cheque_no if chq_detail else None
        chq_date = chq_detail.cheque_date if chq_detail else None
        branch = chq_detail.branch if chq_detail else None
        auth_person = chq_detail.authorised_person if chq_detail else None

        payload = (
            f"{sheet_name}|{debit_date}|{vendor}|{bank}|{format(debit_amount, '.2f')}|{chq_no or ''}"
        ).encode("utf-8")
        reference = hashlib.sha256(payload).hexdigest()[:16]

        payments.append(
            Payment(
                date=debit_date,
                vendor_ledger=vendor,
                bank_ledger=bank,
                amount=debit_amount,
                row_start=debit_row_number,
                row_end=credit_row_number,
                reference=reference,
                cheque_no=chq_no,
                cheque_date=chq_date,
                branch=branch,
                authorised_person=auth_person,
                sheet_name=sheet_name,
            )
        )
        payment_index += 1
        index += 2

    return payments


def read_cheque_details(path: Path) -> dict[str, list[ChequeDetail]]:
    if not path.exists():
        return {}
    workbook = load_workbook(path, read_only=True, data_only=True)
    details_by_sheet: dict[str, list[ChequeDetail]] = {}
    try:
        for s_name in workbook.sheetnames:
            sheet = workbook[s_name]
            headings = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
            cols = {
                str(v).strip().casefold(): idx
                for idx, v in enumerate(headings)
                if v is not None
            }
            details: list[ChequeDetail] = []
            for row_idx, row_vals in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
                if not any(v is not None and str(v).strip() for v in row_vals):
                    continue
                part = str(row_vals[cols.get("particulars", 0)] or "").strip().casefold() if "particulars" in cols else ""
                if part == "total":
                    continue
                amt_val = row_vals[cols.get("amount", -1)] if "amount" in cols else None
                chq_no_val = row_vals[cols.get("cheque no", -1)] if "cheque no" in cols else None
                if amt_val is None and chq_no_val is None:
                    continue

                dt_val = row_vals[cols.get("date", 0)] if "date" in cols else None
                c_dt_val = row_vals[cols.get("cheque date", 0)] if "cheque date" in cols else None
                bank_val = row_vals[cols.get("bank name", 0)] if "bank name" in cols else ""
                branch_val = row_vals[cols.get("branch", 0)] if "branch" in cols else ""
                auth_val = row_vals[cols.get("authorised person", 0)] if "authorised person" in cols else ""

                try:
                    parsed_dt = parse_date(dt_val, row_idx) if dt_val else ""
                except ValueError:
                    parsed_dt = ""
                try:
                    parsed_c_dt = parse_date(c_dt_val, row_idx) if c_dt_val else parsed_dt
                except ValueError:
                    parsed_c_dt = parsed_dt

                amt = parse_amount(amt_val, row_idx) if amt_val else Decimal("0")
                details.append(
                    ChequeDetail(
                        date=parsed_dt,
                        cheque_date=parsed_c_dt,
                        cheque_no=str(chq_no_val or "").strip(),
                        bank_name=str(bank_val or "").strip(),
                        branch=str(branch_val or "").strip(),
                        authorised_person=str(auth_val or "").strip(),
                        amount=amt,
                    )
                )
            details_by_sheet[s_name] = details
        return details_by_sheet
    finally:
        workbook.close()


def read_payments(
    path: Path,
    cheques_path: Path | None = None,
    sheet_name: str | None = None,
) -> list[Payment]:
    cheque_details_by_sheet: dict[str, list[ChequeDetail]] = {}
    if cheques_path and cheques_path.exists():
        cheque_details_by_sheet = read_cheque_details(cheques_path)

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet_name:
            if sheet_name in workbook.sheetnames:
                target_sheets = [sheet_name]
            elif len(workbook.sheetnames) == 1:
                target_sheets = [workbook.sheetnames[0]]
            else:
                raise ValueError(f"Sheet '{sheet_name}' not found in {path.name}. Available: {workbook.sheetnames}")
        else:
            target_sheets = workbook.sheetnames

        all_payments: list[Payment] = []
        for s_name in target_sheets:
            sheet = workbook[s_name]
            if s_name in cheque_details_by_sheet:
                chq_list = cheque_details_by_sheet[s_name]
            elif len(cheque_details_by_sheet) == 1:
                chq_list = next(iter(cheque_details_by_sheet.values()))
            else:
                chq_list = []
            all_payments.extend(_parse_payment_sheet(sheet, s_name, chq_list))

        if not all_payments:
            raise ValueError(f"No payment entries were found in {path.name}")
        return all_payments
    finally:
        workbook.close()


def payment_envelope(company: str, payments: list[Payment]) -> bytes:
    envelope = ET.Element("ENVELOPE")
    header = ET.SubElement(envelope, "HEADER")
    ET.SubElement(header, "VERSION").text = "1"
    ET.SubElement(header, "TALLYREQUEST").text = "Import"
    ET.SubElement(header, "TYPE").text = "Data"
    ET.SubElement(header, "ID").text = "Vouchers"
    body = ET.SubElement(envelope, "BODY")
    description = ET.SubElement(body, "DESC")
    static_variables = ET.SubElement(description, "STATICVARIABLES")
    ET.SubElement(static_variables, "SVCURRENTCOMPANY").text = company
    request_data = ET.SubElement(body, "DATA")

    for idx, pmt in enumerate(payments, start=1):
        message = ET.SubElement(request_data, "TALLYMESSAGE")
        voucher = ET.SubElement(
            message,
            "VOUCHER",
            {
                "VCHTYPE": "Payment",
                "ACTION": "Create",
                "OBJVIEW": "Accounting Voucher View",
            },
        )
        ET.SubElement(voucher, "DATE").text = pmt.date
        ET.SubElement(voucher, "VOUCHERTYPENAME").text = "Payment"
        ET.SubElement(voucher, "PERSISTEDVIEW").text = "Accounting Voucher View"
        ET.SubElement(voucher, "ISINVOICE").text = "No"
        vch_num = f"PAY-{pmt.cheque_no}" if pmt.cheque_no else f"PAY-{idx:04d}"
        ET.SubElement(voucher, "VOUCHERNUMBER").text = vch_num
        if pmt.cheque_no:
            ET.SubElement(voucher, "REFERENCE").text = pmt.cheque_no

        narration_parts = [f"Payment to {pmt.vendor_ledger}"]
        if pmt.cheque_no:
            narration_parts.append(f"via Cheque No: {pmt.cheque_no}")
        if pmt.cheque_date:
            try:
                formatted_chq_dt = datetime.strptime(pmt.cheque_date, "%Y%m%d").strftime("%d-%b-%Y")
                narration_parts.append(f"dated {formatted_chq_dt}")
            except ValueError:
                narration_parts.append(f"dated {pmt.cheque_date}")
        narration_parts.append(f"drawn on {pmt.bank_ledger}")
        if pmt.branch:
            narration_parts.append(f"({pmt.branch})")
        if pmt.authorised_person:
            narration_parts.append(f"[Auth: {pmt.authorised_person}]")
        narration_parts.append(f"[ref: {pmt.reference}]")
        ET.SubElement(voucher, "NARRATION").text = " ".join(narration_parts)

        # Debit: Vendor (Decreases Sundry Creditors liability)
        add_ledger_entry(voucher, pmt.vendor_ledger, "Yes", -pmt.amount)

        # Credit: Bank Account
        bank_entry = add_ledger_entry(voucher, pmt.bank_ledger, "No", pmt.amount)
        if pmt.cheque_no:
            bank_alloc = ET.SubElement(bank_entry, "BANKALLOCATIONS.LIST")
            ET.SubElement(bank_alloc, "DATE").text = pmt.date
            ET.SubElement(bank_alloc, "INSTRUMENTDATE").text = pmt.cheque_date or pmt.date
            ET.SubElement(bank_alloc, "INSTRUMENTNUMBER").text = pmt.cheque_no
            ET.SubElement(bank_alloc, "TRANSACTIONTYPE").text = "Cheque"
            ET.SubElement(bank_alloc, "PAYMENTMODE").text = "Transacted"
            ET.SubElement(bank_alloc, "AMOUNT").text = format(pmt.amount, ".2f")
            ET.SubElement(bank_alloc, "BANKNAME").text = pmt.bank_ledger

    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True)


def add_ledger_entry(voucher: ET.Element, ledger: str, debit: str, amount: Decimal) -> ET.Element:
    entry = ET.SubElement(voucher, "ALLLEDGERENTRIES.LIST")
    ET.SubElement(entry, "LEDGERNAME").text = ledger
    ET.SubElement(entry, "ISDEEMEDPOSITIVE").text = debit
    ET.SubElement(entry, "AMOUNT").text = format(amount, ".2f")
    return entry


def payment_master_envelope(company: str, payments: list[Payment]) -> bytes:
    envelope = ET.Element("ENVELOPE")
    header = ET.SubElement(envelope, "HEADER")
    ET.SubElement(header, "VERSION").text = "1"
    ET.SubElement(header, "TALLYREQUEST").text = "Import"
    ET.SubElement(header, "TYPE").text = "Data"
    ET.SubElement(header, "ID").text = "All Masters"
    body = ET.SubElement(envelope, "BODY")
    description = ET.SubElement(body, "DESC")
    static_variables = ET.SubElement(description, "STATICVARIABLES")
    ET.SubElement(static_variables, "SVCURRENTCOMPANY").text = company
    request_data = ET.SubElement(body, "DATA")

    bank_ledgers = sorted(set(p.bank_ledger for p in payments))
    vendor_ledgers = sorted(set(p.vendor_ledger for p in payments))

    for bank in bank_ledgers:
        message = ET.SubElement(request_data, "TALLYMESSAGE")
        ledger = ET.SubElement(message, "LEDGER", {"NAME": bank, "ACTION": "Create"})
        ET.SubElement(ledger, "NAME").text = bank
        ET.SubElement(ledger, "PARENT").text = "Bank Accounts"
        ET.SubElement(ledger, "ISBILLWISEON").text = "No"

    for vendor in vendor_ledgers:
        message = ET.SubElement(request_data, "TALLYMESSAGE")
        ledger = ET.SubElement(message, "LEDGER", {"NAME": vendor, "ACTION": "Create"})
        ET.SubElement(ledger, "NAME").text = vendor
        ET.SubElement(ledger, "PARENT").text = "Sundry Creditors"

    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True)


def sync_payment_masters(company: str, payments: list[Payment], host: str, port: int) -> int:
    url = f"http://{host}:{port}"
    request = Request(
        url,
        data=payment_master_envelope(company, payments),
        headers={"Content-Type": "application/xml; charset=utf-8"},
        method="POST",
    )
    with urlopen(request, timeout=15) as response:
        response_body = response.read()
    created, errors, line_error = response_values(response_body)
    if errors and errors > 0:
        raise ValueError(f"Failed to sync payment masters to Tally: {line_error or 'unknown error'}")
    return created or 0


def fetch_all_vouchers(company: str, host: str, port: int) -> list[tuple[str, str, str]]:
    fetch_xml = (
        f'<ENVELOPE>'
        f'<HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>AllVouchers</ID></HEADER>'
        f'<BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT><SVCURRENTCOMPANY>{company}</SVCURRENTCOMPANY>'
        f'<SVFROMDATE TYPE="Date">20200101</SVFROMDATE><SVTODATE TYPE="Date">20351231</SVTODATE></STATICVARIABLES>'
        f'<TDL><TDLMESSAGE><COLLECTION NAME="AllVouchers"><TYPE>Voucher</TYPE>'
        f'<METHOD>Date</METHOD><METHOD>VoucherTypeName</METHOD><METHOD>VoucherNumber</METHOD>'
        f'</COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>'
    ).encode("utf-8")

    req = Request(f"http://{host}:{port}", data=fetch_xml, headers={"Content-Type": "application/xml"}, method="POST")
    with urlopen(req, timeout=15) as res:
        root = ET.fromstring(res.read())

    vouchers = []
    for v in root.findall(".//VOUCHER"):
        num = v.findtext("VOUCHERNUMBER")
        dt = v.findtext("DATE")
        typ = v.findtext("VOUCHERTYPENAME")
        if num and dt and typ:
            vouchers.append((dt, typ, num))
    return vouchers


def delete_payment_vouchers(company: str, host: str, port: int) -> int:
    all_vouchers = fetch_all_vouchers(company, host, port)
    payment_vouchers = [v for v in all_vouchers if v[1] == "Payment"]
    if not payment_vouchers:
        print(f"No Payment vouchers found in Tally company '{company}'.")
        return 0

    envelope = ET.Element("ENVELOPE")
    header = ET.SubElement(envelope, "HEADER")
    ET.SubElement(header, "VERSION").text = "1"
    ET.SubElement(header, "TALLYREQUEST").text = "Import"
    ET.SubElement(header, "TYPE").text = "Data"
    ET.SubElement(header, "ID").text = "Vouchers"
    body = ET.SubElement(envelope, "BODY")
    desc = ET.SubElement(body, "DESC")
    static_vars = ET.SubElement(desc, "STATICVARIABLES")
    ET.SubElement(static_vars, "SVCURRENTCOMPANY").text = company
    data = ET.SubElement(body, "DATA")

    for vch_date, vch_type, vch_no in payment_vouchers:
        msg = ET.SubElement(data, "TALLYMESSAGE")
        ET.SubElement(
            msg,
            "VOUCHER",
            {
                "DATE": vch_date,
                "TAGNAME": "Voucher Number",
                "TAGVALUE": vch_no,
                "VCHTYPE": vch_type,
                "ACTION": "Delete",
            },
        )

    xml_bytes = ET.tostring(envelope, encoding="utf-8", xml_declaration=True)
    req = Request(f"http://{host}:{port}", data=xml_bytes, headers={"Content-Type": "application/xml"}, method="POST")
    with urlopen(req, timeout=30) as res:
        res_body = res.read()
    root = ET.fromstring(res_body)
    deleted_text = root.findtext(".//DELETED")
    deleted_count = int(deleted_text) if deleted_text and deleted_text.isdigit() else 0
    errors_text = root.findtext(".//ERRORS")
    exceptions_text = root.findtext(".//EXCEPTIONS")
    line_error = root.findtext(".//LINEERROR")
    total_errors = (int(errors_text) if errors_text and errors_text.isdigit() else 0) + (int(exceptions_text) if exceptions_text and exceptions_text.isdigit() else 0)
    if deleted_count == 0 or total_errors > 0:
        print(f"Failed to delete Payment vouchers from Tally company '{company}': {line_error or '0 vouchers deleted'}")
        return 0
    print(f"Successfully deleted {deleted_count} Payment voucher(s) from Tally company '{company}'.")
    return deleted_count


def response_values(response_body: bytes) -> tuple[int | None, int | None, str | None]:
    root = ET.fromstring(response_body)
    created = root.findtext(".//CREATED")
    errors = root.findtext(".//ERRORS")
    exceptions = root.findtext(".//EXCEPTIONS")
    line_error = root.findtext(".//LINEERROR")
    error_count = int(errors) if errors and errors.isdigit() else 0
    exception_count = int(exceptions) if exceptions and exceptions.isdigit() else 0
    total_errors = error_count + exception_count
    return (
        int(created) if created and created.isdigit() else None,
        total_errors if total_errors > 0 else (0 if errors else None),
        line_error,
    )


def post_payments(company: str, payments: list[Payment], host: str, port: int) -> tuple[int, int, str | None]:
    url = f"http://{host}:{port}"
    request = Request(
        url,
        data=payment_envelope(company, payments),
        headers={"Content-Type": "application/xml; charset=utf-8"},
        method="POST",
    )
    with urlopen(request, timeout=30) as response:
        response_body = response.read()
    created, errors, line_error = response_values(response_body)
    return created or 0, errors or 0, line_error


def load_state(path: Path) -> dict[str, dict[str, object]]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def save_state(path: Path, state: dict[str, dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, sort_keys=True)


def check_connection(host: str, port: int, timeout: float = 2.0) -> None:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return
    except (OSError, socket.timeout):
        print(
            f"ERROR: Cannot connect to Tally Prime on {host}:{port}.\n"
            "Please ensure Tally Prime is running and 'ODBC / HTTP Server' is enabled on this port."
        )
        sys.exit(1)


def preview_payments(payments: list[Payment], count: int) -> None:
    print(f"Total payments found: {len(payments)}")
    print(f"Total payment amount: {sum((p.amount for p in payments), Decimal('0')):.2f}")
    unique_banks = sorted(set(p.bank_ledger for p in payments))
    print(f"Banks involved ({len(unique_banks)}): {', '.join(unique_banks)}")
    print("Preview of payments to import:")
    for payment in payments[:count]:
        chq_str = f" [Cheque #{payment.cheque_no}]" if payment.cheque_no else ""
        print(
            f"  {payment.date} | Vendor: {payment.vendor_ledger:<25} | "
            f"Bank: {payment.bank_ledger:<12} | Amount: {payment.amount:>10.2f}{chq_str}"
        )



def resolve_path(path: Path | str, fallback_folders: tuple[str, ...] = ("data/input", "data")) -> Path:
    p = Path(path)
    if p.exists():
        return p
    for folder in fallback_folders:
        candidate = Path(folder) / p.name
        if candidate.exists():
            return candidate
    return p


def resolve_state_path(path: Path | str) -> Path:
    p = Path(path)
    if p.exists():
        return p
    candidate = Path(".state") / p.name
    if candidate.exists() or candidate.parent.exists():
        return candidate
    return p

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--file",
        type=Path,
        default=Path("Payment_Entry.xlsx"),
        help="Path to the payment workbook (default: Payment_Entry.xlsx)",
    )
    parser.add_argument(
        "--cheques-file",
        type=Path,
        default=Path("Cheque_Issue_with_Groups.xlsx"),
        help="Path to the cheque details workbook (default: Cheque_Issue_with_Groups.xlsx)",
    )
    parser.add_argument(
        "--company",
        default="Demo",
        help="Tally company name (default: Demo)",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Tally server host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=9000,
        help="Tally server port (default: 9000)",
    )
    parser.add_argument(
        "--preview-count",
        type=int,
        default=5,
        help="Number of payments to display in preview (default: 5)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse the spreadsheet and exit without contacting Tally Prime",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=Path(".tally_payment_import_state.json"),
        help="State file tracking imported payment references",
    )
    parser.add_argument(
        "--sheet",
        default=None,
        help="Specific worksheet/month tab to import (default: all sheets)",
    )
    parser.add_argument(
        "--delete-vouchers",
        action="store_true",
        help="Delete all Payment vouchers from the specified Tally company and reset state file",
    )
    parser.add_argument(
        "--reimport",
        action="store_true",
        help="Delete existing Payment vouchers from Tally, reset state file, sync masters, and re-import freshly",
    )
    args = parser.parse_args()
    args.file = resolve_path(args.file)
    if args.cheques_file:
        args.cheques_file = resolve_path(args.cheques_file)
    args.state_file = resolve_state_path(args.state_file)

    # Fallback cheques file if default doesn't exist
    cheques_path: Path | None = args.cheques_file
    if cheques_path and not cheques_path.exists():
        fallback = Path("Cheque_Issue.xlsx")
        cheques_path = fallback if fallback.exists() else None

    if args.delete_vouchers or args.reimport:
        check_connection(args.host, args.port)
        delete_payment_vouchers(args.company, args.host, args.port)
        if args.state_file.exists():
            args.state_file.unlink()
            print(f"Reset payment import state file: {args.state_file}")
        if args.delete_vouchers:
            return

    try:
        payments = read_payments(args.file, cheques_path, sheet_name=args.sheet)
    except Exception as exc:
        print(f"Error reading payment spreadsheet: {exc}", file=sys.stderr)
        sys.exit(1)

    preview_payments(payments, args.preview_count)
    if args.dry_run:
        print("Dry run requested; exiting without contacting Tally Prime.")
        return

    check_connection(args.host, args.port)

    # Master ledgers sync
    try:
        created_masters = sync_payment_masters(args.company, payments, args.host, args.port)
        print(f"Synced payment masters: {created_masters} master(s) created/verified in Tally.")
    except Exception as exc:
        print(f"Error syncing payment masters: {exc}", file=sys.stderr)
        sys.exit(1)

    state = load_state(args.state_file)
    pending_payments: list[Payment] = []
    for payment in payments:
        record = state.get(payment.reference)
        if not record or record.get("status") != "confirmed":
            pending_payments.append(payment)

    if not pending_payments:
        print("All payment entries in the workbook have already been imported.")
        return

    print(f"Posting {len(pending_payments)} new payment voucher(s) into Tally Prime ({args.company})...")

    # Mark as pending
    for payment in pending_payments:
        state[payment.reference] = {
            "date": payment.date,
            "vendor": payment.vendor_ledger,
            "bank": payment.bank_ledger,
            "amount": str(payment.amount),
            "cheque_no": payment.cheque_no,
            "status": "pending",
            "imported_at": datetime.now().isoformat(),
        }
    save_state(args.state_file, state)

    try:
        created, errors, line_error = post_payments(
            args.company, pending_payments, args.host, args.port
        )
    except URLError as exc:
        print(f"Failed to communicate with Tally Prime: {exc}", file=sys.stderr)
        for payment in pending_payments:
            state[payment.reference]["status"] = "unconfirmed"
            state[payment.reference]["error"] = str(exc)
        save_state(args.state_file, state)
        sys.exit(1)

    if errors > 0:
        print(f"Tally reported {errors} error(s): {line_error}", file=sys.stderr)
        for payment in pending_payments:
            state[payment.reference]["status"] = "error"
            state[payment.reference]["error"] = line_error
        save_state(args.state_file, state)
        sys.exit(1)

    for payment in pending_payments:
        state[payment.reference]["status"] = "confirmed"
        state[payment.reference]["tally_response"] = {
            "created": created,
            "errors": errors,
        }
    save_state(args.state_file, state)
    print(f"Successfully imported {created} payment voucher(s) into Tally Prime company '{args.company}'.")


if __name__ == "__main__":
    main()

