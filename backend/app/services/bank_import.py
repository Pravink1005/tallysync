"""Bank reconciliation: the bank lines with no match, as an Excel template to fill in, and the import of that file.

  download   one workbook: 'Invoices (money in)' = every deposit still not in Tally, 'Bills (money out)' = every payment still not in Tally.
             The bank's facts (line number, date, amount, UTR, narration) are filled in and grey; the user adds who it is for and what it was.
  check      the filled file is read and every row is checked against Tally (nothing is posted): Ready, or the reason it cannot be posted.
  post       each ready row: the invoice (or bill) is posted exactly as Add Invoice / Add Bill does, then the Receipt (or Payment) from the
             bank line against it, with the bank line's date, UTR and way of payment; the line is matched. One batch, so it can be undone.
"""

from __future__ import annotations

import difflib
import io
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session

from backend.app.models import BankRecon, TdsSection, User
from backend.app.services import import_templates as tpl
from backend.app.services import bank_match as bm
from backend.app.services import bank_recon as rc
from backend.app.services import tally_gateway

IN_SHEET, OUT_SHEET = "Invoices (money in)", "Bills (money out)"
MAX_ROWS = 500
GST_TYPES = ["CGST + SGST", "IGST"]
TDS_MODES = ["Not applicable", "Exempt", "Deduct"]

# (key, heading, width, kind: bank = filled from the bank line (grey), req = must fill, opt = may fill, note)
IN_COLS: List[Tuple[str, str, int, str, str]] = [
    ("line", "Bank line no", 10, "bank", "The bank line this row is for. Do not change."),
    ("bank_date", "Bank date", 13, "bank", "Date the money reached the bank. The Receipt is dated this day. Do not change."),
    ("amount", "Amount received (Rs.)", 16, "bank", "The deposit, GST included. Do not change."),
    ("utr", "UTR / reference", 20, "bank", "Printed on the Receipt. Do not change."),
    ("narration", "Bank narration", 44, "bank", "What the bank wrote. Do not change."),
    ("suggest", "TallyFlow's guess", 24, "bank", "The customer TallyFlow thinks this is (a remembered payer, or a name of Tally in the narration). Copy it into the next column if it is right."),
    ("party", "Customer name", 30, "req", "The customer ledger in Tally. Pick from the list. A name that is not in Tally needs 'Yes' in the New customer column."),
    ("new", "New customer? (type Yes)", 14, "opt", "Type Yes only when this customer is not in Tally yet: it is created."),
    ("ref", "Invoice no", 18, "opt", "Empty = TallyFlow gives the next number."),
    ("inv_date", "Invoice date", 13, "opt", "Empty = the bank date. Use an earlier date when the invoice was raised before the money came."),
    ("ledger", "Sales ledger", 22, "req", "The income ledger in Tally, e.g. Sales. Pick from the list."),
    ("description", "Description", 28, "opt", "What was sold. Printed on the invoice."),
    ("gst_rate", "GST rate %", 10, "opt", "0, 5, 12, 18 or 28. The deposit is the invoice total: the amount before GST is worked out from it."),
    ("gst_kind", "GST type", 14, "opt", "CGST + SGST (same state) or IGST (other state). Empty = CGST + SGST."),
]
OUT_COLS: List[Tuple[str, str, int, str, str]] = [
    ("line", "Bank line no", 10, "bank", "The bank line this row is for. Do not change."),
    ("bank_date", "Bank date", 13, "bank", "Date the money left the bank. The Payment is dated this day. Do not change."),
    ("amount", "Amount paid (Rs.)", 16, "bank", "The payment. It is the whole bill (GST included). Do not change."),
    ("utr", "UTR / reference", 20, "bank", "Printed on the Payment. Do not change."),
    ("narration", "Bank narration", 44, "bank", "What the bank wrote. Do not change."),
    ("suggest", "TallyFlow's guess", 24, "bank", "The supplier TallyFlow thinks this is (a name of Tally in the narration). Copy it into the next column if it is right."),
    ("party", "Supplier name", 30, "req", "The supplier ledger in Tally. Pick from the list. A name that is not in Tally needs 'Yes' in the New supplier column."),
    ("new", "New supplier? (type Yes)", 14, "opt", "Type Yes only when this supplier is not in Tally yet: it is created."),
    ("ref", "Bill no", 18, "req", "The supplier's bill number."),
    ("bill_date", "Bill date", 13, "opt", "Empty = the bank date. Use the date printed on the supplier's bill."),
    ("item", "Item / service", 26, "opt", "What was bought. Empty = Goods/Services."),
    ("group", "Goes to (Tally group)", 20, "opt", "Where the bill is posted. Empty = Indirect Expenses."),
    ("gst_amount", "GST in the bill (Rs.)", 14, "opt", "The GST included in the amount paid, if you want it shown separately."),
    ("gst_kind", "GST type", 14, "opt", "CGST + SGST or IGST. Needed with a GST amount."),
    ("tds", "TDS", 15, "opt", "Not applicable, Exempt or Deduct. Needed when TDS is on for the company. Deduct: the bank paid the bill less the TDS (fill the bill amount)."),
    ("tds_section", "TDS section code", 22, "opt", "For Deduct and Exempt: the section code from TallyFlow's TDS sections."),
    ("tds_reason", "Why TDS does not apply", 30, "opt", "Needed when TDS is Not applicable and TDS is on for the company."),
    ("bill_amount", "Bill amount before TDS (Rs.)", 16, "opt", "Only for TDS = Deduct: the full amount of the supplier's bill, GST included. The bank paid this less the TDS."),
    ("tds_rate", "TDS rate % (rates in force only)", 14, "opt", "Only for a section marked 'rate in force' in TallyFlow's TDS sections."),
]
NEW_OUT_HEADINGS = {"Bill amount before TDS (Rs.)", "TDS rate % (rates in force only)"}   # columns added later: an older template without them is still read
GROUPS = ["Indirect Expenses", "Direct Expenses", "Purchase Accounts", "Fixed Assets", "Duties & Taxes", "Current Assets"]
COLS = {"in": IN_COLS, "out": OUT_COLS}
SHEET = {"in": IN_SHEET, "out": OUT_SHEET}

