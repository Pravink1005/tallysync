"""Customers (debtors): unpaid invoices, customer statements and Receive Payment.

Sales invoices are made in Tally (GST, e-invoice); TallyFlow reads them and records the
money received as Tally Receipt vouchers set against the invoice.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import require_permission, verify_company_scope
from backend.app.models import User
from backend.app.services import attachments, credit_terms, receipts, tally_gateway, unpaid_bills, voucher_folders
from backend.app.services.statement_matching import match_bills_and_payments
from backend.app.services.supplier_report import iso
from src.audit_service import log_activity

router = APIRouter(prefix="/api/customers", tags=["Customers"])


def _company_open(company: str) -> None:
    tally_gateway.ensure_tally_online()
    if company not in tally_gateway.fetch_open_companies():
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Company '{company}' is not open in Tally Prime. Open it in Tally and try again.")


def _invoice_rows(db: Session, company: str) -> List[Dict[str, Any]]:
    rows = tally_gateway.fetch_unpaid_invoices([company])
    for r in rows:
        r["customer"] = r["vendor"]
    terms = credit_terms.get_terms(db, company, "customer")
    return unpaid_bills.add_due(rows, lambda _c: terms)


@router.get("/unpaid")
def unpaid_invoices(
    company: str = Query(...),
    customer: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    due: Optional[str] = Query(None, pattern="^(late|week)?$"),
    current_user: User = Depends(require_permission("customers")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Sales invoices not fully received, with due date / late (Tally's own due date, else invoice date + credit days)."""
    verify_company_scope(company, current_user)
    _company_open(company)
    rows = _invoice_rows(db, company)
    if customer:
        rows = [r for r in rows if r["customer"].strip().lower() == customer.strip().lower()]
    if search and search.strip():
        s = search.strip().lower()
        rows = [r for r in rows if s in r["customer"].lower() or s in str(r["ref"]).lower()]
    if due:
        rows = unpaid_bills.due_filter(rows, due)
    keep = ("company", "customer", "ref", "date", "amount", "original_amount", "paid_amount", "voucher_no",
            "due_date", "due_source", "overdue_days", "days_to_due", "payments")
    items = [{k: r.get(k) for k in keep} for r in rows]
    for i in items:
        i["date"] = iso(i["date"])
    return {
        "company": company, "items": items, "count": len(items),
        "total": round(sum(i["amount"] for i in items), 2),
        "late_total": round(sum(i["amount"] for i in items if i["overdue_days"]), 2),
        "late_count": sum(1 for i in items if i["overdue_days"]),
    }


