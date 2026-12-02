"""Cash payment rules.

1. Single payment limit (hard): one cash payment above the limit (default
   Rs 10,000) is refused for every user, administrators included. No
   exceptions, no override.
2. Day notice (information): if the cash paid to one supplier in one day would
   go above the day limit (default Rs 10,000), the user is told about Income
   Tax s.40A(3) (cash above Rs 10,000 to one person in a day may be disallowed
   as an expense) and must confirm. The confirmation is written to the audit
   log; the CA report lists such supplier-days.

Administrators can change the two amounts and turn the day notice on/off
(Settings > Cash limit); every change is written to the audit log.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.models import AppSetting, PendingEntry, User
from src.audit_service import log_activity

SETTING_KEY = "cash_limit_rule"

DEFAULT_RULE: Dict[str, Any] = {
    "single_limit": 10000.0,   # one cash payment may not be above this (hard block)
    "day_notice": True,        # tell the user when the day's cash to a supplier goes above day_limit
    "day_limit": 10000.0,
}


# ---------------------------------------------------------------------------
# rule storage
# ---------------------------------------------------------------------------
def _clean_rule(raw: Dict[str, Any]) -> Dict[str, Any]:
    raw = raw or {}
    return {
        "single_limit": max(1.0, float(raw.get("single_limit") or DEFAULT_RULE["single_limit"])),
        "day_notice": bool(raw.get("day_notice", DEFAULT_RULE["day_notice"])),
        "day_limit": max(1.0, float(raw.get("day_limit") or DEFAULT_RULE["day_limit"])),
    }


def get_rule(db: Session) -> Dict[str, Any]:
    row = db.get(AppSetting, SETTING_KEY)
    if not row:
        return _clean_rule({})
    try:
        return _clean_rule(json.loads(row.value))
    except (TypeError, ValueError):
        return _clean_rule({})


def save_rule(db: Session, raw: Dict[str, Any], user: User) -> Dict[str, Any]:
    old = get_rule(db)
    new = _clean_rule(raw)
    row = db.get(AppSetting, SETTING_KEY)
    if row is None:
        row = AppSetting(key=SETTING_KEY, value="{}")
        db.add(row)
    row.value = json.dumps(new)
    row.updated_at = datetime.now()
    row.updated_by = user.username
    db.commit()
    changes = []
    if old["single_limit"] != new["single_limit"]:
        changes.append(f"single payment limit Rs. {old['single_limit']:,.0f} -> Rs. {new['single_limit']:,.0f}")
    if old["day_notice"] != new["day_notice"]:
        changes.append("day notice " + ("on" if new["day_notice"] else "off"))
    if old["day_limit"] != new["day_limit"]:
        changes.append(f"day notice above Rs. {old['day_limit']:,.0f} -> Rs. {new['day_limit']:,.0f}")
    try:
        log_activity(
            username=user.username, role=user.role, action="CASH_LIMIT_CHANGED", company="-",
            target_ref="cash rules", old_values=old, new_values=new,
            diff_summary="Cash rules: " + (", ".join(changes) if changes else "saved (no change)"),
            status="SUCCESS",
        )
    except Exception:
        pass
    return new


# ---------------------------------------------------------------------------
# cash already paid to a supplier on a day
# ---------------------------------------------------------------------------
def _same(a: str, b: str) -> bool:
    return " ".join(str(a or "").split()).lower() == " ".join(str(b or "").split()).lower()


def to_yyyymmdd(date_str: str) -> str:
    from src.tally_service import to_tally_date
    return to_tally_date(str(date_str or "")) or datetime.now().strftime("%Y%m%d")


def ddmmyyyy(d: str) -> str:
    d = to_yyyymmdd(d)
    return f"{d[6:]}-{d[4:6]}-{d[:4]}"


def cash_names(company: str) -> set:
    from backend.app.services import tally_gateway
    masters = tally_gateway.fetch_masters(company) or {}
    return {c.strip().lower() for c in masters.get("cash", []) if c} | {"cash"}


def cash_paid_on_day(db: Session, company: str, supplier: str, date: str,
                     exclude_pending_id: Optional[str] = None) -> Tuple[float, bool]:
    """(cash paid to `supplier` in `company` on the day of `date`, was Tally checked?).

    Counts cash payments in Tally (any Cash-in-Hand ledger, also ones entered
    in Tally by hand) and cash payments saved while Tally was offline.
    """
    from backend.app.services import pending_queue, tally_gateway

    day = to_yyyymmdd(date)
    total = 0.0
    tally_checked = False
    if tally_gateway.is_tally_reachable():
        try:
            names = cash_names(company)
            statement = tally_gateway.fetch_vendor_statement(company, supplier)
            for t in statement.get("transactions", []) or []:
                paid = float(t.get("paid_amount") or 0)
                if paid > 0 and to_yyyymmdd(t.get("date", "")) == day and \
                        any((n or "").strip().lower() in names for n in t.get("ledgers", []) or []):
                    total += paid
            tally_checked = True
        except Exception:
            tally_checked = False

    for e in db.query(PendingEntry).filter(PendingEntry.kind == "payment",
                                           PendingEntry.status.in_(pending_queue.OPEN_STATUSES)).all():
        if e.id == exclude_pending_id or not _same(e.company, company):
            continue
        p = pending_queue.payload_of(e)
        if p.get("payment_mode") == "Cash" and _same(p.get("vendor", ""), supplier) \
                and to_yyyymmdd(p.get("payment_date", "")) == day:
            total += float(p.get("amount") or 0)
    return round(total, 2), tally_checked


def status_for(db: Session, company: str, supplier: str, date: str) -> Dict[str, Any]:
    rule = get_rule(db)
    out = {**rule, "paid_today": 0.0, "tally_checked": True}
    if supplier.strip():
        out["paid_today"], out["tally_checked"] = cash_paid_on_day(db, company, supplier, date)
    return out


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------
def single_limit_error(rule: Dict[str, Any], amount: float) -> Optional[str]:
    if float(amount) > rule["single_limit"] + 0.001:
        return (f"A single cash payment cannot be more than Rs. {rule['single_limit']:,.0f}. "
                f"Pay this amount by UPI / NEFT / cheque, or split it into separate payments.")
    return None


def check_payment(db: Session, *, company: str, supplier: str, date: str, amount: float, user: User,
                  confirm_day_notice: bool = False, less: float = 0.0) -> Dict[str, Any]:
    """Refuse (409 cash_limit) a cash payment above the single limit; ask the user to
    confirm (409 cash_day_notice) when the day's cash to the supplier goes above
    the day limit. Returns {"notice_confirmed": bool}."""
    rule = get_rule(db)
    err = single_limit_error(rule, amount)
    if err:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "cash_limit", "message": err,
                                                       "single_limit": rule["single_limit"]})
    if not rule["day_notice"]:
        return {"notice_confirmed": False}

    paid, checked = cash_paid_on_day(db, company, supplier, date)
    paid = max(0.0, paid - float(less or 0))            # an edit: the payment being replaced is not counted
    total = paid + float(amount)
    if total <= rule["day_limit"] + 0.001:
        return {"notice_confirmed": False}

    message = (f"Cash to {supplier} on {ddmmyyyy(date)} will be Rs. {total:,.2f} "
               f"(this payment Rs. {float(amount):,.2f} + Rs. {paid:,.2f} earlier). Under Income Tax section "
               f"40A(3), cash above Rs. {rule['day_limit']:,.0f} to one person in one day may be disallowed as an "
               f"expense. Consider UPI / NEFT / cheque, or check with your CA.")
    if not checked:
        message += " (Tally could not be checked right now; cash already in Tally is not counted.)"
    if not confirm_day_notice:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "cash_day_notice", "message": message, "paid_today": paid, "total": total,
            "day_limit": rule["day_limit"],
        })
    try:
        log_activity(
            username=user.username, role=user.role, action="CASH_DAY_NOTICE_CONFIRMED", company=company,
            target_ref=supplier,
            new_values={"supplier": supplier, "date": to_yyyymmdd(date), "amount": float(amount),
                        "paid_earlier": paid, "day_total": total, "day_limit": rule["day_limit"]},
            diff_summary=(f"Cash above Rs. {rule['day_limit']:,.0f} in a day to {supplier} on {ddmmyyyy(date)} "
                          f"(total Rs. {total:,.2f}) - confirmed by {user.username}"),
            status="SUCCESS",
        )
    except Exception:
        pass
    return {"notice_confirmed": True}


# ---------------------------------------------------------------------------
# CA report: supplier-days with cash above the day limit
# ---------------------------------------------------------------------------
def day_report(db: Session, company: str, date_from: str, date_to: str) -> Dict[str, Any]:
    from backend.app.services import tally_gateway
    from src.tally_service import get_cash_payments

    rule = get_rule(db)
    if not tally_gateway.is_tally_reachable():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Tally Prime is offline. Open Tally to build the cash report.")
    d_from, d_to = to_yyyymmdd(date_from), to_yyyymmdd(date_to)
    payments = get_cash_payments(company, d_from, d_to, cash_names(company),
                                 host=tally_gateway._tally_host(), port=tally_gateway._tally_port())

    groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for p in payments:
        if not (d_from <= p["date"] <= d_to):
            continue
        key = (p["party"].strip().lower(), p["date"])
        g = groups.setdefault(key, {"supplier": p["party"], "date": p["date"], "payments": 0,
                                    "total": 0.0, "vouchers": [], "confirmed_by": []})
        g["payments"] += 1
        g["total"] = round(g["total"] + p["amount"], 2)
        g["vouchers"].append(p.get("voucher_no") or "")

    # who confirmed the day notice (read through the audit service, where it was written)
    from src.audit_service import get_audit_logs
    for row in get_audit_logs(company=company, action="CASH_DAY_NOTICE_CONFIRMED", limit=100000):
        nv = row.get("new_values") or {}
        if isinstance(nv, str):
            try:
                nv = json.loads(nv)
            except ValueError:
                continue
        g = groups.get((str(nv.get("supplier", "")).strip().lower(), str(nv.get("date", ""))))
        user = row.get("username")
        if g is not None and user and user not in g["confirmed_by"]:
            g["confirmed_by"].append(user)

    rows = sorted((g for g in groups.values() if g["total"] > rule["day_limit"] + 0.001),
                  key=lambda g: (g["date"], g["supplier"].lower()))
    for r in rows:
        r["date_display"] = ddmmyyyy(r["date"])
    return {"company": company, "date_from": d_from, "date_to": d_to, "day_limit": rule["day_limit"],
            "rows": rows, "total": round(sum(r["total"] for r in rows), 2)}


def day_report_xlsx(report: Dict[str, Any]) -> bytes:
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Cash above limit"
    ws.append([f"Cash above Rs. {report['day_limit']:,.0f} per supplier per day (Income Tax s.40A(3))"])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append([f"Company: {report['company']}",
               f"Period: {ddmmyyyy(report['date_from'])} to {ddmmyyyy(report['date_to'])}"])
    ws.append([])
    ws.append(["Date", "Supplier", "Cash payments", "Total cash (Rs.)", "Vouchers", "Notice confirmed by"])
    for c in ws[4]:
        c.font = Font(bold=True)
    for r in report["rows"]:
        ws.append([r["date_display"], r["supplier"], r["payments"], r["total"],
                   ", ".join(v for v in r["vouchers"] if v), ", ".join(r["confirmed_by"]) or "-"])
    ws.append([])
    ws.append(["", "Total", "", report["total"]])
    for col, width in zip("ABCDEF", (12, 32, 15, 18, 24, 26)):
        ws.column_dimensions[col].width = width
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
