"""Endpoints for MCA Rule 3(1) Forensic Audit Trail queries, PDF streaming, and Excel export."""

from __future__ import annotations

from datetime import datetime
import io
import math
from typing import Optional
from fastapi import APIRouter, Depends, Query, Response
import pandas as pd
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.models import User
from backend.app.schemas import PagedAuditLogsResponse, AuditLogItem
from backend.app.deps import require_admin
from src.audit_service import get_audit_logs
from src.audit_pdf import generate_audit_pdf

router = APIRouter(prefix="/api/audit", tags=["MCA Audit Trail"])


@router.get("/logs", response_model=PagedAuditLogsResponse)
def get_logs(
    company: Optional[str] = Query(None),
    user: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    date: Optional[str] = Query(None, description="Filter date (YYYY-MM-DD)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    current_user: User = Depends(require_admin),
) -> PagedAuditLogsResponse:
    """Fetch paginated immutable forensic activity logs (Admin exclusive)."""
    raw_logs = get_audit_logs(
        company=company if company and company != "ALL" else "",
        username=user if user and user != "ALL" else "",
        action=action if action and action != "ALL" else "",
        limit=500,
    )

    if date:
        date_prefix = date.strip()
        raw_logs = [r for r in raw_logs if str(r.get("timestamp", "")).startswith(date_prefix)]

    total_count = len(raw_logs)
    total_pages = max(1, math.ceil(total_count / page_size))
    start_idx = (page - 1) * page_size
    end_idx = min(start_idx + page_size, total_count)
    paged_slice = raw_logs[start_idx:end_idx]

    items = [
        AuditLogItem(
            log_id=str(r.get("log_id", "")),
            timestamp=str(r.get("timestamp", "")),
            username=str(r.get("username", "anonymous")),
            role=str(r.get("role", "customer")),
            action=str(r.get("action", "")),
            company=str(r.get("company", "Global")),
            target_ref=r.get("target_ref"),
            diff_summary=r.get("diff_summary"),
            status=str(r.get("status", "SUCCESS")),
        )
        for r in paged_slice
    ]

    return PagedAuditLogsResponse(
        items=items,
        total=total_count,
        page=page,
        pages=total_pages,
        page_size=page_size,
    )


@router.get("/pdf")
def export_pdf(
    company: Optional[str] = Query(None),
    user: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    date: Optional[str] = Query(None),
    current_user: User = Depends(require_admin),
) -> Response:
    """Stream MCA-compliant landscape A4 forensic PDF report."""
    raw_logs = get_audit_logs(
        company=company if company and company != "ALL" else "",
        username=user if user and user != "ALL" else "",
        action=action if action and action != "ALL" else "",
        limit=1000,
    )
    if date:
        raw_logs = [r for r in raw_logs if str(r.get("timestamp", "")).startswith(date.strip())]

    date_tag = date.replace("-", "") if date else datetime.now().strftime("%Y%m%d")

    pdf_bytes = generate_audit_pdf(
        audit_records=raw_logs,
        company_filter=company or "All Companies",
        user_filter=user or "All Users",
        action_filter=action or "All Actions",
        date_filter=date,
        generated_by=current_user.username,
    )

    filename = f"TallyFlow_Audit_Trail_{date_tag}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/excel")
def export_excel(
    company: Optional[str] = Query(None),
    user: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    date: Optional[str] = Query(None),
    current_user: User = Depends(require_admin),
) -> Response:
    """Stream Excel (.xlsx) compliance workbook."""
    raw_logs = get_audit_logs(
        company=company if company and company != "ALL" else "",
        username=user if user and user != "ALL" else "",
        action=action if action and action != "ALL" else "",
        limit=1000,
    )
    if date:
        raw_logs = [r for r in raw_logs if str(r.get("timestamp", "")).startswith(date.strip())]

    cols_map = {
        "timestamp": "Timestamp",
        "username": "Username",
        "role": "Role",
        "action": "Action Type",
        "company": "Company",
        "target_ref": "Target Reference",
        "diff_summary": "Details / Summary",
        "status": "Audit Status",
    }
    df = pd.DataFrame(raw_logs)
    existing_cols = [c for c in cols_map.keys() if c in df.columns]
    df_clean = df[existing_cols].rename(columns=cols_map)

    excel_buffer = io.BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        df_clean.to_excel(writer, index=False, sheet_name="Audit_Trail")

    date_tag = date.replace("-", "") if date else datetime.now().strftime("%Y%m%d")
    filename = f"TallyFlow_Audit_Trail_{date_tag}.xlsx"

    return Response(
        content=excel_buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
