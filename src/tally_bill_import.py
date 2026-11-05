"""Preview and import balanced bill entries from Bill_Entry.xlsx into Tally Prime."""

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
class Bill:
    date: str
    debit_ledger: str
    vendor_ledger: str
    amount: Decimal
    row_start: int
    row_end: int
    reference: str
    debit_group: str = "Purchase Accounts"
    sheet_name: str = ""
    raw_item_name: str = ""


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
    raise ValueError(f"Row {row_number}: unsupported or missing bill date {value!r}")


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


TALLY_GROUP_MAP: dict[str, str] = {
    "direct expenses": "Direct Expenses",
    "indirect expenses": "Indirect Expenses",
    "fixed assets": "Fixed Assets",
    "sundry creditors": "Sundry Creditors",
    "sundry debtors": "Sundry Debtors",
    "duties & taxes": "Duties & Taxes",
    "duties and taxes": "Duties & Taxes",
    "loans & advances": "Loans & Advances (Asset)",
    "loans and advances": "Loans & Advances (Asset)",
    "loans & advances (asset)": "Loans & Advances (Asset)",
    "bank charges": "Bank Charges",
}

DEFAULT_ITEM_GROUPS: dict[str, str] = {
    "split ac 2.0 ton": "Fixed Assets",
    "air cooler personal 30l": "Indirect Expenses",
    "solo microwave oven 20l": "Direct Expenses",
    "ceiling fan 1200mm bldc": "Direct Expenses",
    "split ac 1.0 ton": "Fixed Assets",
    "decorative ceiling fan": "Indirect Expenses",
    "convection microwave oven 28l": "Direct Expenses",
    "commercial deep freezer 300l": "Fixed Assets",
    "top load washing machine 6.5kg": "Loans & Advances (Asset)",
    "air cooler desert 70l": "Indirect Expenses",
    "side by side refrigerator 570l": "Fixed Assets",
    "front load washing machine 7kg": "Loans & Advances (Asset)",
    "ro water purifier 8l": "Bank Charges",
    "uv+uf water purifier": "Fixed Assets",
    "tower air cooler": "Direct Expenses",
    "split ac 1.5 ton": "Fixed Assets",
    "smart led tv 43 inch 4k": "Fixed Assets",
    "smart led tv 32 inch hd": "Fixed Assets",
    "window ac 1.5 ton": "Fixed Assets",
    "double door refrigerator 260l": "Fixed Assets",
    "air conditioner": "Fixed Assets",
}


