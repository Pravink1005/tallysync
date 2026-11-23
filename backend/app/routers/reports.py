"""Reports for the accountant / CA."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import require_admin, verify_company_scope
from backend.app.models import User
from backend.app.services import cash_limit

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
