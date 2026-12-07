"""Read a bank statement file (any Indian bank's Excel / CSV / "xls" web page) into clean lines.

1. open the file: .xlsx, CSV (any delimiter), or an ".xls" that is really an HTML table (ICICI, SBI);
2. find the header row in the first 40 rows (a date word and an amount word) and map the columns by their names
   (or use the mapping the user saved for this bank ledger);
3. read every row with a date and an amount; title rows, page headers, "Opening balance", totals are skipped and counted;
4. check: dates inside the chosen period, the running balance adds up line by line, the opening balance.
Nothing is saved here; services/bank_recon.py stores the lines.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from backend.app.services.excel_import import parse_amount, parse_date

# meaning -> words that name it in the bank's file (lower case, compared without dots / spaces at the ends)
NAMES: Dict[str, List[str]] = {
    "date": ["txn date", "tran date", "transaction date", "date", "posting date", "trans date", "value date"],
    "value_date": ["value date", "value dt", "valuedate"],
    "narration": ["narration", "description", "particulars", "remarks", "transaction remarks", "transaction details", "details",
                  "transaction particulars"],
    "ref": ["chq./ref.no.", "chq/ref no", "chq / ref no", "chq./ref.no", "cheque no", "cheque number", "chq no", "chqno",
            "ref no./cheque no.", "ref no", "reference", "reference no", "utr", "utr no", "instrument no", "transaction id", "ref no./cheque no"],
    "out": ["withdrawal amt.", "withdrawal amt", "withdrawal", "withdrawals", "withdrawal amount", "debit", "debit amount", "dr", "dr amount",
            "paid out", "debit(inr)", "withdrawal (dr)"],
    "in": ["deposit amt.", "deposit amt", "deposit", "deposits", "deposit amount", "credit", "credit amount", "cr", "cr amount",
           "paid in", "credit(inr)", "deposit (cr)"],
    "amount": ["amount", "transaction amount", "amount(inr)", "txn amount"],
    "drcr": ["dr/cr", "cr/dr", "dr / cr", "type", "debit/credit", "txn type"],
    "balance": ["closing balance", "balance", "running balance", "available balance", "balance(inr)", "bal"],
}
MEANINGS = list(NAMES)


def _clean(h: Any) -> str:
    return " ".join(str(h or "").replace("\n", " ").split()).strip().strip(":").lower()


# ----------------------------------------------------------------------------- opening the file

class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: List[List[str]] = []
        self._row: Optional[List[str]] = None
        self._cell: Optional[List[str]] = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def open_rows(content: bytes, file_name: str = "") -> List[List[Any]]:
    """All rows of the file's first sheet / table as lists of cell values."""
    head = content[:8]
    if head.startswith(b"PK"):                                   # .xlsx
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        except Exception:
            raise HTTPException(422, "This Excel file could not be opened. Save it again as .xlsx and upload it.")
        best: List[List[Any]] = []
        for ws in wb.worksheets:                                 # the sheet with the most rows is the statement
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            if len(rows) > len(best):
                best = rows
        return best
    if head.startswith(b"\xd0\xcf\x11\xe0"):                     # an old binary .xls
        raise HTTPException(422, "This is an old Excel 97-2003 (.xls) file. Open it in Excel and save it as .xlsx "
                                 "(File > Save As > Excel Workbook), or download the statement as CSV, then upload again.")
    text = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise HTTPException(422, "This file could not be read. Download the statement as Excel (.xlsx) or CSV.")
    if "<table" in text.lower():                                  # an ".xls" that is really a web page
        p = _Tables()
        p.feed(text)
        if p.rows:
            return p.rows
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(io.StringIO(text), dialect)]


# ----------------------------------------------------------------------------- finding the columns

def _squash(t: Any) -> str:
    """A column name without dots and spaces: 'Chq. No.' and 'chq no' and 'CHQ.NO' are the same."""
    return re.sub(r"[.\s]+", "", _clean(t))


