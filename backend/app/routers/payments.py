"""Endpoints for Bill Settlement and Payment Recording with Smart Split overpayment allocation."""

from __future__ import annotations

import re
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import User
from backend.app.schemas import PaymentRequest, PaymentResponse, SmartSplitInfo
from backend.app.deps import get_current_active_user, require_permission, verify_company_scope
from backend.app.services import attachments, cash_limit, pending_queue
from backend.app.services.tally_gateway import create_payment_transaction, is_tally_reachable

router = APIRouter(prefix="/api/payments", tags=["Payments"])


@router.get("/cash-status")
def cash_status(
    company: str = Query(...),
    vendor: str = Query(...),
    date: str = Query(...),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> dict:
    """Cash rules and the cash already paid to this supplier on that day."""
    verify_company_scope(company, current_user)
    return cash_limit.status_for(db, company, vendor, date)


def validate_instrument(req: PaymentRequest) -> str:
    """Check UTR / cheque / bank fields for the payment mode. Returns the cleaned reference."""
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
    return inst_ref


@router.post("", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def record_payment(
    req: PaymentRequest,
    current_user: User = Depends(require_permission("pay_bill")),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    """Record payment settlement with instrument validation and atomic Smart Split allocation.

    Saved and posted later (queued=true) when Tally Prime cannot be reached, or
    when the bill being paid was itself saved offline and is not in Tally yet.
    """
    verify_company_scope(req.company, current_user)

    # 1. Mandatory Banking Instrument Validation
    pmode = req.payment_mode
    inst_ref = validate_instrument(req)

    # 2. Cash rules: one cash payment above the limit is refused (no exceptions);
    #    the day's cash to a supplier above the day limit needs the user's confirmation.
    if pmode == "Cash":
        cash_limit.check_payment(
            db, company=req.company, supplier=req.vendor, date=req.payment_date, amount=req.amount,
            user=current_user, confirm_day_notice=req.confirm_over_limit,
        )

    # Payment proofs (optional): the user's own uploads for this company
    atts = attachments.validate_ids(db, req.attachment_ids, req.company, current_user)
    link_ref = req.ref if req.ref and req.ref != "On Account" else f"{req.vendor} {req.payment_date}"

    # 3. Tally offline, or the bill is still waiting: save now, post later
    reason = None
    if pending_queue.waiting_bill(db, req.company, req.ref):
        reason = f"bill #{req.ref} is waiting to be posted"
    elif not is_tally_reachable():
        reason = "Tally Prime offline"
    if reason:
        entry = pending_queue.enqueue(db, "payment", req.model_dump(), current_user, reason)
        attachments.link(db, atts, kind="payment", ref=link_ref, vendor=req.vendor, user=current_user,
                         pending_id=entry.id)
        why = ("Tally Prime is offline" if reason == "Tally Prime offline"
               else f"Bill #{req.ref} is not in Tally yet")
        return PaymentResponse(
            success=True,
            queued=True,
            pending_id=entry.id,
            message=f"{why}. The payment is saved and will be posted after it (see Pending).",
            smart_split=SmartSplitInfo(bill_amount_cleared=0.0, advance_amount=0.0),
        )

    # 4. Execute Payment via Tally Gateway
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
        extra_narration=attachments.narration_note(atts),
    )

    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    attachments.link(db, atts, kind="payment", ref=link_ref, vendor=req.vendor, user=current_user)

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
