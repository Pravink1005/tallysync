"""Reports for the accountant / CA."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_admin, require_permission, verify_company_scope
from backend.app.models import PendingEntry, User
from pydantic import BaseModel

from backend.app.services import cash_limit, credit_terms, pending_queue, supplier_report, tally_gateway, to_pay

router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.get("/cash-day")
def cash_day_report(
    company: str = Query(...),
    date_from: str = Query(..., description="YYYY-MM-DD"),
    date_to: str = Query(..., description="YYYY-MM-DD"),
    format: str = Query("json", pattern="^(json|xlsx)$"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Suppliers paid more than the day limit in cash on one day (Income Tax s.40A(3)),
    read from Tally, with who confirmed the notice in TallyFlow."""
    verify_company_scope(company, current_user)
    report: Dict[str, Any] = cash_limit.day_report(db, company, date_from, date_to)
    if format == "xlsx":
        name = f"Cash_above_limit_{company}_{report['date_from']}_{report['date_to']}.xlsx".replace(" ", "_")
        return Response(cash_limit.day_report_xlsx(report),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return report


_MEDIA = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}


@router.get("/bills-payments")
def bills_payments_report(
    company: str = Query(...),
    date_from: str = Query(..., description="YYYY-MM-DD"),
    date_to: str = Query(..., description="YYYY-MM-DD"),
    vendor: Optional[str] = Query(None, description="One supplier; omit for all suppliers"),
    status_filter: str = Query("all", alias="status", pattern="^(all|paid|part|unpaid|open)$"),
    format: str = Query("json", pattern="^(json|xlsx|pdf)$"),
    current_user: User = Depends(require_permission("reports")),
    db: Session = Depends(get_db),
):
    """Bills dated in the period (paid / remaining as of today) and the ledger view
    (opening due, bills and payments in the period, closing due), per supplier."""
    verify_company_scope(company, current_user)
    d_from, d_to = supplier_report.iso(date_from), supplier_report.iso(date_to)
    if not d_from or not d_to or d_from > d_to:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Choose a valid period: the From date must be on or before the To date.")
    vendor = (vendor or "").strip() or None
    tally_gateway.ensure_tally_online()
    if company not in tally_gateway.fetch_open_companies():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Company '{company}' is not open in Tally Prime. Open it in Tally and try again.")
    vendors = [vendor] if vendor else list(tally_gateway.fetch_masters(company).get("vendors") or [])
    try:
        per_vendor = tally_gateway.fetch_supplier_transactions(company, vendors) if vendors else {}
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ConnectionError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Tally Prime is offline. Open Tally Prime and try again.")
    entries = pending_queue.visible_query(db, current_user).filter(
        PendingEntry.company == company, PendingEntry.status.in_(pending_queue.OPEN_STATUSES)).all()
    report = supplier_report.compute(company, per_vendor, d_from, d_to, status_filter,
                                     pending=supplier_report.pending_rows(entries, d_from, d_to, vendor),
                                     terms=credit_terms.get_terms(db, company))
    report["vendor"] = vendor
    if format == "json":
        return report
    body = supplier_report.to_xlsx(report, vendor) if format == "xlsx" else supplier_report.to_pdf(report, vendor)
    name = f"Bills_Payments_{company}_{vendor or 'All'}_{d_from}_{d_to}.{format}"
    name = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    return Response(body, media_type=_MEDIA[format], headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _perms(user: User) -> set:
    raw = (user.permissions or "").strip()
    return {p.strip().lower() for p in raw.split(",") if p.strip()} | ({"reports", "unpaid_bills"} if raw == "ALL" or user.role == "admin" else set())


def _can_see_to_pay(current_user: User = Depends(get_current_active_user)) -> User:
    """What to Pay replaces the Unpaid Bills screen: it is open to whoever had Unpaid Bills or Reports."""
    if _perms(current_user) & {"reports", "unpaid_bills"}:
        return current_user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access Denied: Account lacks required permission 'unpaid_bills'")


@router.get("/to-pay")
def what_to_pay(
    company: str = Query(...),
    kind: str = Query("all", pattern="^(all|suppliers|government)$"),
    due: str = Query("", pattern="^(late|week)?$"),
    format: str = Query("json", pattern="^(json|xlsx)$"),
    current_user: User = Depends(_can_see_to_pay),
    db: Session = Depends(get_db),
):
    """Everything the company has to pay: supplier bills still open and TDS deducted but not yet paid to the government.
    Without the Reports permission only the supplier bills are shown (the TDS rows come from the TDS register)."""
    verify_company_scope(company, current_user)
    if "reports" not in _perms(current_user):
        if kind == "government":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access Denied: Account lacks required permission 'reports'")
        kind = "suppliers"
    rep = to_pay.build(db, company, kind=kind, due=due)
    if format == "xlsx":
        return Response(to_pay.to_xlsx(rep), media_type=_MEDIA["xlsx"],
                        headers={"Content-Disposition": f'attachment; filename="What_to_pay_{company}.xlsx"'.replace(" ", "_")})
    return rep


class TdsPaidBody(BaseModel):
    company: str
    month: str
    paid: bool = True


@router.put("/to-pay/tds-paid")
def mark_tds_paid(body: TdsPaidBody, current_user: User = Depends(require_permission("reports")), db: Session = Depends(get_db)):
    """Tick (or untick) a month of TDS as paid to the government."""
    import re
    verify_company_scope(body.company, current_user)
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", body.month):
        raise HTTPException(status_code=422, detail="Month must look like 2026-11.")
    to_pay.set_tds_paid(db, body.company, body.month, body.paid, current_user.username)
    return {"ok": True}