def _match(cell: Any, meaning: str) -> bool:
    c = _squash(cell)
    return bool(c) and any(c == _squash(n) for n in NAMES[meaning])


def find_header(rows: List[List[Any]]) -> Tuple[int, Dict[str, int]]:
    """(header row index, {meaning: column}) from the names in the first 40 rows; (-1, {}) when not found."""
    best = (-1, {}, 0)
    for i, row in enumerate(rows[:40]):
        m: Dict[str, int] = {}
        for j, cell in enumerate(row):
            for meaning in MEANINGS:
                if meaning not in m and _match(cell, meaning):
                    if meaning == "date" and _match(cell, "value_date") and "date" not in m:
                        m.setdefault("value_date", j)              # "Value Date" next to "Txn Date": keep both
                        continue
                    m[meaning] = j
                    break
        if "value_date" in m and "date" not in m:
            m["date"] = m.pop("value_date")
        money = ("out" in m and "in" in m) or "amount" in m
        score = len(m) + (5 if "date" in m and money else 0)
        if score > best[2]:
            best = (i, m, score)
    i, m, _s = best
    if i < 0 or "date" not in m or not (("out" in m and "in" in m) or "amount" in m):
        return -1, {}
    return i, m


# ----------------------------------------------------------------------------- reading the lines

def _money_and_side(v: Any) -> Tuple[Optional[float], str]:
    """An amount cell that may say Cr / Dr after the number: (amount, 'cr' | 'dr' | '')."""
    if v is None:
        return None, ""
    if isinstance(v, (int, float)):
        return float(v), ""
    t = str(v).strip()
    side = ""
    m = re.search(r"\b(cr|dr)\.?$", t, re.I)
    if m:
        side = m.group(1).lower()
        t = t[:m.start()].strip()
    t = t.strip("()") if t.startswith("(") and t.endswith(")") else t
    a, _why = parse_amount(t)
    return a, side


