"""Credit days (due dates) per company: a default and per-supplier days, set by administrators.

Due date of a bill = Tally's own due date (the bill's Credit Period in Tally) when it has one,
otherwise bill date + the supplier's credit days (or the company default).
TallyFlow also writes the credit period into Tally when it posts a bill.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from backend.app.models import AppSetting, User
from src.audit_service import log_activity

DEFAULT_DAYS = 30
MAX_DAYS = 365


SIDES = ("supplier", "customer")


def _key(company: str, side: str = "supplier") -> str:
    prefix = "credit_days" if side == "supplier" else "credit_days_customers"
    return f"{prefix}|{(company or '').strip().lower()}"


def _clean(raw: Dict[str, Any]) -> Dict[str, Any]:
    def days(v: Any, fallback: int) -> int:
        try:
            return max(0, min(MAX_DAYS, int(v)))
        except (TypeError, ValueError):
            return fallback

    out: Dict[str, Any] = {"default": days(raw.get("default"), DEFAULT_DAYS), "suppliers": {}}
    for name, d in (raw.get("suppliers") or {}).items():
        name = str(name).strip()
        if name:
            out["suppliers"][name] = days(d, out["default"])
    return out


def get_terms(db: Session, company: str, side: str = "supplier") -> Dict[str, Any]:
    row = db.get(AppSetting, _key(company, side))
    try:
        return _clean(json.loads(row.value) if row else {})
    except (TypeError, ValueError):
        return _clean({})


def days_for(terms: Dict[str, Any], vendor: str) -> int:
    v = (vendor or "").strip().lower()
    for name, d in terms["suppliers"].items():
        if name.lower() == v:
            return d
    return terms["default"]


def resolve(db: Session, company: str, vendor: str, given: Optional[int]) -> Optional[int]:
    """Credit days to write into Tally for a new bill: the one typed on Add Bill, else the setting."""
    if given is not None:
        return max(0, min(MAX_DAYS, int(given)))
    return days_for(get_terms(db, company), vendor)


def due_date(bill_date: str, tally_due: str, terms: Dict[str, Any], vendor: str) -> tuple[str, str]:
    """(due date YYYY-MM-DD, 'tally' | 'credit days') for a bill dated `bill_date` (YYYY-MM-DD)."""
    from backend.app.services.supplier_report import iso   # Tally gives YYYYMMDD; Python 3.10 cannot read that
    due = iso(tally_due)
    if due:
        return due, "tally"
    try:
        return (date.fromisoformat(iso(bill_date) or bill_date) + timedelta(days=days_for(terms, vendor))).isoformat(), "credit days"
    except ValueError:
        return "", ""


def save_terms(db: Session, company: str, raw: Dict[str, Any], user: User, side: str = "supplier") -> Dict[str, Any]:
    old = get_terms(db, company, side)
    new = _clean(raw)
    row = db.get(AppSetting, _key(company, side))
    if row is None:
        row = AppSetting(key=_key(company, side), value="{}")
        db.add(row)
    row.value = json.dumps(new)
    row.updated_at = datetime.now()
    row.updated_by = user.username
    db.commit()
    changes = []
    if old["default"] != new["default"]:
        changes.append(f"default {old['default']} -> {new['default']} days")
    for name in sorted(set(old["suppliers"]) | set(new["suppliers"]), key=str.lower):
        a, b = old["suppliers"].get(name), new["suppliers"].get(name)
        if a != b:
            changes.append(f"{name}: {'default' if a is None else f'{a} days'} -> {'default' if b is None else f'{b} days'}")
    try:
        log_activity(
            username=user.username, role=user.role, action="CREDIT_DAYS_CHANGED", company=company,
            target_ref="credit days", old_values=old, new_values=new,
            diff_summary=("Credit days" if side == "supplier" else "Customer credit days") + ": "
            + ("; ".join(changes) if changes else "saved (no change)"),
            status="SUCCESS",
        )
    except Exception:
        pass
    return new
