"""Endpoints for company discovery and provisioning."""

from __future__ import annotations

import sys
from fastapi import APIRouter, Depends, HTTPException, status
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.models import User
from backend.app.schemas import CompanyResponse, CompanyCreateRequest
from backend.app.deps import get_current_active_user, require_admin
from backend.app.services.tally_gateway import fetch_open_companies
from src.audit_service import log_activity

router = APIRouter(prefix="/api/companies", tags=["Companies"])


@router.get("", response_model=CompanyResponse)
def get_companies(current_user: User = Depends(get_current_active_user)) -> CompanyResponse:
    """Return list of open Tally Prime companies, filtered by user's assigned scope."""
    try:
        open_comps = fetch_open_companies()
    except Exception:
        # Graceful fallback when Tally is temporarily offline: read known local company data folders
        data_dir = ROOT_DIR / "data" / "input"
        if data_dir.exists():
            open_comps = [d.name for d in data_dir.iterdir() if d.is_dir() and not d.name.startswith(".")]
        else:
            open_comps = []
        if not open_comps:
            open_comps = ["Demo", "Demo_new", "SK LLP"]

    # Admin or 'ALL' scope sees all companies
    if current_user.role == "admin" or (current_user.assigned_companies or "ALL") == "ALL":
        return CompanyResponse(companies=open_comps)

    # Customer scope filter
    allowed = [c.strip().lower() for c in current_user.assigned_companies.split(",") if c.strip()]
    filtered = [c for c in open_comps if c.strip().lower() in allowed]
    return CompanyResponse(companies=filtered)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_company(
    req: CompanyCreateRequest,
    current_user: User = Depends(require_admin),
) -> dict:
    """Admin-only: Provision a new company natively in Tally Prime via Windows RPA."""
    if sys.platform != "win32":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Native Tally Prime company creation requires Windows desktop automation (ctypes.windll) and is not supported on Linux/Docker.",
        )

    from src.tally_rpa import create_company_via_rpa
    success, msg = create_company_via_rpa(
        company_name=req.company_name,
        state=req.state or "Tamil Nadu",
        pincode=req.pincode,
        address=req.address,
    )

    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="COMPANY_CREATED",
        company=req.company_name,
        target_ref=req.company_name,
        diff_summary=f"Admin created new Tally company '{req.company_name}'",
        status="SUCCESS",
    )

    return {"success": True, "message": msg, "company": req.company_name}
