"""Receive Payment (customers): rules and posting of a Tally Receipt voucher.

Rules
* Cash: Income Tax s.269ST - no cash of Rs. 2,00,000 or more from one person in a day
  (or for one transaction / event). Blocked, no exceptions: the penalty is 100% of the amount.
* TDS deducted by the customer is posted to a TDS receivable ledger, so the invoice is settled in full.
* A small difference (up to the write-off limit, Rs. 100 by default) may be written off as a
  discount, only to clear the last part of an invoice.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.models import AppSetting, User
from src.audit_service import log_activity

CASH_LIMIT = 200000.0  # s.269ST: Rs. 2,00,000 or more in cash is not allowed
RULES_KEY = "receipt_rules"
DEFAULT_WRITEOFF = 100.0
TDS_LEDGER = "TDS Receivable"
WRITEOFF_LEDGER = "Discount Allowed"
ROUNDOFF_LEDGER = "Round Off"


def get_rules(db: Session) -> Dict[str, Any]:
    row = db.get(AppSetting, RULES_KEY)
    try:
        raw = json.loads(row.value) if row else {}
    except (TypeError, ValueError):
        raw = {}
    try:
        wo = max(0.0, min(10000.0, float(raw.get("writeoff_limit", DEFAULT_WRITEOFF))))
    except (TypeError, ValueError):
        wo = DEFAULT_WRITEOFF
    return {"writeoff_limit": wo, "cash_limit": CASH_LIMIT}


def save_rules(db: Session, writeoff_limit: float, user: User) -> Dict[str, Any]:
    old = get_rules(db)
    row = db.get(AppSetting, RULES_KEY) or AppSetting(key=RULES_KEY, value="{}")
    row.value = json.dumps({"writeoff_limit": max(0.0, min(10000.0, float(writeoff_limit)))})
    row.updated_at, row.updated_by = datetime.now(), user.username
    db.merge(row)
    db.commit()
    new = get_rules(db)
    try:
        log_activity(username=user.username, role=user.role, action="RECEIPT_RULES_CHANGED", company="-",
                     target_ref="receipt rules", old_values=old, new_values=new,
                     diff_summary=f"Small difference write-off limit Rs. {old['writeoff_limit']:,.0f} -> Rs. {new['writeoff_limit']:,.0f}",
                     status="SUCCESS")
    except Exception:
        pass
    return new


def _money(x: float) -> str:
    return f"₹{x:,.2f}"


def check_amounts(received: float, tds: float, writeoff: float, invoice: Optional[Dict[str, Any]],
                  invoice_ref: str, rules: Dict[str, Any], roundoff: float = 0.0) -> float:
    """Raise 422 when the amounts do not fit the invoice / rules. Returns the total settled.
    `roundoff`: a few paise the customer paid MORE than the invoice (GST rounding: Rs 3,000 for Rs 2,999.99); the invoice
    closes and the extra goes to the Round Off ledger. It counts against the same small-difference limit as a write-off."""
    total = round(received + tds + writeoff - roundoff, 2)
    if roundoff > 0:
        if not invoice_ref:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A small extra can only be rounded off against an invoice.")
        if writeoff > 0:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose either a write-off or a round-off, not both.")
        if roundoff > rules["writeoff_limit"] + 0.005:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Only up to {_money(rules['writeoff_limit'])} can be rounded off (Settings > Rules). "
                                "Record the extra separately as an advance (no invoice).")
    if writeoff > 0:
        if not invoice_ref:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "A small difference can only be written off against an invoice.")
        if writeoff > rules["writeoff_limit"] + 0.005:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Only up to {_money(rules['writeoff_limit'])} can be written off "
                                "(Settings > Rules). Leave the rest as balance due.")
    if invoice is not None:
        balance = float(invoice["amount"])
        if total > balance + 0.005:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Received + TDS + write-off ({_money(total)}) is more than the invoice balance "
                                f"{_money(balance)}. Record the extra separately as an advance (no invoice).")
        if roundoff > 0 and abs(total - balance) > 0.005:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"A round-off can only close the invoice: received - round-off must equal the balance {_money(balance)}.")
        if writeoff > 0 and abs(total - balance) > 0.005:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"A write-off can only clear the last small difference: received + TDS + write-off "
                                f"must equal the balance {_money(balance)}.")
    return total


def check_cash(amount: float, cash_today: float, customer: str, date: str) -> None:
    """s.269ST: Rs. 2,00,000 or more in cash from one person in a day is blocked."""
    if amount >= CASH_LIMIT - 0.005:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={
            "code": "cash_receipt_limit",
            "message": f"Cash of {_money(amount)} cannot be received: Rs. 2,00,000 or more in cash from one person "
                       "is not allowed (Income Tax s.269ST, penalty equal to the amount). Ask for UPI, NEFT or cheque."})
    if cash_today + amount >= CASH_LIMIT - 0.005:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={
            "code": "cash_receipt_limit",
            "message": f"{customer} already paid {_money(cash_today)} in cash on {date}. With this {_money(amount)} the "
                       "day's cash would reach Rs. 2,00,000 or more, which is not allowed (Income Tax s.269ST). "
                       "Ask for UPI, NEFT or cheque."})


def cash_received_on(transactions: List[Dict[str, Any]], date_iso: str, cash_names: set) -> float:
    """Cash received from one customer on one day, from that customer's Tally receipts."""
    from backend.app.services.supplier_report import iso
    total = 0.0
    for t in transactions or []:
        if float(t.get("paid_amount") or 0) <= 0 or iso(t.get("date")) != date_iso:
            continue
        if any(str(n).strip().lower() in cash_names for n in t.get("ledgers") or []):
            total += float(t["paid_amount"])
    return round(total, 2)


def pick_ledger(existing: List[str], words: List[str], default: str) -> Optional[str]:
    """An existing ledger whose name has all `words` (e.g. tds + receivable), else None."""
    for name in existing:
        low = name.lower()
        if all(w in low for w in words):
            return name
    return None
