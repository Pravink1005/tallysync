"""Add Invoice (customers): numbering, optional GST, and the Tally ledgers it needs.

* Number: INV/<financial year>/001, the next after the highest such number in Tally and the
  last one TallyFlow gave out (a number is never given twice); the user can type their own.
* GST is optional: CGST + SGST (same state) or IGST (other state) at 5 / 12 / 18 / 28 %.
  Your Tally ledgers are used when their names say CGST / SGST / IGST (output ones first),
  otherwise "Output CGST" etc. are created under Duties & Taxes.
"""

from __future__ import annotations

import json
import re
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.models import AppSetting

GST_RATES = (5.0, 12.0, 18.0, 28.0)
PREFIX = "INV"


def financial_year(d: str) -> str:
    """'2026-27' for any date from 1 April 2026 to 31 March 2027 (d = YYYY-MM-DD)."""
    y, m = int(d[:4]), int(d[5:7])
    start = y if m >= 4 else y - 1
    return f"{start}-{str(start + 1)[2:]}"


def series(d: str, prefix: str = PREFIX) -> str:
    return f"{prefix}/{financial_year(d)}/"


def _prefix_key(company: str) -> str:
    return f"invoice_prefix|{company.strip().lower()}"


def get_prefix(db: Session, company: str) -> str:
    row = db.get(AppSetting, _prefix_key(company))
    try:
        return (json.loads(row.value).get("prefix") or PREFIX) if row else PREFIX
    except (TypeError, ValueError):
        return PREFIX


def clean_prefix(prefix: str) -> str:
    p = re.sub(r"[^A-Za-z0-9-]", "", (prefix or "").strip().strip("/"))[:12]
    if not p:
        raise ValueError("The prefix needs letters or numbers (e.g. INV or SK).")
    return p


def save_prefix(db: Session, company: str, prefix: str) -> str:
    p = clean_prefix(prefix)
    row = db.get(AppSetting, _prefix_key(company))
    if row is None:
        row = AppSetting(key=_prefix_key(company), value="{}")
        db.add(row)
    row.value = json.dumps({"prefix": p})
    db.commit()
    return p


def _key(company: str, prefix: str) -> str:
    return f"invoice_counter|{company.strip().lower()}|{prefix}"


def highest(refs: Iterable[str], prefix: str) -> int:
    pat = re.compile(re.escape(prefix) + r"(\d+)$", re.IGNORECASE)
    nums = [int(m.group(1)) for r in refs if (m := pat.match(str(r or "").strip()))]
    return max(nums, default=0)


def next_number(db: Session, company: str, d: str, refs_in_tally: Iterable[str]) -> str:
    prefix = series(d, get_prefix(db, company))
    row = db.get(AppSetting, _key(company, prefix))
    last = int(json.loads(row.value).get("last", 0)) if row else 0
    return f"{prefix}{max(last, highest(refs_in_tally, prefix)) + 1:03d}"


def remember_number(db: Session, company: str, invoice_no: str) -> None:
    """Keep the highest number given out per series, so a deleted invoice's number is not reused."""
    m = re.match(r"^(.*/)(\d+)$", invoice_no.strip())
    if not m:
        return
    prefix, n = m.group(1), int(m.group(2))
    row = db.get(AppSetting, _key(company, prefix))
    last = int(json.loads(row.value).get("last", 0)) if row else 0
    if n > last:
        if row is None:
            row = AppSetting(key=_key(company, prefix), value="{}")
            db.add(row)
        row.value = json.dumps({"last": n})
        db.commit()


def gst_lines(taxable: float, rate: float, kind: str) -> List[Tuple[str, float]]:
    """[('CGST', x), ('SGST', x)] for the same state, [('IGST', y)] for another state."""
    if kind == "inter":
        return [("IGST", round(taxable * rate / 100, 2))]
    half = round(taxable * rate / 200, 2)
    return [("CGST", half), ("SGST", half)]


def tax_ledger(kind: str, existing: List[str]) -> Tuple[str, bool]:
    """(ledger name, is new) for CGST / SGST / IGST: an 'output' one first, then any with the name."""
    k = kind.lower()
    named = [n for n in existing if k in n.lower()]
    output = [n for n in named if "output" in n.lower()]
    pick = (output or [n for n in named if "input" not in n.lower()] or [None])[0]
    return (pick, False) if pick else (f"Output {kind.upper()}", True)


def invoice_refs(per_customer: Dict[str, List[dict]]) -> List[str]:
    """Every sales invoice number already in Tally (voucher reference and bill names)."""
    refs: List[str] = []
    for txs in per_customer.values():
        for t in txs or []:
            if float(t.get("bill_amount") or 0) > 0:
                refs.append(str(t.get("ref") or ""))
                refs += [str(a.get("name") or "") for a in t.get("allocations") or []]
    return [r for r in refs if r]


def norm(s: Optional[str]) -> str:
    return " ".join(str(s or "").split()).lower()