_thin = Side(style="thin", color="BFBFBF")
BOX = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
HEAD, REQ, BANK = PatternFill("solid", fgColor="1F4E79"), PatternFill("solid", fgColor="C00000"), PatternFill("solid", fgColor="7F7F7F")
GREY = PatternFill("solid", fgColor="EDEDED")
WHITE = Font(bold=True, color="FFFFFF")


def _err(code: int, msg: str) -> HTTPException:
    return HTTPException(code, msg)


def _key(s: Any) -> str:
    return " ".join(str(s or "").split()).lower()


# ----------------------------------------------------------------------------- the template

def _unmatched(rv: Dict[str, Any], direction: str) -> List[Dict[str, Any]]:
    if direction == "in":
        return [x for x in rv["lines"] if rc._is_deposit(x)]
    return [x for x in rv["lines"] if x["status"] == "bank_only" and x["out"] and x.get("kind") == "payment"]


def _suggest(party_names: List[str], alias: str, narration: str) -> str:
    """The party the bank line is most likely for: the remembered payer, else a name of Tally that is in the narration. '' when unsure."""
    if alias:
        return alias
    hits = [n for n in party_names if bm._name_in(n, narration)]
    return hits[0] if len(hits) == 1 else ""


def template_bytes(db: Session, recon: BankRecon, kind: str = "both") -> Tuple[bytes, Dict[str, int]]:
    """The Excel file. kind: "in" = only the invoices (money in) sheet, "out" = only the bills (money out) sheet, "both" = the two sheets."""
    if kind not in ("in", "out", "both"):
        raise _err(422, "Choose the invoices (money in), the bills (money out) or both.")
    rv = rc.review(db, recon)
    masters = tally_gateway.fetch_masters(recon.company)
    customers, vendors = list(masters.get("customers") or []), list(masters.get("vendors") or [])
    sales = [n for n in (masters.get("income_ledgers") or [])]
    mem = rc.remembered(db, recon.company)
    wb = Workbook()
    how = wb.active
    how.title = "How to fill"
    ins = _unmatched(rv, "in") if kind in ("in", "both") else []
    outs = _unmatched(rv, "out") if kind in ("out", "both") else []
    what = (f"'{IN_SHEET}' lists the {len(ins)} deposit(s) that are not in Tally." if kind == "in" else
            f"'{OUT_SHEET}' lists the {len(outs)} payment(s) that are not in Tally." if kind == "out" else
            f"'{IN_SHEET}' lists the {len(ins)} deposit(s) that are not in Tally. '{OUT_SHEET}' lists the {len(outs)} payment(s) that are not in Tally.")
    for line in [
        ("TallyFlow - bank lines with no match", Font(bold=True, size=14)),
        (f"{recon.bank_ledger} - {recon.period_from} to {recon.period_to} - company {recon.company}", None), ("", None),
        ("What this file is", Font(bold=True, size=12)),
        (what, None),
        ("The grey columns come from the bank statement. Do not change them. You fill the other columns, one row per bank line.", None), ("", None),
        ("How to use it", Font(bold=True, size=12)),
        ("1. For each row you want to post, fill the red columns (customer / supplier, ledger, bill number). The guess column is only a hint: copy it into "
         "the name column if it is right. A row with no name is skipped.", None),
        ("2. Save the file. In TallyFlow open the bank reconciliation and click 'Import filled template'.", None),
        ("3. TallyFlow checks every row first and shows what is ready and what is wrong. Nothing is posted yet.", None),
        ("4. Click Post. For each ready row TallyFlow posts the invoice (or bill) in Tally and then the Receipt (or Payment) from the bank line "
         "against it, with the bank date and UTR. The bank line is matched.", None),
        ("5. 'Undo' in 'Posted batches' deletes the Receipts / Payments and the invoices / bills this import posted (each only while nothing else is paid against it).", None), ("", None),
        ("Good to know", Font(bold=True, size=12)),
        ("- The deposit is the invoice total. If you give a GST rate, the amount before GST is worked out from the deposit.", None),
        ("- A few paise of difference are written off / rounded off, as in Settle deposits.", None),
        ("- A bill with TDS deducted: choose Deduct, the section, and the full bill amount. TallyFlow works out the TDS and checks that bill amount less TDS is what the bank paid.", None),
        ("- Names are picked from lists. A name not in Tally is created only when you type Yes in the 'New' column.", None),
    ]:
        how.append([line[0]])
        if line[1]:
            how.cell(row=how.max_row, column=1).font = line[1]
    how.column_dimensions["A"].width = 120
    lists = wb.create_sheet("Lists")
    for c, (title, values) in enumerate([("Customers", customers), ("Suppliers", vendors), ("Sales ledgers", sales), ("Groups", GROUPS),
                                         ("GST type", GST_TYPES), ("TDS", TDS_MODES)], start=1):
        lists.cell(row=1, column=c, value=title).font = Font(bold=True)
        for r, v in enumerate(values, start=2):
            lists.cell(row=r, column=c, value=v)
    lists.sheet_state = "hidden"
    col_of = {"Customers": "A", "Suppliers": "B", "Sales ledgers": "C", "Groups": "D", "GST type": "E", "TDS": "F"}
    sizes = {"Customers": len(customers), "Suppliers": len(vendors), "Sales ledgers": len(sales), "Groups": len(GROUPS), "GST type": 2, "TDS": 2}

    def sheet(direction: str, rows: List[Dict[str, Any]]) -> None:
        ws = wb.create_sheet(SHEET[direction])
        cols = COLS[direction]
        for i, (_k, h, w, t, note) in enumerate(cols, start=1):
            c = ws.cell(row=1, column=i, value=h + (" *" if t == "req" else ""))
            c.font, c.border = WHITE, BOX
            c.fill = REQ if t == "req" else BANK if t == "bank" else HEAD
            c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            c.comment = Comment(note, "TallyFlow")
            ws.column_dimensions[c.column_letter].width = w
        ws.row_dimensions[1].height = 45
        ws.freeze_panes = "A2"
        idx = {k: i for i, (k, *_r) in enumerate(cols, start=1)}
        names = customers if direction == "in" else vendors
        for r, x in enumerate(rows, start=2):
            amt = x["in"] if direction == "in" else x["out"]
            alias = ""
            key = rc.payer_of(x["narration"] or "")
            al = (mem["payers"].get(key) or {}).get("customer") if (direction == "in" and key) else ""
            who = _suggest(names, al or "", x["narration"] or "")
            vals = {"line": x["id"], "bank_date": date.fromisoformat(x["date"]), "amount": round(float(amt), 2), "utr": x.get("pay_ref") or x.get("ref") or "",
                    "narration": x["narration"] or "", "suggest": who}
            if direction == "in":
                vals["ledger"] = "Sales" if "Sales" in sales else ""
            else:
                vals["group"] = "Indirect Expenses"
            for k, v in vals.items():
                c = ws.cell(row=r, column=idx[k], value=v)
                c.border = BOX
                if cols[idx[k] - 1][3] == "bank":
                    c.fill = GREY
                if k == "bank_date":
                    c.number_format = "dd-mm-yyyy"
                if k == "amount":
                    c.number_format = "#,##0.00"
            for k in idx:
                ws.cell(row=r, column=idx[k]).border = BOX
            for k in ("inv_date", "bill_date"):
                if k in idx:
                    ws.cell(row=r, column=idx[k]).number_format = "dd-mm-yyyy"
        last = max(len(rows) + 1, 2) + 50

        def dv(col_key: str, title: str, values: int, allow_other: bool = True) -> None:
            if col_key not in idx or values <= 0:
                return
            letter = col_of[title]
            d = DataValidation(type="list", formula1=f"=Lists!${letter}$2:${letter}${values + 1}", allow_blank=True, showErrorMessage=not allow_other)
            ws.add_data_validation(d)
            from openpyxl.utils import get_column_letter
            d.add(f"{get_column_letter(idx[col_key])}2:{get_column_letter(idx[col_key])}{last}")
        dv("party", "Customers" if direction == "in" else "Suppliers", sizes["Customers" if direction == "in" else "Suppliers"])
        dv("ledger", "Sales ledgers", sizes["Sales ledgers"])
        dv("group", "Groups", sizes["Groups"])
        dv("gst_kind", "GST type", 2, allow_other=False)
        dv("tds", "TDS", 2, allow_other=False)
    if kind in ("in", "both"):
        sheet("in", ins)
    if kind in ("out", "both"):
        sheet("out", outs)
    wb.move_sheet("Lists", offset=2 if kind == "both" else 1)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), {"in": len(ins), "out": len(outs)}


