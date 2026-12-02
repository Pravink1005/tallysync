"""Pay a month's GST from the GST page: how much input credit is used against the output tax, how much is paid in cash,
and how much credit is carried to the next month. Then post it to Tally the way it is done by hand:

    Journal (set-off):  Dr Output GST ledgers   Cr Input GST ledgers   (credit used)
    Payment (cash):     Dr Output GST ledgers   Cr Bank                (the challan)

Order of using credit (section 49 and Rule 88A of the CGST Act / Rules):
  1. IGST credit pays IGST first, then CGST and SGST. All IGST credit is used before any CGST or SGST credit.
  2. CGST credit pays CGST, then IGST.     3. SGST credit pays SGST, then IGST.
  CGST credit never pays SGST and SGST credit never pays CGST.

Figures are per GST ledger, from the month's vouchers in Tally (GST payments and set-offs themselves are left out),
plus credit carried forward from the month before (from TallyFlow's last GST payment, or typed by the user).
All money is worked in paise so the journal always balances.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.models import GstPayment
from backend.app.services.gst_summary import classify, gst_head

HEADS = ("IGST", "CGST", "SGST")


def _p(x: float) -> int:
    return int(round(float(x or 0) * 100))


def _r(p: int) -> float:
    return round(p / 100.0, 2)


def month_label(month: str) -> str:
    return f"{date(int(month[:4]), int(month[5:7]), 1):%b %Y}"


def month_range(month: str) -> Tuple[str, str]:
    y, m = int(month[:4]), int(month[5:7])
    nxt = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return f"{month}-01", date.fromordinal(nxt.toordinal() - 1).isoformat()


def due_date(month: str) -> str:
    """GSTR-3B for monthly filers: the 20th of the next month (quarterly filers differ; confirm with the CA)."""
    y, m = int(month[:4]), int(month[5:7])
    return date(y + (m == 12), 1 if m == 12 else m + 1, 20).isoformat()


def ledger_balances(vouchers: Iterable[Dict[str, Any]], parties: Iterable[str]) -> Dict[str, Dict[str, List[List[Any]]]]:
    """Each GST ledger's net for the month: a credit balance is tax to pay (output), a debit balance is credit (input).
    {"output": {head: [[ledger, paise]]}, "input": {head: [[ledger, paise]]}}."""
    party_set = {p.strip().lower() for p in parties if p}
    net: Dict[str, int] = {}
    for v in vouchers:
        c = classify(v, party_set)
        if c is None or c["settlement"]:
            continue
        for n, a in v["lines"]:
            if gst_head(n):
                net[n] = net.get(n, 0) + _p(a)          # credit is positive in Tally's export
    out: Dict[str, Dict[str, List[List[Any]]]] = {"output": {h: [] for h in HEADS}, "input": {h: [] for h in HEADS}}
    for n in sorted(net, key=str.lower):
        h = gst_head(n)
        if net[n] > 0:
            out["output"][h].append([n, net[n]])
        elif net[n] < 0:
            out["input"][h].append([n, -net[n]])
    return out


def set_off(liab: Dict[str, int], credit: Dict[str, int]) -> Tuple[List[Tuple[str, str, int]], Dict[str, int], Dict[str, int]]:
    """Use credit against tax in the order the law sets. Returns ([(credit head, tax head, paise)], cash by head, carry by head)."""
    L, C = dict(liab), dict(credit)
    uses: List[Tuple[str, str, int]] = []

    def use(c: str, l: str, amt: int) -> None:
        if amt > 0:
            uses.append((c, l, amt))
            C[c] -= amt
            L[l] -= amt

    use("IGST", "IGST", min(C["IGST"], L["IGST"]))
    for h in ("CGST", "SGST"):                        # IGST credit first where the head's own credit falls short
        use("IGST", h, min(C["IGST"], max(0, L[h] - C[h])))
    for h in ("CGST", "SGST"):                        # all IGST credit is used before CGST / SGST credit
        use("IGST", h, min(C["IGST"], L[h]))
    use("CGST", "CGST", min(C["CGST"], L["CGST"]))
    use("SGST", "SGST", min(C["SGST"], L["SGST"]))
    use("CGST", "IGST", min(C["CGST"], L["IGST"]))
    use("SGST", "IGST", min(C["SGST"], L["IGST"]))
    return uses, {h: max(0, L[h]) for h in HEADS}, {h: max(0, C[h]) for h in HEADS}


def _take(pool: List[List[Any]], amt: int) -> List[Tuple[str, int]]:
    """Take `amt` paise from a list of [ledger, paise left], in order."""
    got = []
    for row in pool:
        if amt <= 0:
            break
        x = min(row[1], amt)
        if x > 0:
            got.append((row[0], x))
            row[1] -= x
            amt -= x
    return got


def _merge(lines: List[Tuple[str, int]]) -> List[List[Any]]:
    out: Dict[str, int] = {}
    for n, x in lines:
        out[n] = out.get(n, 0) + x
    return [[n, _r(x)] for n, x in out.items() if x > 0]


def previous(db: Session, company: str, month: str) -> Optional[GstPayment]:
    return (db.query(GstPayment).filter(GstPayment.company == company, GstPayment.month < month)
            .order_by(GstPayment.month.desc()).first())


def paid_row(db: Session, company: str, month: str) -> Optional[GstPayment]:
    return db.query(GstPayment).filter(GstPayment.company == company, GstPayment.month == month).first()


def plan(db: Session, company: str, month: str, vouchers: Iterable[Dict[str, Any]], parties: Iterable[str],
         tax_ledgers: Iterable[str], opening: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    bal = ledger_balances(vouchers, parties)
    prev = previous(db, company, month)
    prev_plan = json.loads(prev.plan or "{}") if prev else {}
    if opening is None:
        carried = json.loads(prev.carry or "{}") if prev else {}
        opening = {h: float(carried.get(h) or 0) for h in HEADS}
        opening_from = prev.month if prev else None
    else:
        opening_from = "typed"
    open_p = {h: max(0, _p(opening.get(h) or 0)) for h in HEADS}

    problems: List[str] = []
    carry_ledgers: Dict[str, Optional[str]] = {}
    tax_list = [t for t in tax_ledgers if t]
    for h in HEADS:
        name = (bal["input"][h][0][0] if bal["input"][h] else None) or (prev_plan.get("carry_ledgers") or {}).get(h) \
            or next((t for t in tax_list if gst_head(t) == h and "input" in t.lower()), None)
        carry_ledgers[h] = name
        if open_p[h] and not name:
            problems.append(f"There is {h} credit carried forward but no Input {h} ledger in Tally to take it from. Create the ledger, or clear the {h} credit.")

    liab = {h: sum(x for _n, x in bal["output"][h]) for h in HEADS}
    month_credit = {h: sum(x for _n, x in bal["input"][h]) for h in HEADS}
    credit = {h: month_credit[h] + open_p[h] for h in HEADS}
    uses, cash, carry = set_off(liab, credit)

    out_pool = {h: [[n, x] for n, x in bal["output"][h]] for h in HEADS}
    in_pool = {h: ([[carry_ledgers[h], open_p[h]]] if open_p[h] and carry_ledgers[h] else []) + [[n, x] for n, x in bal["input"][h]] for h in HEADS}
    j_dr: List[Tuple[str, int]] = []
    j_cr: List[Tuple[str, int]] = []
    for c, l, amt in uses:
        j_dr += _take(out_pool[l], amt)
        j_cr += _take(in_pool[c], amt)
    p_dr: List[Tuple[str, int]] = []
    for h in HEADS:
        p_dr += _take(out_pool[h], cash[h])

    heads = []
    for h in HEADS:
        heads.append({"head": h, "output": _r(liab[h]), "input": _r(month_credit[h]), "opening": _r(open_p[h]), "credit": _r(credit[h]),
                      "paid_by_credit": _r(sum(a for _c, l, a in uses if l == h)),
                      "credit_used": _r(sum(a for c, _l, a in uses if c == h)),
                      "cash": _r(cash[h]), "carry": _r(carry[h])})
    total_used = sum(a for _c, _l, a in uses)
    row = paid_row(db, company, month)
    return {
        "company": company, "month": month, "label": month_label(month), "due_date": due_date(month),
        "heads": heads, "setoff": [{"credit": c, "tax": l, "amount": _r(a)} for c, l, a in uses],
        "totals": {"output": _r(sum(liab.values())), "credit": _r(sum(credit.values())), "credit_used": _r(total_used),
                   "cash": _r(sum(cash.values())), "carry": _r(sum(carry.values()))},
        "opening": {h: _r(open_p[h]) for h in HEADS}, "opening_from": opening_from,
        "journal": {"dr": _merge(j_dr), "cr": _merge(j_cr)}, "payment": {"dr": _merge(p_dr)},
        "carry_ledgers": carry_ledgers, "ledgers": {k: {h: [[n, _r(x)] for n, x in v[h]] for h in HEADS} for k, v in bal.items()},
        "problems": problems,
        "paid": None if not row else {"challan_no": row.challan_no, "bank_account": row.bank_account, "paid_on": row.paid_on, "cash": row.cash,
                                      "journal_id": row.journal_id, "payment_id": row.payment_id, "paid_by": row.paid_by,
                                      "later_paid": bool(db.query(GstPayment).filter(GstPayment.company == company, GstPayment.month > month).first())},
    }


def pay(db: Session, company: str, month: str, p: Dict[str, Any], bank: str, paid_on: str, challan_no: str, user: Any) -> Dict[str, Any]:
    """Post the plan `p` (from `plan`) to Tally and record the month as paid."""
    from fastapi import HTTPException
    from backend.app.services import tally_gateway
    label = p["label"]
    if p["paid"]:
        raise HTTPException(409, f"The GST of {label} is already paid" + (f" (challan {p['paid']['challan_no']})." if p["paid"]["challan_no"] else "."))
    if p["problems"]:
        raise HTTPException(422, p["problems"][0])
    later = db.query(GstPayment).filter(GstPayment.company == company, GstPayment.month > month).order_by(GstPayment.month).first()
    if later:
        raise HTTPException(409, f"The GST of {month_label(later.month)} is already paid. Pay the months in order: undo {month_label(later.month)} first.")
    cash = p["totals"]["cash"]
    if cash > 0:
        if not (bank or "").strip():
            raise HTTPException(422, "Choose the bank the GST challan was paid from.")
        if len((challan_no or "").strip()) < 5:
            raise HTTPException(422, "Type the challan number (CPIN, or the CIN after paying) from the GST challan.")
    first, _last = month_range(month)
    if (paid_on or "") < first:
        raise HTTPException(422, f"The payment date cannot be before {label}.")
    journal_id = payment_id = None
    if p["journal"]["dr"] or p["payment"]["dr"]:
        ok, msg, res = tally_gateway.pay_gst_transaction(company, paid_on, p["journal"]["dr"], p["journal"]["cr"], p["payment"]["dr"],
                                                         (bank or "").strip(), (challan_no or "").strip(), label, user.username, user.role)
        if not ok:
            raise HTTPException(400, msg)
        journal_id, payment_id = res.get("journal_id"), res.get("payment_id")
    keep = {k: p[k] for k in ("heads", "setoff", "totals", "opening", "journal", "payment", "carry_ledgers")}
    db.add(GstPayment(company=company, month=month, plan=json.dumps(keep), cash=cash, carry=json.dumps({h["head"]: h["carry"] for h in p["heads"]}),
                      challan_no=(challan_no or "").strip() or None if cash > 0 else None, bank_account=(bank or "").strip() or None if cash > 0 else None,
                      paid_on=paid_on, journal_id=str(journal_id) if journal_id else None, payment_id=str(payment_id) if payment_id else None,
                      paid_by=user.username))
    db.commit()
    if cash > 0:
        msg = f"GST of {label}: Rs. {cash:,.2f} paid from {bank}" + (f" and Rs. {p['totals']['credit_used']:,.2f} set off from input credit" if p["totals"]["credit_used"] else "") + ", posted to Tally."
    elif p["totals"]["credit_used"]:
        msg = f"GST of {label}: all Rs. {p['totals']['credit_used']:,.2f} set off from input credit (nothing to pay in cash), posted to Tally."
    else:
        msg = f"GST of {label}: nothing to pay. Rs. {p['totals']['carry']:,.2f} credit is carried to the next month."
    return {"ok": True, "message": msg}


def undo(db: Session, company: str, month: str, user: Any) -> Dict[str, Any]:
    """Remove a month's GST payment: deletes its set-off journal and payment from Tally (by MasterID) and the record."""
    from fastapi import HTTPException
    from backend.app.services import tally_gateway
    row = paid_row(db, company, month)
    if not row:
        raise HTTPException(404, f"The GST of {month_label(month)} is not marked paid.")
    later = db.query(GstPayment).filter(GstPayment.company == company, GstPayment.month > month).order_by(GstPayment.month.desc()).first()
    if later:
        raise HTTPException(409, f"The GST of {month_label(later.month)} was paid after this month and uses its carried credit. Undo {month_label(later.month)} first.")
    if row.journal_id or row.payment_id:
        ok, msg = tally_gateway.undo_gst_transaction(company, row.paid_on or f"{month}-01", row.journal_id or "", row.payment_id or "",
                                                     month_label(month), user.username, user.role)
        if not ok:
            raise HTTPException(400, msg)
    db.delete(row)
    db.commit()
    return {"ok": True, "message": f"The GST payment of {month_label(month)} was removed" + (" from Tally" if row.journal_id or row.payment_id else "") + "."}


def paid_months(db: Session, company: str) -> List[Dict[str, Any]]:
    return [{"month": r.month, "cash": r.cash, "challan_no": r.challan_no, "paid_on": r.paid_on}
            for r in db.query(GstPayment).filter(GstPayment.company == company).order_by(GstPayment.month).all()]