@router.get("/{name}/statement")
def customer_statement(
    name: str,
    company: str = Query(...),
    current_user: User = Depends(require_permission("customers")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Every invoice of the customer with the receipts that settled it, and receipts not against an invoice."""
    verify_company_scope(company, current_user)
    _company_open(company)
    txs = tally_gateway.fetch_customer_transactions(company, [name]).get(name, [])
    invs = [t for t in txs if float(t.get("bill_amount") or 0) > 0]
    recs = [t for t in txs if float(t.get("bill_amount") or 0) <= 0 and float(t.get("paid_amount") or 0) > 0]
    invoices, advances = match_bills_and_payments(invs, recs)
    terms = credit_terms.get_terms(db, company, "customer")
    rows = []
    for inv in sorted(invoices, key=lambda i: str(i.bill_date), reverse=True):
        d = iso(inv.bill_date)
        due, src = credit_terms.due_date(d, unpaid_bills._tally_due(invs, inv), terms, name)
        rows.append({
            "invoice_ref": inv.bill_ref, "date": d, "vch_no": inv.voucher_no, "amount": round(inv.bill_amount, 2),
            "received": round(inv.paid_amount, 2), "balance": round(inv.balance_amount, 2),
            "status": {"SETTLED": "Received", "PARTIALLY_PAID": "Partly received"}.get(inv.status, "Not received"),
            "due_date": due if inv.balance_amount > 0.01 else "", "due_source": src,
            "receipts": [{"vch_no": p.voucher_no, "date": iso(p.date), "amount": round(p.amount, 2),
                          "ref": p.reference or ""} for p in inv.payments],
        })
    return {
        "company": company, "customer": name, "invoices": rows,
        "advances": [{"vch_no": a.voucher_no, "date": iso(a.date), "amount": round(a.amount, 2), "ref": a.reference or ""}
                     for a in advances],
        "total_invoiced": round(sum(r["amount"] for r in rows), 2),
        "total_received": round(sum(float(t.get("paid_amount") or 0) for t in recs), 2),
        "balance": round(sum(float(t.get("bill_amount") or 0) - float(t.get("paid_amount") or 0) for t in txs), 2),
    }


class ReceiptRequest(BaseModel):
    company: str
    customer: str = Field(..., min_length=1)
    invoice_ref: str = Field("", description="Invoice the money is for; empty = advance / on account")
    receipt_mode: str = Field(..., pattern="^(Cash|UPI|Bank Cheque|Net Banking \\(NEFT\\))$")
    receipt_date: str
    amount: float = Field(..., gt=0, description="Money actually received")
    bank_account: Optional[str] = None
    instrument_ref: Optional[str] = None
    instrument_date: Optional[str] = None
    tds_amount: float = Field(0.0, ge=0, description="TDS the customer deducted")
    writeoff_amount: float = Field(0.0, ge=0, description="Small difference written off as discount")
    attachment_ids: List[str] = Field(default_factory=list)


@router.get("/receipt-rules")
def receipt_rules(current_user: User = Depends(require_permission("receive_payment")),
                  db: Session = Depends(get_db)) -> Dict[str, Any]:
    return receipts.get_rules(db)


@router.post("/receipts", status_code=status.HTTP_201_CREATED)
def receive_payment(
    req: ReceiptRequest,
    current_user: User = Depends(require_permission("receive_payment")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Record money received from a customer as a Tally Receipt (against the invoice, or on account)."""
    from backend.app.routers.payments import validate_instrument
    from src.tally_service import ensure_master_ledger, post_single_receipt

    verify_company_scope(req.company, current_user)
    inst_ref = validate_instrument(SimpleNamespace(payment_mode=req.receipt_mode, instrument_ref=req.instrument_ref,
                                                   bank_account=req.bank_account))
    date_iso = iso(req.receipt_date)
    if not date_iso:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Receipt date is not valid.")
    _company_open(req.company)
    masters = tally_gateway.fetch_masters(req.company)
    customer = next((c for c in masters.get("customers") or [] if c.strip().lower() == req.customer.strip().lower()), None)
    if not customer:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"'{req.customer}' is not a customer (Sundry Debtors) in {req.company}.")
    atts = attachments.validate_ids(db, req.attachment_ids, req.company, current_user)

    # decide on a fresh read of Tally
    tally_gateway.forget_company_reads(req.company)
    invoice = None
    if req.invoice_ref.strip():
        invoice = next((r for r in tally_gateway.fetch_unpaid_invoices([req.company])
                        if r["vendor"] == customer and str(r["ref"]).strip().lower() == req.invoice_ref.strip().lower()), None)
        if invoice is None:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Invoice '{req.invoice_ref}' of {customer} is not open in Tally "
                                "(already received in full, or not in Tally).")
    rules = receipts.get_rules(db)
    total = receipts.check_amounts(req.amount, req.tds_amount, req.writeoff_amount, invoice, req.invoice_ref.strip(), rules)

    cash_names = {c.strip().lower() for c in masters.get("cash") or [] if c} | {"cash"}
    if req.receipt_mode == "Cash":
        txs = tally_gateway.fetch_customer_transactions(req.company, [customer]).get(customer, [])
        receipts.check_cash(req.amount, receipts.cash_received_on(txs, date_iso, cash_names), customer,
                            f"{date_iso[8:10]}-{date_iso[5:7]}-{date_iso[:4]}")

    all_ledgers = list(masters.get("all_ledgers") or [])
    account = ((masters.get("cash") or ["Cash"])[0] if req.receipt_mode == "Cash" else req.bank_account)
    real_banks = masters.get("bank_ledgers")
    if req.receipt_mode != "Cash" and real_banks is not None and account not in real_banks:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"'{account}' is not a bank ledger in {req.company}. Choose one of: {', '.join(real_banks) or 'none (create it in Tally)'}.")
    tds_ledger = wo_ledger = ""
    if req.tds_amount > 0:
        tds_ledger = receipts.pick_ledger(all_ledgers, ["tds", "receivable"], receipts.TDS_LEDGER) or receipts.TDS_LEDGER
    if req.writeoff_amount > 0:
        wo_ledger = receipts.pick_ledger(all_ledgers, ["discount", "allowed"], receipts.WRITEOFF_LEDGER) or receipts.WRITEOFF_LEDGER

    tag = voucher_folders.new_tag()
    mode_text = {"Net Banking (NEFT)": "NEFT/RTGS", "Bank Cheque": "Cheque"}.get(req.receipt_mode, req.receipt_mode)
    narration = (f"Received from {customer} ({mode_text})" + (f" Ref/Inst No: {inst_ref}" if inst_ref else "")
                 + (f" [Against Invoice: {invoice['ref']}]" if invoice else " [On Account]")
                 + (f" TDS {req.tds_amount:,.2f}" if req.tds_amount else "")
                 + (f" Written off {req.writeoff_amount:,.2f}" if req.writeoff_amount else "")
                 + (" " + attachments.narration_note(atts) if atts else ""))

    def _post():
        for name, group in ((tds_ledger, "Current Assets"), (wo_ledger, "Indirect Expenses")):
            if name and name not in all_ledgers:  # never re-file an existing ledger
                ensure_master_ledger(req.company, name, group, tally_gateway._tally_host(), tally_gateway._tally_port())
        return post_single_receipt(
            req.company, date_iso, customer, req.amount, account, invoice_ref=invoice["ref"] if invoice else "",
            tds_amount=req.tds_amount, tds_ledger=tds_ledger, writeoff_amount=req.writeoff_amount,
            writeoff_ledger=wo_ledger, narration=narration, narration_tag=tag,
            host=tally_gateway._tally_host(), port=tally_gateway._tally_port())

    res = tally_gateway.execute_tally_write(_post)
    if not res.get("success"):
        err = res.get("line_error") or res.get("message") or "Tally rejected the receipt."
        if any(w in err.lower() for w in ["date", "period", "financial year"]):
            err += " (TallyPrime EDU accepts only the 1st, 2nd and 31st of a month; the date must be in the financial year.)"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Tally did not accept the receipt: {err}")
    tally_gateway.forget_company_reads(req.company)

    link_ref = invoice["ref"] if invoice else "On Account"
    attachments.link(db, atts, kind="receipt", ref=link_ref, vendor=customer, user=current_user)
    details = {"company": req.company, "date": date_iso.replace("-", ""), "vendor": customer, "ref": link_ref,
               "mode": mode_text, "account": account, "instrument_ref": inst_ref, "instrument_date": req.instrument_date or "",
               "amount": float(req.amount), "tds": float(req.tds_amount), "writeoff": float(req.writeoff_amount),
               "settled": float(total)}
    rec = voucher_folders.record(db, tag=tag, company=req.company, kind="receipt", details=details,
                                 user=current_user, atts=atts)
    try:
        log_activity(username=current_user.username, role=current_user.role, action="RECEIPT_POSTED",
                     company=req.company, target_ref=link_ref, new_values=details, status="SUCCESS",
                     diff_summary=f"Received Rs. {req.amount:,.2f} from {customer} ({mode_text}) against {link_ref}"
                                  + (f", TDS Rs. {req.tds_amount:,.2f}" if req.tds_amount else "")
                                  + (f", written off Rs. {req.writeoff_amount:,.2f}" if req.writeoff_amount else "")
                                  + (f" - Tally Receipt {rec.vch_no}" if rec.vch_no else ""))
    except Exception:
        pass
    balance_after = round(float(invoice["amount"]) - total, 2) if invoice else None
    return {
        "success": True,
        "message": f"Received {receipts._money(req.amount)} from {customer}"
                   + (f" against invoice {invoice['ref']}" if invoice else " (advance / on account)") + ".",
        "voucher_no": rec.vch_no, "vch_type": rec.vch_type or "Receipt", "tally_id": tag,
        "settled": total, "invoice_balance_after": balance_after,
    }
