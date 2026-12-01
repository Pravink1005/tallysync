"""What the company needs to pay: supplier bills still open plus TDS deducted but not yet paid to the government."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.models import PendingEntry, TdsDeposit, TdsEntry
from backend.app.services import credit_terms, pending_queue, supplier_report, tds_register, unpaid_bills

WEEK_DAYS = 6  # same "due this week" window as the Unpaid Bills screen (today to 6 days ahead)


def tds_due_date(month: str) -> str:
    """Usual date to pay TDS deducted in `month` (YYYY-MM): the 7th of the next month; for March, 30 April."""
    y, m = int(month[:4]), int(month[5:7])
    if m == 3:
        return date(y, 4, 30).isoformat()
    return date(y + (m == 12), 1 if m == 12 else m + 1, 7).isoformat()


def _status(days: Optional[int], paid: bool = False) -> str:
    if paid:
        return "paid"
    if days is None:
        return "later"
    if days < 0:
        return "late"
    return "week" if days <= WEEK_DAYS else "later"


def _bills(db: Session, company: str, today: str) -> tuple[List[Dict[str, Any]], Optional[str]]:
    rows: List[Dict[str, Any]] = []
    as_of: Optional[str] = None
    try:
        from backend.app.services.tally_gateway import fetch_unpaid_bills_or_last_known
        rows, as_of = fetch_unpaid_bills_or_last_known([company])
        rows = list(rows)
    except Exception:
        rows = []
    for e in db.query(PendingEntry).filter(PendingEntry.kind == "bill", PendingEntry.status.in_(pending_queue.OPEN_STATUSES)).all():
        if e.company.strip().lower() != company.strip().lower():
            continue
        p = pending_queue.payload_of(e)
        plan = p.get("tds_posting") or {}
        payable = float(p.get("amount") or 0) - (float(plan.get("tds_amount") or 0) if not plan.get("gross_up") else 0)
        rows.append({"company": e.company, "vendor": p.get("vendor", ""), "ref": p.get("ref", ""), "date": p.get("date", ""),
                     "amount": round(payable, 2), "item": p.get("item"), "pending": True})
    terms: dict = {}
    unpaid_bills.add_due(rows, lambda c: terms.setdefault(c, credit_terms.get_terms(db, c)), today)
    return rows, as_of


def _bill_fields(b: Dict[str, Any], company: str, balance: float, te: Any) -> Dict[str, Any]:
    orig = float(b.get("original_amount") or balance)
    return {
        "company": company, "vendor": b.get("vendor") or "", "ref": str(b.get("ref") or ""), "date": b.get("date") or "", "amount": balance,
        "original_amount": orig, "item": b.get("item") or "Goods/Services", "group": b.get("group") or "Fixed Assets",
        "partially_paid": orig > balance + 0.004, "pending": bool(b.get("pending")), "is_opening": bool(b.get("is_opening")),
        "voucher_no": str(b.get("voucher_no")) if b.get("voucher_no") and not b.get("pending") else None,
        "gross_amount": te.gross_amount if te else None, "tds_amount": te.tds_amount if te else None,
        "tds_section": te.section_label if te else None, "tds_outcome": te.outcome if te else None, "gst_amount": te.gst_amount if te else None,
    }


def build(db: Session, company: str, *, kind: str = "all", due: str = "", today: Optional[str] = None) -> Dict[str, Any]:
    today = today or date.today().isoformat()
    items: List[Dict[str, Any]] = []
    as_of: Optional[str] = None

    if kind in ("all", "suppliers"):
        bills, as_of = _bills(db, company, today)
        tds_map = tds_register.by_bills(db, {company})
        for b in bills:
            amt = round(float(b.get("amount") or 0), 2)
            if amt <= 0.004:
                continue
            days = b.get("days_to_due")
            items.append({
                "id": f"bill|{b.get('vendor')}|{b.get('ref')}", "kind": "bill", "party": b.get("vendor") or "", "what": f"Bill {b.get('ref') or ''}".strip(),
                "ref": b.get("ref") or "", "date": supplier_report.iso(b.get("date")), "due_date": supplier_report.iso(b.get("due_date")) or "",
                "days_to_due": days, "overdue_days": b.get("overdue_days"), "status": _status(days), "amount": amt, "pending": bool(b.get("pending")),
                # what Edit / Delete / the attachments need (same as the old Unpaid Bills screen)
                "bill": _bill_fields(b, company, amt, tds_map.get((company.strip().lower(), str(b.get("ref") or "").strip().lower(),
                                                                   str(b.get("vendor") or "").strip().lower()))),
            })

    if kind in ("all", "government"):
        paid = {m for (m,) in db.query(TdsDeposit.month).filter(TdsDeposit.company == company).all()}
        months: Dict[str, float] = {}
        for e in db.query(TdsEntry).filter(TdsEntry.company == company, TdsEntry.status.in_(("posted", "pending")),
                                           TdsEntry.outcome == "DEDUCTED").all():
            if (e.tds_amount or 0) > 0:
                months[e.bill_date[:7]] = months.get(e.bill_date[:7], 0.0) + float(e.tds_amount)
        for m, amt in sorted(months.items()):
            dd = tds_due_date(m)
            days = (date.fromisoformat(dd) - date.fromisoformat(today)).days
            is_paid = m in paid
            items.append({
                "id": f"tds|{m}", "kind": "tds", "party": "Government", "what": f"TDS deducted in {date(int(m[:4]), int(m[5:7]), 1):%b %Y}",
                "ref": m, "date": f"{m}-01", "due_date": dd, "days_to_due": days, "overdue_days": -days if days < 0 else None,
                "status": _status(days, is_paid), "amount": round(amt, 2), "pending": False, "paid": is_paid,
            })

    if due == "late":
        items = [i for i in items if i["status"] == "late"]
    elif due == "week":
        items = [i for i in items if i["status"] == "week"]
    items.sort(key=lambda i: (i["status"] == "paid", i["due_date"] or "9999", i["party"].lower()))

    def tot(pred) -> float:
        return round(sum(i["amount"] for i in items if i["status"] != "paid" and pred(i)), 2)

    return {
        "company": company, "today": today, "as_of": as_of, "items": items,
        "totals": {
            "total": tot(lambda i: True), "late": tot(lambda i: i["status"] == "late"), "week": tot(lambda i: i["status"] == "week"),
            "later": tot(lambda i: i["status"] == "later"), "suppliers": tot(lambda i: i["kind"] == "bill"),
            "government": tot(lambda i: i["kind"] == "tds"),
            "count": sum(1 for i in items if i["status"] != "paid"), "late_count": sum(1 for i in items if i["status"] == "late"),
        },
    }


def set_tds_paid(db: Session, company: str, month: str, paid: bool, user: str) -> None:
    row = db.query(TdsDeposit).filter(TdsDeposit.company == company, TdsDeposit.month == month).first()
    if paid and not row:
        db.add(TdsDeposit(company=company, month=month, paid_by=user))
    elif not paid and row:
        db.delete(row)
    db.commit()


STATUS_TEXT = {"late": "Late", "week": "Due this week", "later": "Later", "paid": "Paid"}


def to_xlsx(rep: Dict[str, Any]) -> bytes:
    from backend.app.services import excel_export as xl
    rows = [[xl.dmy(i["due_date"]), "Government" if i["kind"] == "tds" else "Supplier", i["party"], i["what"],
             STATUS_TEXT.get(i["status"], ""), i["overdue_days"] or "", i["amount"]] for i in rep["items"]]
    t = rep["totals"]
    rows.append(["Total", "", "", "", "", "", t["total"]])
    note = f"As of {xl.dmy(rep['today'])}" + (f" (Tally offline: copy of {rep['as_of']})" if rep.get("as_of") else "")
    return xl.workbook([f"What to pay - {rep['company']}", note, "TDS due dates are the usual ones (7th of the next month; 30 April for March). Confirm with your CA."],
                       [("To pay", ["Due date", "Type", "Pay to", "For", "Status", "Days late", "Amount"], rows, [7], [12, 12, 28, 28, 16, 10, 14])])