def _date(v: Any) -> Optional[str]:
    iso, _doubt, _why = parse_date(v)
    if iso:
        return iso
    if isinstance(v, str):                                       # "01 Nov 2026", "01-11-26", "1/11/26 10:42"
        t = v.strip().split(" ")[0] if re.match(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\s", v.strip()) else v.strip()
        for fmt in ("%d %b %Y", "%d-%b-%y", "%d %b %y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y"):
            try:
                return datetime.strptime(t, fmt).date().isoformat()
            except ValueError:
                pass
        iso, _d, _w = parse_date(t)
        return iso
    return None


def read(content: bytes, file_name: str = "", mapping: Optional[Dict[str, int]] = None,
         period: Optional[Tuple[str, str]] = None) -> Dict[str, Any]:
    """Read the statement. Returns lines, the columns used, what was skipped, and the checks."""
    rows = open_rows(content, file_name)
    if not rows:
        raise HTTPException(422, "The file is empty.")
    hi, found = find_header(rows)
    m = dict(mapping) if mapping else found
    if hi < 0 and mapping:
        hi = 0
    if hi < 0 or "date" not in m or not (("out" in m and "in" in m) or "amount" in m):
        raise HTTPException(422, "TallyFlow could not find the date and amount columns in this file. Choose them by hand "
                                 "(the column check), or download the statement again as Excel / CSV.")
    headers = [str(c or "").strip() for c in (rows[hi] if hi < len(rows) else [])]
    lines: List[Dict[str, Any]] = []
    skipped = 0
    cell = lambda r, k: (r[m[k]] if k in m and m[k] < len(r) else None)  # noqa: E731
    for n, r in enumerate(rows[hi + 1:], start=hi + 2):
        d = _date(cell(r, "date"))
        if not d:
            skipped += 1
            continue
        if "amount" in m and not ("out" in m and "in" in m):
            amt, side = _money_and_side(cell(r, "amount"))
            dc = _clean(cell(r, "drcr"))
            if amt is None:
                skipped += 1
                continue
            is_out = side == "dr" or dc.startswith("d") or dc in ("withdrawal", "debit") or (amt < 0 and not side and not dc)
            out_amt, in_amt = (abs(amt), 0.0) if is_out else (0.0, abs(amt))
        else:
            o, _s1 = _money_and_side(cell(r, "out"))
            i, _s2 = _money_and_side(cell(r, "in"))
            out_amt, in_amt = abs(o or 0.0), abs(i or 0.0)
        if out_amt < 0.005 and in_amt < 0.005:
            skipped += 1
            continue
        bal, bside = _money_and_side(cell(r, "balance"))
        if bal is not None and bside == "dr":
            bal = -abs(bal)                                     # an overdrawn balance
        narration = " ".join(str(cell(r, "narration") or "").split())
        ref = str(cell(r, "ref") or "").strip()
        if ref.endswith(".0") and ref[:-2].isdigit():
            ref = ref[:-2]                                       # a cheque number read as a number
        lines.append({"row": n, "date": d, "value_date": _date(cell(r, "value_date")) if "value_date" in m else None,
                      "narration": narration, "ref": "" if ref in ("0", "-") else ref,
                      "out": round(out_amt, 2), "in": round(in_amt, 2), "balance": None if bal is None else round(bal, 2)})
    if not lines:
        raise HTTPException(422, "No transactions were found in this file (no row with a date and an amount).")
    if len(lines) > 1 and lines[0]["date"] > lines[-1]["date"]:
        lines.reverse()                                          # newest first in the file: read oldest first
    checks = _checks(lines, period)
    return {"lines": lines, "header_row": hi + 1, "headers": headers, "mapping": m, "found_mapping": found, "skipped": skipped, **checks}


def _checks(lines: List[Dict[str, Any]], period: Optional[Tuple[str, str]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"first_date": lines[0]["date"], "last_date": lines[-1]["date"], "problems": [], "balance_ok": None,
                           "opening": None, "closing": None}
    with_bal = [x for x in lines if x["balance"] is not None]
    if with_bal and len(with_bal) == len(lines):
        f = lines[0]
        out["opening"] = round(f["balance"] - f["in"] + f["out"], 2)
        out["closing"] = lines[-1]["balance"]
        prev = out["opening"]
        out["balance_ok"] = True
        for x in lines:
            if abs(prev + x["in"] - x["out"] - x["balance"]) > 0.011:
                out["balance_ok"] = False
                out["problems"].append(f"The running balance does not add up at row {x['row']} ({x['date']}): "
                                       f"{prev:,.2f} + {x['in']:,.2f} - {x['out']:,.2f} is not {x['balance']:,.2f}. "
                                       "A row may be missing; download the statement again.")
                break
            prev = x["balance"]
    if period:
        outside = [x for x in lines if not (period[0] <= x["date"] <= period[1])]
        if outside:
            out["problems"].append(f"{len(outside)} line(s) are outside {period[0]} to {period[1]} (first: row {outside[0]['row']}, "
                                   f"{outside[0]['date']}). They are left out; check you chose the right month.")
            out["outside"] = len(outside)
    return out


def dup_keys(company: str, ledger: str, lines: List[Dict[str, Any]]) -> List[str]:
    """A key per line that is the same when the same statement (or an overlapping one) is uploaded again;
    two identical lines on one day (two UPI of Rs. 500) get different keys by their order that day."""
    seen: Dict[str, int] = {}
    keys = []
    for x in lines:
        base = "|".join([company.strip().lower(), ledger.strip().lower(), x["date"], f"{x['out']:.2f}", f"{x['in']:.2f}",
                         re.sub(r"\s+", " ", x["narration"].lower()).strip()[:120]])
        seen[base] = seen.get(base, 0) + 1
        keys.append(hashlib.sha256(f"{base}|{seen[base]}".encode("utf-8")).hexdigest()[:40])
    return keys


def to_dict_mapping(m: Dict[str, int], headers: List[str]) -> Dict[str, str]:
    return {k: (headers[v] if 0 <= v < len(headers) else f"column {v + 1}") for k, v in m.items()}


def today() -> str:
    return date.today().isoformat()
