"""Endpoints for Supplier statement and connected invoice journey."""

from __future__ import annotations

from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query
from backend.app.models import User
from backend.app.schemas import (
    VendorStatementResponse,
    VendorStatementItem,
)
from backend.app.deps import require_permission, verify_company_scope
from backend.app.services.statement_matching import match_bills_and_payments
from backend.app.services.tally_gateway import fetch_vendor_statement

router = APIRouter(prefix="/api/vendors", tags=["Vendors & Statements"])


@router.get("/{name}/statement", response_model=VendorStatementResponse)
def get_vendor_statement(
    name: str,
    company: str = Query(..., description="Target company"),
    current_user: User = Depends(require_permission("all_suppliers")),
) -> VendorStatementResponse:
    """Fetch complete supplier statement with connected bill-to-payment lifecycle story."""
    verify_company_scope(company, current_user)
    try:
        raw_stmt = fetch_vendor_statement(company, name)
    except HTTPException:
        raise  # Tally offline (503) or the company is not open (409): say so, never another company's data
    except Exception:
        raw_stmt = {}

    transactions = raw_stmt.get("transactions", []) if isinstance(raw_stmt, dict) else (raw_stmt or [])
    total_paid = float(raw_stmt.get("total_paid", 0.0)) if isinstance(raw_stmt, dict) else 0.0
    # debit notes (purchase returns) settle bills but are not money paid
    tx_all = raw_stmt.get("transactions", []) if isinstance(raw_stmt, dict) else []
    total_notes = round(sum(float(t.get("paid_amount") or 0) for t in tx_all if t.get("is_note")), 2)
    total_paid = round(total_paid - total_notes, 2)
    try:
        from backend.app.services.tally_gateway import fetch_masters
        billwise_off = name in (fetch_masters(company).get("billwise_off") or [])
    except Exception:
        billwise_off = False
    total_bills = float(raw_stmt.get("total_bills", 0.0)) if isinstance(raw_stmt, dict) else 0.0

    bills_raw: List[Dict[str, Any]] = []
    payments_raw: List[Dict[str, Any]] = []
    vouchers: List[VendorStatementItem] = []

    for v in transactions:
        amt = float(v.get("paid_amount") or v.get("bill_amount") or v.get("amount") or 0.0)
        v_type = str(v.get("type") or v.get("voucher_type") or "Payment")
        v_no = str(v.get("voucher_no") or "N/A")
        v_ref = str(v.get("ref") or v.get("reference") or "")
        v_item = str(v.get("item") or "")

        if not v_ref or v_ref.strip().upper() == "N/A":
            allocations = v.get("allocations", [])
            if allocations and isinstance(allocations, list):
                alloc_names = [str(a.get("name")) for a in allocations if a.get("name")]
                if alloc_names:
                    v_ref = ", ".join(alloc_names)
            if not v_ref and v_item:
                v_ref = v_item

        inst = str(v.get("instrument") or ("Bank/Transfer" if v_type.lower() == "payment" else "Invoice"))

        # Backward compatibility
        vouchers.append(
            VendorStatementItem(
                date=str(v.get("date", "N/A")),
                voucher_type=v_type,
                voucher_no=v_no,
                reference=v_ref or "N/A",
                amount=amt,
                instrument=inst,
            )
        )

        if float(v.get("bill_amount", 0.0)) > 0 or v_type.lower() in ["journal", "purchase"]:
            bills_raw.append(v)
        elif float(v.get("paid_amount", 0.0)) > 0 or v_type.lower() in ["payment", "receipt"]:
            payments_raw.append(v)

    invoices, unlinked_payments = match_bills_and_payments(bills_raw, payments_raw)

    # Sort invoices newest first for clear auditing
    invoices.sort(key=lambda inv: str(inv.bill_date), reverse=True)

    closing_balance = float(raw_stmt.get("closing_balance", 0.0)) if isinstance(raw_stmt, dict) else (total_bills - total_paid - total_notes)

    return VendorStatementResponse(
        company=company,
        vendor=name,
        total_paid=total_paid,
        total_notes=total_notes,
        billwise_off=billwise_off,
        total_bills=total_bills,
        closing_balance=closing_balance,
        invoices=invoices,
        unlinked_payments=unlinked_payments,
        vouchers=vouchers,
    )
