"""Every bill, payment, invoice and receipt posted (or saved for later) through TallyFlow, in SQLite and in Excel.

SQLite: the `voucher_records` table holds one row per entry (its details as JSON). The `entries` view lays the same rows out
as plain columns (date, party, amount, GST, TDS, mode, bank ...), so the database can be opened in any SQLite tool and read.

Excel: <data folder>/data/input/<company>/TallyFlow_Entries.xlsx is written again from SQLite after every change, one sheet
per kind with a Status column, so an edited or deleted entry shows correctly. (Bill_Entry.xlsx, Payment_Entry.xlsx,
Invoice_Entry.xlsx and Receipt_Entry.xlsx are the running registers: a line is added when an entry is posted.)
Tally stays the main record; these are copies. Writing them never stops a posting.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger("tallyflow.entries")

J = "json_extract(details, '$.{0}')"
VIEW_SQL = f"""
CREATE VIEW entries AS
SELECT
  id AS tally_tag,
  company,
  kind,
  status,
  CASE WHEN length(vch_date) = 8 THEN substr(vch_date, 1, 4) || '-' || substr(vch_date, 5, 2) || '-' || substr(vch_date, 7, 2) ELSE vch_date END AS entry_date,
  vendor AS party,
  ref,
  vch_type AS tally_voucher_type,
  vch_no AS tally_voucher_no,
  CASE kind WHEN 'invoice' THEN {J.format('total')} ELSE {J.format('amount')} END AS amount,
  CASE kind WHEN 'invoice' THEN {J.format('amount')}
            WHEN 'bill' THEN {J.format('amount')} - COALESCE({J.format('gst_amount')}, {J.format('gst')}, 0)
            ELSE NULL END AS amount_before_gst,
  CASE kind WHEN 'invoice' THEN {J.format('total')} - {J.format('amount')}
            WHEN 'bill' THEN COALESCE({J.format('gst_amount')}, {J.format('gst')})
            ELSE NULL END AS gst_amount,
  CASE kind WHEN 'bill' THEN {J.format('gst_kind')} ELSE NULL END AS gst_type,
  CASE kind WHEN 'receipt' THEN {J.format('tds')} ELSE {J.format('tds_amount')} END AS tds_amount,
  {J.format('tds_section')} AS tds_section,
  {J.format('mode')} AS mode,
  {J.format('account')} AS bank_or_cash,
  {J.format('instrument_ref')} AS utr_or_cheque,
  {J.format('item')} AS item,
  {J.format('group')} AS ledger_group,
  created_by,
  created_at,
  updated_at,
  details
FROM voucher_records
"""

COLUMNS = ["entry_date", "party", "ref", "tally_voucher_type", "tally_voucher_no", "amount", "amount_before_gst", "gst_amount", "gst_type",
           "tds_amount", "tds_section", "mode", "bank_or_cash", "utr_or_cheque", "item", "ledger_group", "status", "created_by", "created_at",
           "tally_tag"]
HEADERS = ["Date", "Party", "Bill / invoice no", "Tally Vch type", "Tally Vch no", "Amount", "Before GST", "GST", "GST type", "TDS", "TDS section",
           "Mode", "Bank / cash", "UTR / cheque", "Item / narration", "Ledger / group", "Status", "Entered by", "Entered at", "TallyFlow tag"]
SHEETS = [("bill", "Bills"), ("payment", "Payments"), ("invoice", "Invoices"), ("receipt", "Receipts")]
STATUS = {"posted": "In Tally", "pending": "Waiting for Tally", "deleted": "Deleted"}


def ensure_view(engine) -> None:
    """(Re)create the readable `entries` view over voucher_records."""
    with engine.begin() as conn:
        conn.execute(text("DROP VIEW IF EXISTS entries"))
        conn.execute(text(VIEW_SQL))


def rows(db: Session, company: Optional[str] = None) -> List[Dict[str, Any]]:
    sql = "SELECT company, kind, " + ", ".join(COLUMNS) + " FROM entries"
    params: Dict[str, Any] = {}
    if company:
        sql += " WHERE lower(company) = lower(:c)"
        params["c"] = company
    sql += " ORDER BY entry_date, created_at"
    try:
        result = db.execute(text(sql), params)
    except Exception:            # the view is made at start-up; make it now if this database has none yet
        db.rollback()
        ensure_view(db.get_bind())
        result = db.execute(text(sql), params)
    return [dict(r._mapping) for r in result]


def workbook_bytes(db: Session, company: str) -> bytes:
    from backend.app.services import excel_export as xl
    all_rows = rows(db, company)
    sheets = []
    for kind, name in SHEETS:
        out = []
        for r in (x for x in all_rows if x["kind"] == kind):
            v = [r[c] for c in COLUMNS]
            v[COLUMNS.index("entry_date")] = xl.dmy(r["entry_date"] or "")
            v[COLUMNS.index("status")] = STATUS.get(r["status"], r["status"])
            v[COLUMNS.index("created_at")] = str(r["created_at"] or "")[:16]
            out.append(v)
        sheets.append((name, HEADERS, out, [6, 7, 8, 10], [12, 28, 18, 12, 10, 14, 14, 12, 10, 12, 30, 12, 18, 18, 30, 20, 16, 12, 16, 14]))
    title = [f"TallyFlow entries - {company}", "Every bill, payment, invoice and receipt entered through TallyFlow. Tally Prime is the main record; this is a copy."]
    return xl.workbook(title, sheets)


def workbook_path(company: str):
    from src.tally_service import get_company_excel_path
    return get_company_excel_path(company, "entries")


def refresh(db: Session, company: str) -> bool:
    """Write TallyFlow_Entries.xlsx for `company` again. False (and a log line) when it could not, e.g. the file is open in Excel;
    the next change writes it again."""
    try:
        path = workbook_path(company)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = workbook_bytes(db, company)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return True
    except PermissionError:
        logger.warning("TallyFlow_Entries.xlsx for %s is open in Excel; it is written again after the next change", company)
    except Exception as e:  # noqa: BLE001 - a copy must never stop a posting
        logger.warning("Could not write TallyFlow_Entries.xlsx for %s: %s", company, e)
    return False
