"""Dashboard: total unpaid, due this week, overdue, cash paid this month, top suppliers, due next.

Built from the same Tally read and bill-to-payment matching as Reports and Supplier
Statements, so the three always agree. Due date = Tally's credit period, else credit days.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from backend.app.services import supplier_report

TOP = 5


def compute(
    company: str,
    per_vendor: Dict[str, List[Dict[str, Any]]],
    terms: Dict[str, Any],
    cash_names: set,
    day_limit: float,
    today: Optional[str] = None,
) -> Dict[str, Any]:
    today = today or date.today().isoformat()
    t = date.fromisoformat(today)
    week_end = (t + timedelta(days=6)).isoformat()
    month_start = t.replace(day=1).isoformat()

    rep = supplier_report.compute(company, per_vendor, "1900-01-01", "2999-12-31", status="open",
                                  today=today, terms=terms)
    bills = [b for b in rep["bills"] if b["balance"] > 0.01]

    def tile(rows):
        return {"amount": round(sum(b["balance"] for b in rows), 2), "count": len(rows)}

    overdue = [b for b in bills if b["due_date"] and b["due_date"] < today]
    due_week = [b for b in bills if b["due_date"] and today <= b["due_date"] <= week_end]

    by_vendor: Dict[str, Dict[str, Any]] = {}
    for b in bills:
        v = by_vendor.setdefault(b["vendor"], {"vendor": b["vendor"], "unpaid": 0.0, "bills": 0, "overdue": 0.0})
        v["unpaid"] = round(v["unpaid"] + b["balance"], 2)
        v["bills"] += 1
        if b in overdue:
            v["overdue"] = round(v["overdue"] + b["balance"], 2)
    top = sorted(by_vendor.values(), key=lambda v: (-v["unpaid"], v["vendor"].lower()))

    # Due next: overdue first, but bills coming due this week always get a place
    # (at most 3 overdue rows when both kinds exist, so neither hides the other).
    order = lambda b: (b["due_date"], b["vendor"].lower(), b["bill_ref"])  # noqa: E731
    late = sorted(overdue, key=order)
    soon = sorted(due_week, key=order)
    n_late = min(len(late), TOP if not soon else max(TOP - len(soon), 3))
    picked = late[:n_late] + soon[:TOP - n_late]
    due_rows = [{"vendor": b["vendor"], "bill_ref": b["bill_ref"], "vch_type": b["vch_type"], "vch_no": b["vch_no"],
                 "due_date": b["due_date"], "due_source": b["due_source"], "balance": b["balance"],
                 "days": (date.fromisoformat(b["due_date"]) - t).days} for b in picked]

    # cash paid to suppliers this month (payments where a Cash-in-Hand ledger was used)
    cash_rows, per_day = [], {}
    for vendor, txs in per_vendor.items():
        for x in txs or []:
            d = supplier_report.iso(x.get("date"))
            amt = float(x.get("paid_amount") or 0)
            if amt <= 0 or not (month_start <= d <= today):
                continue
            if not any(str(n).strip().lower() in cash_names for n in x.get("ledgers") or []):
                continue
            cash_rows.append(amt)
            key = (vendor.lower(), d)
            per_day[key] = per_day.get(key, 0.0) + amt

    return {
        "company": company,
        "today": today,
        "week_end": week_end,
        "month": t.strftime("%b %Y"),
        "total_unpaid": tile(bills),
        "due_this_week": tile(due_week),
        "overdue": tile(overdue),
        "cash_this_month": {"amount": round(sum(cash_rows), 2), "count": len(cash_rows),
                            "days_above_limit": sum(1 for v in per_day.values() if v > day_limit + 0.005),
                            "day_limit": day_limit},
        "top_suppliers": top[:TOP],
        "more_suppliers": max(0, len(top) - TOP),
        "due_next": due_rows,
        "more_due": len(late) + len(soon) - len(picked),
        "advances": round(sum(a["amount"] for a in rep["advances"]), 2),
        "credit_days_default": terms["default"],
    }
