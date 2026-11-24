"""Reports for the accountant / CA."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import require_admin, require_permission, verify_company_scope
from backend.app.models import PendingEntry, User
from backend.app.services import cash_limit, credit_terms, pending_queue, supplier_report, tally_gateway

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