def _parse_bill_sheet(
    worksheet,
    sheet_name: str,
    groups: list[str],
    occurrences: dict[str, int],
) -> list[Bill]:
    headings = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    columns = {
        str(value).strip().casefold(): index
        for index, value in enumerate(headings)
        if value is not None
    }
    required = ("date", "particulars", "debit", "credit")
    missing = [heading for heading in required if heading not in columns]
    if missing:
        raise ValueError(f"Sheet '{sheet_name}': Missing required column(s): {', '.join(missing)}")

    rows: list[tuple[int, tuple[object, ...]]] = []
    for row_number, values in enumerate(
        worksheet.iter_rows(min_row=2, values_only=True), start=2
    ):
        row = tuple(values)
        if not any(value is not None and str(value).strip() for value in row):
            continue
        particular = row[columns["particulars"]]
        debit = row[columns["debit"]]
        credit = row[columns["credit"]]
        if str(particular).strip().casefold() == "total":
            continue
        rows.append((row_number, row))

    bills: list[Bill] = []
    index = 0
    while index < len(rows):
        debit_row_number, debit_row = rows[index]
        debit_date = debit_row[columns["date"]]
        debit_name = debit_row[columns["particulars"]]
        debit_value = debit_row[columns["debit"]]
        credit_value = debit_row[columns["credit"]]
        if debit_date is None or debit_name is None or debit_value is None or credit_value is not None:
            raise ValueError(
                f"Sheet '{sheet_name}' Row {debit_row_number}: expected a dated debit row with no credit amount"
            )
        if index + 1 >= len(rows):
            raise ValueError(f"Sheet '{sheet_name}' Row {debit_row_number}: missing matching vendor credit row")

        credit_row_number, credit_row = rows[index + 1]
        vendor_text = credit_row[columns["particulars"]]
        vendor_amount = credit_row[columns["credit"]]
        if (
            credit_row[columns["date"]] is not None
            or vendor_text is None
            or credit_row[columns["debit"]] is not None
            or vendor_amount is None
        ):
            raise ValueError(
                f"Sheet '{sheet_name}' Row {credit_row_number}: expected an undated vendor credit row"
            )

        vendor_text = str(vendor_text).strip()
        if not vendor_text.casefold().startswith("to "):
            raise ValueError(
                f"Sheet '{sheet_name}' Row {credit_row_number}: vendor ledger must start with 'To '"
            )
        vendor = vendor_text[3:].strip()
        raw_debit_name = str(debit_name).strip()
        if not vendor or not raw_debit_name:
            raise ValueError(f"Sheet '{sheet_name}' Rows {debit_row_number}-{credit_row_number}: ledger is empty")

        bill_index = len(bills)
        if "group" in columns and debit_row[columns["group"]] is not None and str(debit_row[columns["group"]]).strip():
            raw_group = str(debit_row[columns["group"]]).strip()
            debit_group = TALLY_GROUP_MAP.get(raw_group.casefold(), raw_group)
            debit_ledger = f"{raw_debit_name} ({debit_group})"
        elif groups and bill_index < len(groups):
            raw_group = groups[bill_index]
            debit_group = TALLY_GROUP_MAP.get(raw_group.casefold(), raw_group)
            debit_ledger = f"{raw_debit_name} ({debit_group})"
        elif groups and raw_debit_name.casefold() in DEFAULT_ITEM_GROUPS:
            raw_group = DEFAULT_ITEM_GROUPS[raw_debit_name.casefold()]
            debit_group = TALLY_GROUP_MAP.get(raw_group.casefold(), raw_group)
            debit_ledger = f"{raw_debit_name} ({debit_group})"
        else:
            debit_group = "Purchase Accounts"
            debit_ledger = raw_debit_name

        bill_date = parse_date(debit_date, debit_row_number)
        debit_amount = parse_amount(debit_value, debit_row_number)
        credit_amount = parse_amount(vendor_amount, credit_row_number)
        if debit_amount != credit_amount:
            raise ValueError(
                f"Sheet '{sheet_name}' Rows {debit_row_number}-{credit_row_number}: debit and credit do not match"
            )

        identity = "|".join(
            (sheet_name, bill_date, debit_ledger, vendor, format(debit_amount, ".2f"))
        )
        occurrence = occurrences.get(identity, 0) + 1
        occurrences[identity] = occurrence
        reference = hashlib.sha256(
            f"{identity}|{occurrence}".encode("utf-8")
        ).hexdigest()[:16].upper()
        bills.append(
            Bill(
                date=bill_date,
                debit_ledger=debit_ledger,
                vendor_ledger=vendor,
                amount=debit_amount,
                row_start=debit_row_number,
                row_end=credit_row_number,
                reference=reference,
                debit_group=debit_group,
                sheet_name=sheet_name,
                raw_item_name=raw_debit_name,
            )
        )
        index += 2
    return bills