# ----------------------------------------------------------------------------- reading the filled file

def parse_date(v: Any) -> Optional[str]:
    """YYYY-MM-DD from an Excel date or text (02-12-2026, 2026-12-02, 02/12/26), '' when empty, None when it cannot be read."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _num(v: Any) -> Tuple[Optional[float], str]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v), ""
    t = re.sub(r"[^\d.\-]", "", str(v).replace(",", ""))
    try:
        return float(t), ""
    except ValueError:
        return None, f"'{v}' is not a number"


def _read(content: bytes) -> Dict[str, List[Dict[str, Any]]]:
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True)
    except Exception:  # noqa: BLE001 - not an Excel file
        raise _err(422, "This is not an Excel (.xlsx) file. Use the template downloaded from the bank reconciliation.")
    out: Dict[str, List[Dict[str, Any]]] = {}
    for direction in ("in", "out"):
        if SHEET[direction] not in wb.sheetnames:
            continue
        ws = wb[SHEET[direction]]
        cols = COLS[direction]
        heads = [str(c.value or "").replace(" *", "").strip() for c in ws[1]]
        want = [h for _k, h, *_ in cols if h not in NEW_OUT_HEADINGS]
        if any(h not in heads for h in want):
            raise _err(422, f"The headings of the '{SHEET[direction]}' sheet were changed. Download the template again and copy your rows into it.")
        pos = {h: i + 1 for i, h in enumerate(heads)}
        rows = []
        for r in range(2, min(ws.max_row, MAX_ROWS + 1) + 1):
            vals = {k: (ws.cell(row=r, column=pos[h]).value if h in pos else None) for k, h, *_x in cols}
            # what the user typed: the columns TallyFlow pre-fills (a Sales ledger, a group) do not count
            filled = any(vals.get(k) not in (None, "") for k, *_x in cols if _x[2] in ("req", "opt") and k not in ("ledger", "group"))
            if vals.get("line") in (None, "") and not filled:
                continue
            rows.append({"row": r, **vals, "_filled": filled})
        out[direction] = rows
    if not out:
        raise _err(422, f"This file has neither a '{IN_SHEET}' nor a '{OUT_SHEET}' sheet. Use the template downloaded from the bank reconciliation.")
    return out



def _perm(user: User, perms: List[str]) -> Optional[str]:
    if user.role == "admin" or (user.permissions or "").strip() == "ALL":
        return None
    have = {p.strip().lower() for p in (user.permissions or "").split(",") if p.strip()}
    miss = [p for p in perms if p not in have]
    return f"Access Denied: Account lacks required permission '{miss[0]}'" if miss else None


# ----------------------------------------------------------------------------- checking

def tds_sections(db: Session) -> List[Any]:
    return db.query(TdsSection).all()


def tds_net(db: Session, company: str, vendor: str, date_iso: str, gross: float, gst: Optional[float], choice: Dict[str, Any]) -> Tuple[float, float]:
    """(net payable, TDS) TallyFlow would work out for this bill, exactly as Add Bill does. Nothing is saved."""
    from backend.app.routers.bills import _tds_decision
    from backend.app.schemas import TdsChoice
    from backend.app.services import tds_register
    dec = _tds_decision(db, company, vendor, date_iso, gross, gst, TdsChoice(**{k: v for k, v in choice.items() if v is not None}))
    if not dec:
        return round(gross, 2), 0.0
    sm = tds_register.summary(dec)
    return float(sm["net_payable"]), float(sm["tds_amount"])


def _closest(name: str, names: List[str]) -> str:
    m = difflib.get_close_matches(name, names, n=1, cutoff=0.7)
    return m[0] if m else ""


def check(db: Session, user: User, recon: BankRecon, content: bytes) -> Dict[str, Any]:
    """Every filled row, checked against the bank line and Tally. Nothing is posted. {rows: [{row, direction, line_id, ok, ...}]}"""
    from backend.app.services import customer_posting as cp, receipts
    rc._check_open(recon)
    data = _read(content)
    rv = rc.review(db, recon)
    by_id = {x["id"]: x for x in rv["lines"]}
    masters = tally_gateway.fetch_masters(recon.company)
    customers, vendors = list(masters.get("customers") or []), list(masters.get("vendors") or [])
    c_by, v_by = {_key(n): n for n in customers}, {_key(n): n for n in vendors}
    limit = min(rc.NEAR_LIMIT, receipts.get_rules(db)["writeoff_limit"])
    try:
        from backend.app.services import tds_master
        tds_on = bool(tds_master.is_enabled(db, recon.company))
    except Exception:  # noqa: BLE001
        tds_on = False
    seen_lines: set = set()
    seen_docs: set = set()
    rows: List[Dict[str, Any]] = []
    for direction in ("in", "out"):
        for r in data.get(direction, []):
            res: Dict[str, Any] = {"row": r["row"], "direction": direction, "sheet": SHEET[direction], "line_id": None, "ok": False, "message": "",
                                   "party": " ".join(str(r.get("party") or "").split()), "ref": str(r.get("ref") or "").strip(), "amount": None,
                                   "date": "", "new_party": False, "writeoff": 0.0, "roundoff": 0.0, "total": None}
            rows.append(res)
            try:
                lid = int(r.get("line"))
            except (TypeError, ValueError):
                res["message"] = "The bank line number is missing. Do not change the grey columns."
                continue
            res["line_id"] = lid
            x = by_id.get(lid)
            if x is None:
                res["message"] = "This bank line is not in this reconciliation. Download the template again."
                continue
            amt = x["in"] if direction == "in" else x["out"]
            res["amount"], res["date"], res["narration"] = round(float(amt or 0), 2), x["date"], x["narration"]
            if not r["_filled"]:
                res["skipped"] = True
                res["message"] = "Not filled in: left for later."
                continue
            if not res["party"]:
                res["message"] = f"The {'customer' if direction == 'in' else 'supplier'} name is missing."
                continue
            if lid in seen_lines:
                res["message"] = "This bank line is on two rows. Keep one."
                continue
            seen_lines.add(lid)
            if x["status"] != "bank_only" or bool(x["in"]) != (direction == "in"):
                res["message"] = "This bank line is not 'no match' any more (it was matched or posted). Nothing to do."
                continue
            a2, bad = _num(r.get("amount"))
            if bad or a2 is None or bm.paise(a2) != bm.paise(amt):
                res["message"] = "The grey amount was changed. Download the template again."
                continue
            bd = parse_date(r.get("bank_date"))
            if bd != x["date"]:
                res["message"] = "The grey bank date was changed. Download the template again."
                continue
            err = _perm(user, ["add_invoice", "receive_payment"] if direction == "in" else ["add_bill", "pay_bill"])
            if err:
                res["message"] = err
                continue
            pool, by = (customers, c_by) if direction == "in" else (vendors, v_by)
            word = "customer" if direction == "in" else "supplier"
            found = by.get(_key(res["party"]))
            wants_new = str(r.get("new") or "").strip().lower() in ("yes", "y", "true", "1")
            if found:
                res["party"] = found
            elif not wants_new:
                like = _closest(res["party"], pool)
                res["message"] = f"'{res['party']}' is not a {word} in Tally." + (f" Did you mean '{like}'?" if like else "") + f" To create a new {word}, type Yes in the New column."
                continue
            else:
                res["new_party"] = True
            doc_date = parse_date(r.get("inv_date" if direction == "in" else "bill_date"))
            if doc_date is None:
                res["message"] = "The invoice / bill date could not be read. Type it as 02-12-2026."
                continue
            doc_date = doc_date or x["date"]
            if doc_date > x["date"]:
                res["message"] = "The invoice / bill date is after the day the money moved. Use the same day or an earlier one."
                continue
            if not (recon.period_from <= x["date"] <= recon.period_to):
                res["message"] = f"The bank date is outside the period {recon.period_from} to {recon.period_to}."
                continue
            res["doc_date"] = doc_date
            gk_raw = str(r.get("gst_kind") or "").strip().lower()
            gst_kind = "inter" if gk_raw.startswith("igst") else "intra"
            if direction == "in":
                ledger = " ".join(str(r.get("ledger") or "").split())
                if not ledger:
                    res["message"] = "The sales ledger is missing."
                    continue
                rate, bad = _num(r.get("gst_rate"))
                if bad or (rate is not None and not 0 <= rate <= 100):
                    res["message"] = f"GST rate: {bad or 'between 0 and 100'}."
                    continue
                rate = rate or 0.0
                before = round(float(amt) / (1 + rate / 100), 2)
                req = cp.InvoiceRequest(company=recon.company, customer=res["party"], invoice_no=res["ref"], invoice_date=doc_date, gst_kind=gst_kind,
                                        lines=[cp.InvoiceLine(ledger=ledger, description=str(r.get("description") or "").strip()[:200], amount=before, gst_rate=rate)])
                total = cp.invoice_figures(req)["total"]
                diff = round(total - float(amt), 2)
                if abs(diff) > limit:
                    res["message"] = f"With GST {rate:g}% the invoice would be {rc._rs(total)}, not {rc._rs(amt)}: more than {rc._rs(limit)} apart. Check the GST rate."
                    continue
                res.update(total=total, writeoff=diff if diff > 0 else 0.0, roundoff=-diff if diff < 0 else 0.0, ledger=ledger, gst_rate=rate, gst_kind=gst_kind,
                           description=str(r.get("description") or "").strip()[:200])
                if res["ref"]:
                    dk = ("in", _key(res["party"]), _key(res["ref"]))
                    if dk in seen_docs:
                        res["message"] = "The same customer and invoice number is on two rows."
                        continue
                    seen_docs.add(dk)
            else:
                if not res["ref"]:
                    res["message"] = "The bill number is missing."
                    continue
                dk = ("out", _key(res["party"]), _key(res["ref"]))
                if dk in seen_docs:
                    res["message"] = "The same supplier and bill number is on two rows."
                    continue
                seen_docs.add(dk)
                gst, bad = _num(r.get("gst_amount"))
                if bad or (gst is not None and (gst < 0 or gst >= float(amt))):
                    res["message"] = f"GST in the bill: {bad or 'must be less than the amount paid'}."
                    continue
                if gst and gk_raw == "":
                    gst_kind = "intra"
                mode = _key(r.get("tds"))
                gross = round(float(amt), 2)
                sec = None
                if mode in ("deduct", "exempt") and tds_on:
                    code = str(r.get("tds_section") or "").strip()
                    sec = next((t for t in tds_sections(db) if tpl.section_code(t.schedule, t.serial).lower() == code.lower()), None) if code else None
                if mode == "deduct":
                    if not tds_on:
                        res["message"] = "TDS is not switched on for this company, so a bill cannot be posted with TDS deducted. Leave the TDS column empty."
                        continue
                    if sec is None:
                        res["message"] = "TDS Deduct needs the TDS section code (see the 'TDS sections' list in TallyFlow)."
                        continue
                    bill_amt, bad = _num(r.get("bill_amount"))
                    if bad or bill_amt is None or bill_amt <= float(amt):
                        res["message"] = "TDS Deduct needs the full bill amount (GST included) in 'Bill amount before TDS': it must be more than the amount the bank paid."
                        continue
                    rate, bad = _num(r.get("tds_rate"))
                    choice = {"mode": "DEDUCT", "section_id": sec.id, "gst_kind": gst_kind if gst else None}
                    if sec.rate_type == "IN_FORCE" and rate is not None:
                        choice["typed_rate"] = rate
                    try:
                        net, tds_amt = tds_net(db, recon.company, res["party"], doc_date, float(bill_amt), gst or None, choice)
                    except HTTPException as exc:
                        res["message"] = "TDS: " + (exc.detail if isinstance(exc.detail, str) else str((exc.detail or {}).get("message") or exc.detail))
                        continue
                    if bm.paise(net) != bm.paise(amt):
                        res["message"] = (f"Bill {rc._rs(bill_amt)} less TDS {rc._rs(tds_amt)} is {rc._rs(net)}, but the bank paid {rc._rs(amt)}. "
                                          "Check the bill amount, the section and the rate.")
                        continue
                    gross, res["tds_amount"] = round(float(bill_amt), 2), round(tds_amt, 2)
                    res["message_extra"] = f" TDS {rc._rs(tds_amt)} is deducted."
                elif tds_on and mode not in ("not applicable", "exempt"):
                    res["message"] = "TDS is on for this company: choose Not applicable (with the reason), Exempt (with the section) or Deduct (with the section and the bill amount)."
                    continue
                elif tds_on and mode == "not applicable" and not str(r.get("tds_reason") or "").strip():
                    res["message"] = "Say why TDS does not apply (the 'Why TDS does not apply' column)."
                    continue
                elif tds_on and mode == "exempt" and sec is None:
                    res["message"] = "Exempt needs the TDS section code."
                    continue
                bad2 = rc.ref_problem(x.get("pay_mode") or "", x.get("pay_ref") or "")
                if bad2:
                    res["message"] = bad2
                    continue
                res.update(total=gross, item=str(r.get("item") or "").strip() or "Goods/Services",
                           group=str(r.get("group") or "").strip() or "Indirect Expenses", gst_amount=gst or 0.0, gst_kind=gst_kind,
                           tds=(mode if tds_on else ""), tds_section=str(r.get("tds_section") or "").strip(), tds_reason=str(r.get("tds_reason") or "").strip(),
                           tds_rate=_num(r.get("tds_rate"))[0])
            res["ok"] = True
            res["message"] = (("Ready: a new " + word + " is created, then the " if res["new_party"] else "Ready: the ") +
                              ("invoice and its Receipt are posted." if direction == "in" else "bill and its Payment are posted.") + res.pop("message_extra", ""))
    ok = [x for x in rows if x["ok"]]
    return {"rows": rows, "counts": {"ok": len(ok), "problems": sum(1 for x in rows if not x["ok"] and not x.get("skipped")),
                                     "skipped": sum(1 for x in rows if x.get("skipped")), "in": sum(1 for x in ok if x["direction"] == "in"),
                                     "out": sum(1 for x in ok if x["direction"] == "out")}}


# ----------------------------------------------------------------------------- posting

def post(db: Session, user: User, recon: BankRecon, content: bytes) -> Dict[str, Any]:
    """Post every ready row (checked again now): the invoice / bill, then the Receipt / Payment of the bank line against it."""
    from backend.app.routers.bills import post_bill
    from backend.app.routers.customers import post_invoice_entry
    from backend.app.schemas import BillCreateRequest
    from backend.app.services import customer_posting as cp
    rc._check_open(recon)
    chk = check(db, user, recon, content)
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    items: Dict[str, List[Dict[str, Any]]] = {"in": [], "out": []}
    for r in sorted((x for x in chk["rows"] if x["ok"]), key=lambda x: (x["date"], x["line_id"])):
        lid, direction = r["line_id"], r["direction"]
        posted_doc = ""
        try:
            if direction == "in":
                req = cp.InvoiceRequest(company=recon.company, customer=r["party"], invoice_no=r["ref"], invoice_date=r["doc_date"], gst_kind=r["gst_kind"],
                                        lines=[cp.InvoiceLine(ledger=r["ledger"], description=r["description"],
                                                              amount=round(r["amount"] / (1 + r["gst_rate"] / 100), 2), gst_rate=r["gst_rate"])])
                out = post_invoice_entry(db, user, req)
                if out.get("queued"):
                    raise _err(409, "Tally Prime could not be reached, so the invoice was only saved in Pending. Post it from there, then use Settle deposits.")
                posted_doc = out.get("invoice_no") or r["ref"]
                rec = rc.receive_line(db, user, recon, lid, out.get("customer") or r["party"], posted_doc, "", r["writeoff"], r["roundoff"])
                done.append({"line_id": lid, "direction": "in", "party": r["party"], "doc": posted_doc, "amount": r["amount"], "voucher_no": rec.get("voucher_no")})
                items["in"].append({"line_id": lid, "vch_type": rec.get("vch_type") or "Receipt", "amount": r["amount"], "party": r["party"], "date": r["date"],
                                    "voucher_no": rec.get("voucher_no") or "", "document": f"Invoice {posted_doc}",
                                    "doc": {"kind": "invoice", "party": out.get("customer") or r["party"], "ref": posted_doc}})
            else:
                body: Dict[str, Any] = {"company": recon.company, "vendor": r["party"], "ref": r["ref"], "date": r["doc_date"], "amount": r["total"],
                                        "item": r["item"], "group": r["group"]}
                if r["gst_amount"]:
                    body.update(gst_amount=r["gst_amount"], gst_kind=r["gst_kind"])
                if r["new_party"]:
                    body["vendor_group"] = "Sundry Creditors"
                if r["tds"] in ("not applicable", "exempt", "deduct"):
                    mode = {"not applicable": "NOT_APPLICABLE", "exempt": "EXEMPT", "deduct": "DEDUCT"}[r["tds"]]
                    t: Dict[str, Any] = {"mode": mode, "reference": r["tds_reason"]}
                    if mode in ("EXEMPT", "DEDUCT"):
                        sec = next((x for x in tds_sections(db) if tpl.section_code(x.schedule, x.serial).lower() == r["tds_section"].lower()), None)
                        t["section_id"] = sec.id if sec else None
                        if mode == "DEDUCT" and r.get("tds_rate") is not None and sec is not None and sec.rate_type == "IN_FORCE":
                            t["typed_rate"] = r["tds_rate"]
                        if r["gst_amount"]:
                            t["gst_kind"] = r["gst_kind"]
                    body["tds"] = t
                out = post_bill(db, user, BillCreateRequest.model_validate(body))
                if out.get("queued"):
                    raise _err(409, "Tally Prime could not be reached, so the bill was only saved in Pending. Post it from there, then use Settle payments.")
                posted_doc = r["ref"]
                rec = rc.pay_line(db, user, recon, lid, r["party"], posted_doc, "")
                done.append({"line_id": lid, "direction": "out", "party": r["party"], "doc": posted_doc, "amount": r["amount"], "voucher_no": rec.get("voucher_no")})
                items["out"].append({"line_id": lid, "vch_type": rec.get("vch_type") or "Payment", "amount": r["amount"], "party": r["party"], "date": r["date"],
                                     "voucher_no": rec.get("voucher_no") or "", "document": f"Bill {posted_doc}",
                                     "doc": {"kind": "bill", "party": r["party"], "ref": posted_doc, "tag": out.get("tally_id")}})
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get("message") or str(exc.detail)
            failed.append({"line_id": lid, "direction": direction, "party": r["party"], "doc": posted_doc or r["ref"], "message":
                           (f"The {'invoice' if direction == 'in' else 'bill'} {posted_doc} is in Tally, but its {'Receipt' if direction == 'in' else 'Payment'} was not posted: "
                            f"{detail} Use Settle {'deposits' if direction == 'in' else 'payments'} for this line." if posted_doc else detail)})
    batches = {}
    if items["in"]:
        batches["in"] = rc._record_batch(db, user, recon, "invoices and receipts", "in", items["in"])
    if items["out"]:
        batches["out"] = rc._record_batch(db, user, recon, "bills and payments", "out", items["out"])
    rc._audit(user, "BANK_IMPORT_POSTED", recon, f"{len(done)} bank line(s) posted from the filled template ({len(items['in'])} invoices + receipts, "
              f"{len(items['out'])} bills + payments); {len(failed)} not posted")
    return {"done": done, "failed": failed, "batches": batches, "counts": chk["counts"]}
