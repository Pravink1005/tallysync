"""Endpoints for master ledgers (vendors, items, banks) and on-demand bank account creation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from backend.app.models import User
from backend.app.schemas import MastersResponse, BankCreateRequest
from backend.app.deps import get_current_active_user, verify_company_scope
from backend.app.services.tally_gateway import fetch_masters, create_bank_ledger_transaction
from src.audit_service import log_activity

router = APIRouter(prefix="/api/masters", tags=["Masters & Ledgers"])


@router.get("", response_model=MastersResponse)
def get_masters(
    company: str = Query(..., description="Target Tally Prime company"),
    current_user: User = Depends(get_current_active_user),
) -> MastersResponse:
    """Fetch vendor, item, and bank ledgers for autocomplete dropdowns."""
    verify_company_scope(company, current_user)
    try:
        raw_masters = fetch_masters(company)
    except Exception:
        raw_masters = {}

    # Clean items: filter out dummy single-character entries
    raw_items = raw_masters.get("items", [])
    clean_items = [
        item for item in raw_items
        if len(str(item).strip()) > 1 and str(item).strip().lower() not in ["b", "a", "c", "x", "y", "z"]
    ]

    return MastersResponse(
        company=company,
        vendors=sorted(raw_masters.get("vendors", [])),
        items=sorted(clean_items) if clean_items else ["Goods/Services"],
        banks=sorted(raw_masters.get("banks", [])),
        cash_ledgers=sorted(raw_masters.get("cash_ledgers", [])),
    )


@router.post("/banks", status_code=status.HTTP_201_CREATED)
def create_bank(
    req: BankCreateRequest,
    current_user: User = Depends(get_current_active_user),
) -> dict:
    """On-demand creation of a new bank ledger under 'Bank Accounts' in Tally Prime."""
    verify_company_scope(req.company, current_user)
    success = create_bank_ledger_transaction(req.company, req.bank_name, current_user.username)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not create bank ledger '{req.bank_name}' in Tally Prime",
        )

    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="BANK_LEDGER_CREATED",
        company=req.company,
        target_ref=req.bank_name,
        diff_summary=f"Created bank ledger '{req.bank_name}' under Bank Accounts",
        status="SUCCESS",
    )

    return {"success": True, "message": f"Bank ledger '{req.bank_name}' provisioned successfully"}
