"""Customers (debtors): unpaid invoices, customer statements and Receive Payment.

Sales invoices are made in Tally (GST, e-invoice); TallyFlow reads them and records the
money received as Tally Receipt vouchers set against the invoice.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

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
    keep = ("company", "customer", "ref", "date", "amount", "original_amount", "paid_amount", "notes_amount", "voucher_no",
            "due_date", "due_source", "overdue_days", "days_to_due", "payments", "is_opening")
    items = [{k: r.get(k) for k in keep} for r in rows]
    off = set(tally_gateway.fetch_masters(company).get("billwise_off") or [])
    for i in items:
        i["billwise_off"] = i["customer"] in off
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
                          "ref": p.reference or "", "type": p.voucher_type, "is_note": p.is_note} for p in inv.payments],
            "is_opening": bool(inv.is_opening),
        })
    return {
        "company": company, "customer": name, "invoices": rows,
        "advances": [{"vch_no": a.voucher_no, "date": iso(a.date), "amount": round(a.amount, 2), "ref": a.reference or "",
                      "type": a.voucher_type, "is_note": a.is_note} for a in advances],
        "billwise_off": name in set(tally_gateway.fetch_masters(company).get("billwise_off") or []),
        "total_notes": round(sum(float(t.get("paid_amount") or 0) for t in recs if t.get("is_note")), 2),
        "total_invoiced": round(sum(r["amount"] for r in rows), 2),
        "total_received": round(sum(float(t.get("paid_amount") or 0) for t in recs if not t.get("is_note")), 2),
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
            billwise=customer not in set(masters.get("billwise_off") or []),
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


# ---------------------------------------------------------------------------- Add Invoice

class InvoiceRequest(BaseModel):
    company: str
    customer: str = Field(..., min_length=1, description="Existing customer, or a new name (created in Tally)")
    customer_group: str = Field("Sundry Debtors", description="Group for a NEW customer (inside Sundry Debtors; created if new)")
    invoice_no: str = Field("", description="Empty = next automatic number (INV/2026-27/001)")
    invoice_date: str
    sales_ledger: str = Field(..., min_length=1, description="Sales / income ledger (created under Sales Accounts if new)")
    description: str = Field("", max_length=200)
    amount: float = Field(..., gt=0, description="Amount before GST")
    gst_rate: float = Field(0, ge=0, description="0 = no GST; else 5, 12, 18 or 28")
    gst_kind: str = Field("intra", pattern="^(intra|inter)$", description="intra: CGST + SGST; inter: IGST")
    credit_days: Optional[int] = Field(None, ge=0, le=365)


def _all_customer_txs(company: str, customers: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    return tally_gateway.fetch_customer_transactions(company, customers) if customers else {}


@router.get("/invoice-setup")
def invoice_setup(
    company: str = Query(...),
    invoice_date: Optional[str] = Query(None),
    current_user: User = Depends(require_permission("add_invoice")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Everything the Add Invoice screen needs: next number, customers, groups, income ledgers, credit days."""
    from datetime import date as _date
    from backend.app.services import invoices
    verify_company_scope(company, current_user)
    _company_open(company)
    d = iso(invoice_date) if invoice_date else _date.today().isoformat()
    m = tally_gateway.fetch_masters(company)
    customers = list(m.get("customers") or [])
    refs = invoices.invoice_refs(_all_customer_txs(company, customers))
    return {
        "company": company,
        "next_invoice_no": invoices.next_number(db, company, d, refs),
        "customers": customers,
        "customer_groups": list(m.get("debtor_groups") or ["Sundry Debtors"]),
        "income_ledgers": list(m.get("income_ledgers") or []),
        "gst_rates": list(invoices.GST_RATES),
        "credit_days": credit_terms.get_terms(db, company, "customer"),
    }


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
def create_invoice(
    req: InvoiceRequest,
    current_user: User = Depends(require_permission("add_invoice")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Post a sales invoice to Tally. A new customer / group / sales ledger is created first
    (create only; existing ones are never changed)."""
    from backend.app.services import invoices
    from src.tally_service import create_master_if_new, post_sales_invoice

    verify_company_scope(req.company, current_user)
    d = iso(req.invoice_date)
    if not d:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invoice date is not valid.")
    if req.gst_rate and req.gst_rate not in invoices.GST_RATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "GST rate must be 5, 12, 18 or 28 %.")
    _company_open(req.company)
    tally_gateway.forget_company_reads(req.company)
    tally_gateway.clear_read_cache()  # masters too: a ledger may have been added in Tally
    m = tally_gateway.fetch_masters(req.company)
    details = m.get("ledger_details") or {}
    by_norm = {invoices.norm(n): n for n in details}

    # customer: existing (any case / spacing) or new
    customers = list(m.get("customers") or [])
    customer = next((c for c in customers if invoices.norm(c) == invoices.norm(req.customer)), None)
    new_customer = customer is None
    if new_customer:
        other = by_norm.get(invoices.norm(req.customer))
        if other:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"'{other}' already exists in Tally under '{details[other].get('parent')}', not as a customer. "
                                "Use another name, or move that ledger under Sundry Debtors in Tally.")
        customer = " ".join(req.customer.split())
    groups = list(m.get("debtor_groups") or ["Sundry Debtors"])
    group = next((g for g in groups if invoices.norm(g) == invoices.norm(req.customer_group)), None)
    new_group = new_customer and group is None
    if new_group:
        group = " ".join(req.customer_group.split()) or "Sundry Debtors"

    # sales / income ledger
    income = list(m.get("income_ledgers") or [])
    sales = next((x for x in income if invoices.norm(x) == invoices.norm(req.sales_ledger)), None)
    new_sales = sales is None
    if new_sales:
        other = by_norm.get(invoices.norm(req.sales_ledger))
        if other:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"'{other}' is under '{details[other].get('parent')}' in Tally, not a sales / income ledger.")
        sales = " ".join(req.sales_ledger.split())

    # invoice number: automatic or typed, never twice
    per_customer = _all_customer_txs(req.company, customers)
    refs = invoices.invoice_refs(per_customer)
    invoice_no = " ".join(req.invoice_no.split()) or invoices.next_number(db, req.company, d, refs)
    if invoices.norm(invoice_no) in {invoices.norm(r) for r in refs}:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Invoice number {invoice_no} is already in Tally for {req.company}. Use another number.")

    # GST
    tax_amounts = invoices.gst_lines(req.amount, req.gst_rate, req.gst_kind) if req.gst_rate else []
    tax_ledgers: List[Tuple[str, float, bool]] = []
    for kind, amt in tax_amounts:
        name, is_new = invoices.tax_ledger(kind, list(m.get("tax_ledgers") or []))
        tax_ledgers.append((name, amt, is_new))
    total = round(req.amount + sum(a for _k, a in tax_amounts), 2)
    days = req.credit_days if req.credit_days is not None else credit_terms.days_for(
        credit_terms.get_terms(db, req.company, "customer"), customer)

    tag = voucher_folders.new_tag()
    host, port = tally_gateway._tally_host(), tally_gateway._tally_port()

    def _post():
        created = []
        steps = []
        if new_group:
            steps.append(("GROUP", group, "Sundry Debtors", False))
        if new_customer:
            steps.append(("LEDGER", customer, group, True))
        if new_sales:
            steps.append(("LEDGER", sales, "Sales Accounts", False))
        steps += [("LEDGER", n, "Duties & Taxes", False) for n, _a, is_new in tax_ledgers if is_new]
        for kind, name, parent, billwise in steps:
            r = create_master_if_new(req.company, kind, name, parent, billwise, host, port)
            if not r.get("success") and "already exists" not in str(r.get("line_error") or "").lower():
                return {"success": False, "line_error": f"Could not create {kind.lower()} '{name}': {r.get('line_error') or r.get('message')}"}
            created.append(f"{'group' if kind == 'GROUP' else 'ledger'} {name}")
        res = post_sales_invoice(req.company, d, customer, invoice_no, sales, req.amount,
                                 [(n, a) for n, a, _new in tax_ledgers], days,
                                 narration=(req.description.strip() or f"Invoice {invoice_no} to {customer}"),
                                 narration_tag=tag, host=host, port=port,
                                 billwise=new_customer or customer not in set(m.get("billwise_off") or []))
        res["created"] = created
        return res

    res = tally_gateway.execute_tally_write(_post)
    tally_gateway.clear_read_cache()
    if not res.get("success"):
        err = res.get("line_error") or res.get("message") or "Tally rejected the invoice."
        if any(w in err.lower() for w in ["date", "period", "financial year"]):
            err += " (TallyPrime EDU accepts only the 1st, 2nd and 31st of a month; the date must be in the financial year.)"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Tally did not accept the invoice: {err}")
    invoices.remember_number(db, req.company, invoice_no)

    details_rec = {"company": req.company, "date": d.replace("-", ""), "vendor": customer, "ref": invoice_no,
                   "item": req.description or sales, "group": sales, "amount": float(req.amount),
                   "gst": ", ".join(f"{k} {a:,.2f}" for k, a in tax_amounts), "total": total,
                   "credit_days": days}
    rec = voucher_folders.record(db, tag=tag, company=req.company, kind="invoice", details=details_rec, user=current_user)
    try:
        log_activity(username=current_user.username, role=current_user.role, action="INVOICE_CREATED",
                     company=req.company, target_ref=invoice_no, new_values=details_rec, status="SUCCESS",
                     diff_summary=f"Invoice {invoice_no} to {customer} for Rs. {total:,.2f}"
                                  + (f" (incl. GST Rs. {total - req.amount:,.2f})" if tax_amounts else "")
                                  + (f"; created {', '.join(res['created'])}" if res.get("created") else "")
                                  + (f" - Tally Sales {rec.vch_no}" if rec.vch_no else ""))
    except Exception:
        pass
    return {
        "success": True, "invoice_no": invoice_no, "customer": customer, "total": total,
        "taxable": round(req.amount, 2), "taxes": [{"name": n, "amount": a} for n, a, _x in tax_ledgers],
        "voucher_no": rec.vch_no, "vch_type": rec.vch_type or "Sales", "tally_id": tag,
        "credit_days": days, "created": res.get("created", []),
        "message": f"Invoice {invoice_no} for {receipts._money(total)} saved to {customer}.",
    }
