"""Endpoints for Bill Settlement and Payment Recording with Smart Split overpayment allocation."""

from __future__ import annotations

import re
from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.models import User
from backend.app.schemas import PaymentRequest, PaymentResponse, SmartSplitInfo
from backend.app.deps import require_permission, verify_company_scope
from backend.app.services.tally_gateway import create_payment_transaction

router = APIRouter(prefix="/api/payments", tags=["Payments"])


@router.post("", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def record_payment(
    req: PaymentRequest,
    current_user: User = Depends(require_permission("pay_bill")),
) -> PaymentResponse:
    """Record payment settlement with instrument validation and atomic Smart Split allocation."""
    verify_company_scope(req.company, current_user)

    # 1. Mandatory Banking Instrument Validation
    pmode = req.payment_mode
    inst_ref = (req.instrument_ref or "").strip()

    if pmode == "UPI":
        if not inst_ref:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="UPI Reference / UTR Number is mandatory",
            )
        if len(inst_ref) != 12 or not inst_ref.isalnum():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"UPI Reference must be exactly 12 alphanumeric characters (received {len(inst_ref)} chars: '{inst_ref}')",
            )

    elif pmode == "Net Banking (NEFT)":
        if not inst_ref:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Bank UTR / Transaction Reference is mandatory for NEFT/RTGS",
            )
        if len(inst_ref) < 8 or not re.match(r"^[A-Za-z0-9_-]+$", inst_ref):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"NEFT/RTGS Reference must be at least 8 alphanumeric characters (received {len(inst_ref)} chars)",
            )

    elif pmode == "Bank Cheque":
        if not inst_ref:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Cheque Number is mandatory for Cheque disbursements",
            )

    # Bank account is mandatory for non-cash disbursements
    if pmode != "Cash" and not req.bank_account:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Bank Account ledger selection is mandatory for {pmode}",
        )

    # 2. Execute Payment via Tally Gateway
    success, msg, split_meta = create_payment_transaction(
        company=req.company,
        ref=req.ref,
        vendor=req.vendor,
        payment_mode=pmode,
        payment_date=req.payment_date,
        amount=req.amount,
        bank_account=req.bank_account,
        instrument_ref=inst_ref if pmode != "Cash" else None,
        username=current_user.username,
        role=current_user.role,
        instrument_date=req.instrument_date,
        debit_group=req.debit_group or "Sundry Creditors",
    )

    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    smart_split = SmartSplitInfo(
        bill_amount_cleared=float(split_meta.get("bill_amount_cleared", req.amount)),
        advance_amount=float(split_meta.get("advance_amount", 0.0)),
        advance_ref=split_meta.get("advance_ref"),
    )

    return PaymentResponse(
        success=True,
        message=msg,
        voucher_no=split_meta.get("voucher_no"),
        smart_split=smart_split,
    )