def read_bills(
    path: Path,
    groups_path: Path | None = None,
    sheet_name: str | None = None,
) -> list[Bill]:
    groups_by_sheet: dict[str, list[str]] = {}
    if groups_path and groups_path.exists():
        cheque_wb = load_workbook(groups_path, read_only=True, data_only=True)
        try:
            for s in cheque_wb.sheetnames:
                ws = cheque_wb[s]
                c_headings = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
                c_cols = {
                    str(v).strip().casefold(): idx
                    for idx, v in enumerate(c_headings)
                    if v is not None
                }
                parsed_g: list[str] = []
                if "group" in c_cols:
                    grp_col = c_cols["group"]
                    for row_vals in ws.iter_rows(min_row=2, values_only=True):
                        if not any(v is not None and str(v).strip() for v in row_vals):
                            continue
                        part = str(row_vals[c_cols.get("particulars", 0)] or "").strip().casefold() if "particulars" in c_cols else ""
                        if part == "total":
                            continue
                        chk_no = row_vals[c_cols.get("cheque no", 0)] if "cheque no" in c_cols else None
                        if "cheque no" in c_cols and chk_no is None:
                            continue
                        grp_val = row_vals[grp_col]
                        if grp_val is not None and str(grp_val).strip():
                            parsed_g.append(str(grp_val).strip())
                groups_by_sheet[s] = parsed_g
        finally:
            cheque_wb.close()

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet_name:
            if sheet_name not in workbook.sheetnames:
                raise ValueError(f"Sheet '{sheet_name}' not found in {path.name}. Available: {workbook.sheetnames}")
            target_sheets = [sheet_name]
        else:
            target_sheets = workbook.sheetnames

        all_bills: list[Bill] = []
        occurrences: dict[str, int] = {}
        for s_name in target_sheets:
            ws = workbook[s_name]
            if s_name in groups_by_sheet:
                s_groups = groups_by_sheet[s_name]
            elif len(groups_by_sheet) == 1:
                s_groups = next(iter(groups_by_sheet.values()))
            else:
                s_groups = []
            all_bills.extend(_parse_bill_sheet(ws, s_name, s_groups, occurrences))

        if not all_bills:
            raise ValueError(f"No bill entries were found in {path.name}")
        return all_bills
    finally:
        workbook.close()


def tally_envelope(company: str, bills: list[Bill]) -> bytes:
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

    for bill in bills:
        message = ET.SubElement(request_data, "TALLYMESSAGE")
        voucher = ET.SubElement(
            message,
            "VOUCHER",
            {
                "VCHTYPE": "Journal",
                "ACTION": "Create",
                "OBJVIEW": "Accounting Voucher View",
            },
        )
        ET.SubElement(voucher, "DATE").text = bill.date
        ET.SubElement(voucher, "VOUCHERTYPENAME").text = "Journal"
        ET.SubElement(voucher, "PERSISTEDVIEW").text = "Accounting Voucher View"
        ET.SubElement(voucher, "ISINVOICE").text = "No"
        ET.SubElement(voucher, "NARRATION").text = (
            f"Bill_Entry.xlsx rows {bill.row_start}-{bill.row_end} "
            f"[import ref: {bill.reference}]"
        )
        add_ledger_entry(voucher, bill.debit_ledger, "Yes", -bill.amount)
        add_ledger_entry(voucher, bill.vendor_ledger, "No", bill.amount)

    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True)


def add_ledger_entry(voucher: ET.Element, ledger: str, debit: str, amount: Decimal) -> None:
    entry = ET.SubElement(voucher, "ALLLEDGERENTRIES.LIST")
    ET.SubElement(entry, "LEDGERNAME").text = ledger
    ET.SubElement(entry, "ISDEEMEDPOSITIVE").text = debit
    ET.SubElement(entry, "AMOUNT").text = format(amount, ".2f")

def ledger_envelope(company: str, bills: list[Bill]) -> bytes:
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

    custom_subgroups = {"Bank Charges": "Indirect Expenses"}
    needed_subgroups = {b.debit_group for b in bills if b.debit_group in custom_subgroups}
    for grp in sorted(needed_subgroups):
        msg = ET.SubElement(request_data, "TALLYMESSAGE")
        g_el = ET.SubElement(msg, "GROUP", {"NAME": grp, "ACTION": "Create"})
        ET.SubElement(g_el, "NAME").text = grp
        ET.SubElement(g_el, "PARENT").text = custom_subgroups[grp]

    debit_ledger_groups = {b.debit_ledger: b.debit_group for b in bills}
    vendor_ledgers = sorted(set(b.vendor_ledger for b in bills))

    for name, parent in sorted(debit_ledger_groups.items()):
        message = ET.SubElement(request_data, "TALLYMESSAGE")
        ledger = ET.SubElement(message, "LEDGER", {"NAME": name, "ACTION": "Create"})
        ET.SubElement(ledger, "NAME").text = name
        ET.SubElement(ledger, "PARENT").text = parent

    for name in vendor_ledgers:
        message = ET.SubElement(request_data, "TALLYMESSAGE")
        ledger = ET.SubElement(message, "LEDGER", {"NAME": name, "ACTION": "Create"})
        ET.SubElement(ledger, "NAME").text = name
        ET.SubElement(ledger, "PARENT").text = "Sundry Creditors"

    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True)


