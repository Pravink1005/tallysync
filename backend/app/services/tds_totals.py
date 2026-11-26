"""A PAN's running totals for the tax year: what has been paid under a section and how much TDS has been deducted.

The yearly limits (Rs. 1,00,000, Rs. 50,000 ...) are about the payee's WHOLE year, so TallyFlow's own register is not
enough: bills entered directly in Tally, or before TallyFlow was used, count too. This module therefore reads the supplier
ledgers' vouchers from Tally and puts them together with the register:

  * a Tally bill that has a TallyFlow TDS record (found by the TF- tag in its narration, else by supplier + bill number)
    is counted from the RECORD, which knows the base before GST and the section;
  * a Tally bill with no record is counted at its credited amount plus any TDS credited in the same voucher. Its GST is
    not known, so it is counted in full; the answer says so;
  * a record still waiting for Tally (saved offline) is counted from the register;
  * a posted record whose bill is no longer in Tally (deleted there) is NOT counted, and the answer says so.

If Tally cannot be read, the register alone is used and the answer is flagged incomplete.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from backend.app.models import TdsEntry, VendorTaxProfile
from backend.app.services import tds_engine

LIVE = ("posted", "pending")
COUNTED = (tds_engine.DEDUCTED, tds_engine.BELOW_THRESHOLD)
TAG_RE = re.compile(r"\[(TF-[0-9A-Fa-f]{8})\]")

FALLBACK_NOTE = ("Tally Prime could not be read ({why}), so the totals count only bills entered through TallyFlow. "
                 "Bills entered directly in Tally are not included; check the yearly limits before relying on this.")


def group_key(pan: Optional[str], supplier: str) -> str:
    return pan if pan else "name:" + (supplier or "").strip().lower()


def _norm(ref: Any) -> str:
    return "".join(str(ref or "").split()).lower()


@dataclass
class Totals:
    base: float
    tds: float
    month: float
    complete: bool
    note: str = ""                                   # shown when `complete` is False
    warnings: List[str] = field(default_factory=list)  # how the totals were put together (always shown)
    detail: Dict[str, Any] = field(default_factory=dict)


def tax_year_window(d: date) -> tuple[str, str]:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}0401", f"{y + 1}0331"


def linked_names(db: Session, company: str, supplier: str, pan: Optional[str]) -> List[str]:
    """Every supplier name of this company that carries the PAN (the PAN is what the limits are about)."""
    names = [supplier.strip()]
    if pan:
        for p in db.query(VendorTaxProfile).filter(VendorTaxProfile.company == company, VendorTaxProfile.pan == pan).all():
            if p.supplier.strip().lower() not in {n.lower() for n in names}:
                names.append(p.supplier.strip())
    return names


def tds_credit(tx: Dict[str, Any], party: str) -> float:
    """TDS credited in the same Tally voucher (a ledger with 'TDS' in its name, credit side), 0 if the voucher has none."""
    total = 0.0
    for name, amt in tx.get("ledger_amounts") or []:
        n = str(name).lower()
        if "tds" in n and n != party.lower() and float(amt) > 0:
            total += float(amt)
    return round(total, 2)


def _money(v: float) -> str:
    return tds_engine.money(round(v, 2))


def compute(db: Session, company: str, supplier: str, pan: Optional[str], section_id: Optional[int], bill_date: date,
            exclude_ids: Iterable[str] = (), fetch=None) -> Totals:
    ty = tds_engine.tax_year(bill_date)
    start, end = tax_year_window(bill_date)
    month = bill_date.strftime("%Y%m")
    key = group_key(pan, supplier)
    skip = set(exclude_ids)

    entries: List[TdsEntry] = db.query(TdsEntry).filter(TdsEntry.company == company, TdsEntry.group_key == key,
                                                        TdsEntry.tax_year == ty, TdsEntry.status.in_(LIVE)).all()
    counted = [e for e in entries if e.id not in skip and e.outcome in COUNTED and e.section_id == section_id]

    def reg_month(e: TdsEntry) -> bool:
        return (e.bill_date or "").replace("-", "")[:6] == month

    names = linked_names(db, company, supplier, pan)
    try:
        if fetch is None:
            from backend.app.services import tally_gateway
            fetch = tally_gateway.fetch_supplier_vouchers_for_tds
        data = fetch(company, names)
    except Exception as exc:  # noqa: BLE001 - offline, company not open, anything: fall back, never block the bill
        why = "it is offline" if isinstance(exc, ConnectionError) else (str(getattr(exc, "detail", "") or exc) or type(exc).__name__)
        note = FALLBACK_NOTE.format(why=why)
        return Totals(base=sum(e.base_amount for e in counted), tds=sum(e.tds_amount for e in counted),
                      month=sum(e.base_amount for e in counted if reg_month(e)), complete=False, note=note,
                      detail={"source": "register", "tally_read": False, "reason": why, "names": names,
                              "register_counted": len(counted), "external": [], "missing": []})

    by_tag = {e.voucher_tag: e for e in entries if e.voucher_tag}
    by_ref = {(e.supplier.strip().lower(), _norm(e.invoice_no)): e for e in entries if e.invoice_no}
    matched: set = set()
    external: List[Dict[str, Any]] = []
    for name, txs in (data or {}).items():
        for t in txs or []:
            if t.get("is_opening") or t.get("is_note"):
                continue
            amt = float(t.get("bill_amount") or 0)
            d = str(t.get("date") or "")
            if amt <= 0 or not (len(d) == 8 and d.isdigit()) or not (start <= d <= end):
                continue
            m = TAG_RE.search(t.get("narration") or "")
            alloc = (t.get("allocations") or [{}])[0].get("name") if t.get("allocations") else ""
            e = (by_tag.get(m.group(1).upper()) if m else None) or by_ref.get((name.strip().lower(), _norm(t.get("ref") or alloc)))
            if e is not None:
                matched.add(e.id)
                continue
            tc = tds_credit(t, name)
            external.append({"ref": t.get("ref") or alloc or t.get("voucher_no") or "", "date": d, "supplier": name,
                             "credited": round(amt, 2), "tds": tc, "amount": round(amt + tc, 2)})

    base = tds = mth = 0.0
    missing: List[TdsEntry] = []
    used = 0
    for e in counted:
        if e.status == "pending" or e.id in matched:
            base, tds, used = base + e.base_amount, tds + e.tds_amount, used + 1
            mth += e.base_amount if reg_month(e) else 0.0
        else:
            missing.append(e)
    for x in external:
        base, tds = base + x["amount"], tds + x["tds"]
        mth += x["amount"] if x["date"][:6] == month else 0.0

    warnings: List[str] = []
    if external:
        shown = ", ".join(f"#{x['ref'] or '?'} {_money(x['amount'])}" for x in external[:5]) + (" ..." if len(external) > 5 else "")
        warnings.append(f"{len(external)} bill(s) of this PAN in {ty} were entered directly in Tally, not through TallyFlow ({shown}). "
                        "They are counted at their full amount, so any GST on them is included.")
    if missing:
        shown = ", ".join(f"#{e.invoice_no}" for e in missing[:5])
        warnings.append(f"{len(missing)} TallyFlow TDS record(s) of this PAN have no matching bill in Tally ({shown}); "
                        "they may have been deleted there and are not counted.")
    return Totals(base=round(base, 2), tds=round(tds, 2), month=round(mth, 2), complete=True, warnings=warnings,
                  detail={"source": "tally+register", "tally_read": True, "names": names, "register_counted": used,
                          "external": external, "missing": [{"ref": e.invoice_no, "amount": e.base_amount} for e in missing]})