def sync_ledgers(company: str, bills: list[Bill], host: str, port: int) -> int:
    url = f"http://{host}:{port}"
    request = Request(
        url,
        data=ledger_envelope(company, bills),
        headers={"Content-Type": "application/xml; charset=utf-8"},
        method="POST",
    )
    with urlopen(request, timeout=15) as response:
        response_body = response.read()
    created, errors, line_error = response_values(response_body)
    if errors and errors > 0:
        raise ValueError(f"Failed to sync ledgers to Tally: {line_error or 'unknown error'}")
    return created or 0





def fetch_all_vouchers(company: str, host: str, port: int) -> list[tuple[str, str, str]]:
    fetch_xml = (
        f'<ENVELOPE>'
        f'<HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>AllVouchers</ID></HEADER>'
        f'<BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT><SVCURRENTCOMPANY>{company}</SVCURRENTCOMPANY>'
        f'<SVFROMDATE TYPE="Date">19000101</SVFROMDATE><SVTODATE TYPE="Date">20991231</SVTODATE></STATICVARIABLES>'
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


def delete_all_vouchers(company: str, host: str, port: int) -> int:
    all_vouchers = fetch_all_vouchers(company, host, port)
    vouchers = [v for v in all_vouchers if v[1] == "Journal"]
    if not vouchers:
        print(f"No Journal vouchers found in Tally company '{company}'.")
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

    for vch_date, vch_type, vch_no in vouchers:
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
        resp = res.read()
    created, errors, line_error = response_values(resp)
    if errors and errors > 0:
        raise ValueError(f"Failed to delete vouchers: {line_error or 'unknown error'}")
    print(f"Deleted {len(vouchers)} voucher(s) from '{company}' in Tally.")
    return len(vouchers)

def check_connection(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False

def load_state(path: Path) -> dict[str, object]:
    if not path.exists():
        return {"version": 1, "entries": {}}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Cannot read import state file {path}: {error}") from error
    if (
        not isinstance(state, dict)
        or state.get("version") != 1
        or not isinstance(state.get("entries"), dict)
    ):
        raise ValueError(f"Invalid import state file: {path}")
    entries = state["entries"]
    if any(
        not isinstance(key, str) or status not in {"posted", "unconfirmed"}
        for key, status in entries.items()
    ):
        raise ValueError(f"Invalid entry in import state file: {path}")
    return state


def save_state(path: Path, state: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(path.name + ".tmp")
    temporary_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    temporary_path.replace(path)


def response_values(response_body: bytes) -> tuple[int | None, int | None, str | None]:
    root = ET.fromstring(response_body)
    values: dict[str, str] = {}
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1].upper()
        if tag in {"CREATED", "ERRORS", "EXCEPTIONS", "LINEERROR"} and element.text:
            values[tag] = element.text.strip()
    try:
        created = int(values["CREATED"]) if "CREATED" in values else None
        errors = int(values["ERRORS"]) if "ERRORS" in values else None
        exceptions = int(values["EXCEPTIONS"]) if "EXCEPTIONS" in values else 0
        if errors is not None and exceptions > 0:
            errors += exceptions
    except ValueError:
        created, errors = None, None
    return created, errors, values.get("LINEERROR")


def resolve_reference(state_path: Path, company: str, reference: str, resolution: str) -> None:
    state = load_state(state_path)
    entries = state["entries"]
    assert isinstance(entries, dict)
    key = f"{company}::{reference.upper()}"
    if key not in entries:
        raise ValueError(f"No recorded import found for reference {reference}")
    if resolution == "posted":
        entries[key] = "posted"
    else:
        del entries[key]
    save_state(state_path, state)
    print(f"Reference {reference.upper()} marked {resolution}.")


def post_bills(
    bills: list[Bill], company: str, host: str, port: int, state_path: Path
) -> int:
    state = load_state(state_path)
    entries = state["entries"]
    assert isinstance(entries, dict)
    url = f"http://{host}:{port}"
    failures = 0

    for bill in bills:
        key = f"{company}::{bill.reference}"
        item_base = bill.raw_item_name or bill.debit_ledger.split(" (")[0].strip()
        row_sig = f"ROW::{company}::{bill.sheet_name}::{bill.date}::{item_base}::{bill.vendor_ledger}::{format(bill.amount, '.2f')}"
        status = entries.get(key) or entries.get(row_sig)
        if status == "posted":
            print(f"Already posted; skipping rows {bill.row_start}-{bill.row_end} ({bill.reference}).")
            continue
        if status == "unconfirmed":
            failures += 1
            print(
                f"Unconfirmed earlier attempt; skipping rows {bill.row_start}-{bill.row_end} "
                f"({bill.reference}). Check Tally, then use --resolve {bill.reference}."
            )
            continue

        entries[key] = "unconfirmed"
        save_state(state_path, state)
        request = Request(
            url,
            data=tally_envelope(company, [bill]),
            headers={"Content-Type": "application/xml; charset=utf-8"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=15) as response:
                response_body = response.read()
        except (URLError, TimeoutError, OSError) as error:
            failures += 1
            is_refused = (
                isinstance(error, ConnectionRefusedError)
                or (isinstance(error, URLError) and isinstance(error.reason, ConnectionRefusedError))
                or "actively refused" in str(error).casefold()
            )
            if is_refused:
                entries.pop(key, None)
                entries.pop(row_sig, None)
                save_state(state_path, state)
                print(
                    f"Connection refused at rows {bill.row_start}-{bill.row_end} ({bill.reference}). "
                    f"Tally is not responding. Aborting import."
                )
                break
            print(
                f"Unconfirmed rows {bill.row_start}-{bill.row_end} ({bill.reference}): "
                f"{error}. Check Tally before retrying."
            )
            continue

        try:
            created, errors, line_error = response_values(response_body)
        except ET.ParseError:
            created, errors, line_error = None, None, "Tally returned an unreadable response"
        if created == 1 and errors == 0:
            entries[key] = "posted"
            entries[row_sig] = "posted"
            save_state(state_path, state)
            print(f"Posted rows {bill.row_start}-{bill.row_end} ({bill.reference}).")
        elif created == 0 and errors is not None and errors > 0:
            entries.pop(key, None)
            entries.pop(row_sig, None)
            save_state(state_path, state)
            failures += 1
            detail = line_error or f"created={created!r}, errors={errors!r}"
            print(
                f"Tally did not confirm rows {bill.row_start}-{bill.row_end} "
                f"({bill.reference}): {detail}"
            )
        else:
            failures += 1
            response_text = " ".join(response_body.decode("utf-8", errors="replace").split())
            if len(response_text) > 1000:
                response_text = response_text[:997] + "..."
            detail = line_error or (
                f"created={created!r}, errors={errors!r}, response={response_text!r}"
            )
            print(
                f"Unconfirmed rows {bill.row_start}-{bill.row_end} ({bill.reference}): "
                f"{detail}. Check Tally before retrying."
            )
    return failures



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

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Preview or import Bill_Entry.xlsx journal vouchers into Tally Prime."
    )
    parser.add_argument("--file", type=Path, default=Path("Bill_Entry.xlsx"))
    parser.add_argument(
        "--groups-file",
        type=Path,
        default=Path("Cheque_Issue_with_Groups.xlsx"),
        help="path to Cheque_Issue_with_Groups.xlsx to assign ledgers to Tally groups (default: Cheque_Issue_with_Groups.xlsx)",
    )
    parser.add_argument(
        "--no-groups",
        action="store_true",
        help="do not use groups file; default all debit items to Purchase Accounts",
    )
    parser.add_argument("--company", default="Demo")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--output", type=Path, default=Path("tally_bill_import.xml"))
    parser.add_argument(
        "--state-file", type=Path, default=Path(".tally_bill_import_state.json")
    )
    parser.add_argument(
        "--send", action="store_true", help="send vouchers to Tally; default is preview only"
    )
    parser.add_argument(
        "--delete-vouchers",
        action="store_true",
        help="delete all existing vouchers from the target company in Tally and reset local state",
    )
    parser.add_argument(
        "--reimport",
        action="store_true",
        help="delete all existing vouchers from Tally, reset state, and import all bills newly",
    )
    parser.add_argument(
        "--sync-ledgers",
        action="store_true",
        default=True,
        help="automatically sync/create missing debit and vendor ledgers in Tally (default: True)",
    )
    parser.add_argument(
        "--no-sync-ledgers",
        dest="sync_ledgers",
        action="store_false",
        help="skip automatic ledger creation in Tally",
    )
    parser.add_argument("--sheet", default=None, help="Specific worksheet/month tab to import (default: all sheets)")
    parser.add_argument("--resolve", metavar="REFERENCE", help="resolve an unconfirmed attempt")
    parser.add_argument(
        "--resolution",
        choices=("posted", "retry"),
        help="mark the reference posted after checking Tally, or allow it to be retried",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.file = resolve_path(args.file)
    if args.groups_file:
        args.groups_file = resolve_path(args.groups_file)
    args.state_file = resolve_state_path(args.state_file)
    if not args.company.strip():
        print("Error: company name cannot be empty.", file=sys.stderr)
        return 2
    if not 1 <= args.port <= 65535:
        print("Error: port must be between 1 and 65535.", file=sys.stderr)
        return 2
    if args.delete_vouchers or args.reimport:
        if not check_connection(args.host, args.port):
            print(
                f"Error: Cannot connect to Tally at {args.host}:{args.port}.\n"
                f"Please ensure Tally Prime is open and the server is enabled on port {args.port}.",
                file=sys.stderr,
            )
            return 2
        try:
            delete_all_vouchers(args.company, args.host, args.port)
        except (URLError, TimeoutError, OSError, ValueError) as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2
        if args.state_file.exists():
            args.state_file.unlink()
            print(f"Reset local state file: {args.state_file}")
        if args.delete_vouchers and not args.reimport:
            print(f"All vouchers cleared from '{args.company}'.")
            return 0
        args.send = True

    if args.resolve:
        if args.send or not args.resolution:
            print("--resolve requires --resolution and cannot be combined with --send.", file=sys.stderr)
            return 2
        try:
            resolve_reference(args.state_file, args.company, args.resolve, args.resolution)
        except ValueError as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2
        return 0
    if args.resolution:
        print("--resolution can only be used with --resolve.", file=sys.stderr)
        return 2
    try:
        groups_path = None if args.no_groups else (args.groups_file if args.groups_file.exists() else None)
        bills = read_bills(args.file, groups_path, sheet_name=args.sheet)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(tally_envelope(args.company, bills))
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    total = sum((bill.amount for bill in bills), Decimal("0.00"))
    print(f"Validated {len(bills)} balanced Journal voucher(s), total {total:.2f}.")
    print(f"Tally company: {args.company}")
    print(f"XML preview: {args.output}")
    if not args.send:
        print("Dry run only. Review the XML; add --send to post to Tally.")
        return 0

    if not check_connection(args.host, args.port):
        print(
            f"Error: Cannot connect to Tally at {args.host}:{args.port}.\n"
            f"Please ensure Tally Prime is open and the server is enabled on port {args.port}.",
            file=sys.stderr,
        )
        return 2

    if args.sync_ledgers:
        try:
            created_count = sync_ledgers(args.company, bills, args.host, args.port)
            if created_count:
                print(f"Created {created_count} master ledger(s) in Tally.")
        except (URLError, TimeoutError, OSError, ValueError) as error:
            print(f"Warning: could not sync ledgers: {error}", file=sys.stderr)

    try:
        failures = post_bills(bills, args.company, args.host, args.port, args.state_file)
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
