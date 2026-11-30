"""Change or delete a sales invoice / receipt already in Tally (Customers side).

Everything is decided on a fresh read of Tally and a voucher is only ever touched by its MasterID:
  * an invoice can be changed or deleted only while nothing has been received against it;
  * a receipt can be deleted (the invoice it settled is open again) and, when it is a plain
    one-bank-ledger receipt without TDS / write-off, edited;
  * an edit is "delete the old voucher, post the new one" inside one Tally write; if Tally rejects the
    new voucher the original is posted back, so a failed edit never loses the voucher.
"""

from __future__ import annotations

import re
from datetime import date as _date
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status

from backend.app.services import invoices, tally_gateway
from backend.app.services.statement_matching import match_bills_and_payments
from backend.app.services.supplier_report import iso

_TAG = re.compile(r"\s*\[TF-[0-9A-Fa-f]+\]")


def _409(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, msg)


def resolve_customer(company: str, name: str) -> str:
    m = tally_gateway.fetch_masters(company)
    hit = next((c for c in m.get("customers") or [] if c.strip().lower() == (name or "").strip().lower()), None)
    if not hit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"'{name}' is not a customer (Sundry Debtors) in {company}.")
    return hit


def fresh_transactions(company: str, customer: str) -> List[Dict[str, Any]]:
    tally_gateway.forget_company_reads(company)
    tally_gateway.clear_read_cache()
    return list(tally_gateway.fetch_customer_transactions(company, [customer]).get(customer, []))


def split(txs: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    invs = [t for t in txs if float(t.get("bill_amount") or 0) > 0]
    recs = [t for t in txs if float(t.get("bill_amount") or 0) <= 0 and float(t.get("paid_amount") or 0) > 0]
    return invs, recs


# ----------------------------------------------------------------------------- invoices

def invoice_problem(raw: Optional[Dict[str, Any]], item: Any, ref: str, action: str) -> str:
    """Why the invoice may not be changed / deleted, '' when it may."""
    if raw is None or item is None:
        return f"Invoice '{ref}' was not found in Tally for this customer."
    if raw.get("is_opening"):
        return f"Invoice '{ref}' is an opening balance (in the customer's ledger in Tally). Change it in Tally."
    if str(raw.get("type") or "").strip().lower() != "sales":
        return f"'{ref}' is a {raw.get('type') or 'voucher'}, not a Sales invoice, so it cannot be {action} here."
    if not str(raw.get("master_id") or "").strip():
        return f"Could not identify invoice '{ref}' exactly in Tally; {action.rstrip('d')} it in Tally."
    if item.payments:
        n = len(item.payments)
        return (f"{n} receipt{'s' if n != 1 else ''} / credit note{'s' if n != 1 else ''} {'are' if n != 1 else 'is'} against invoice '{ref}'. "
                f"Delete or change {'them' if n != 1 else 'it'} first, then the invoice can be {action}.")
    return ""


def find_invoice(company: str, customer: str, ref: str, action: str) -> Tuple[Dict[str, Any], Any]:
    """(the Tally voucher, its matched invoice) for an invoice that may be changed; raises 404 / 409 otherwise."""
    txs = fresh_transactions(company, customer)
    invs, recs = split(txs)
    matched, _adv = match_bills_and_payments(invs, recs)
    want = (ref or "").strip().lower()
    item = next((i for i in matched if str(i.bill_ref).strip().lower() == want), None)
    raw = None
    if item is not None:
        try:
            raw = invs[int(str(item.bill_id).rsplit("-", 1)[1])]
        except (IndexError, ValueError):
            raw = None
    problem = invoice_problem(raw, item, ref, action)
    if problem:
        raise HTTPException(status.HTTP_404_NOT_FOUND if item is None else status.HTTP_409_CONFLICT, problem)
    return raw, item


def _credit_days(raw: Dict[str, Any]) -> Optional[int]:
    d = iso(raw.get("date"))
    for a in raw.get("allocations") or []:
        due = iso(a.get("due_date"))
        if d and due:
            days = (_date.fromisoformat(due) - _date.fromisoformat(d)).days
            return days if days > 0 else None
    return None


def invoice_detail(raw: Dict[str, Any], customer: str, masters: Dict[str, Any]) -> Dict[str, Any]:
    """What Add Invoice needs to edit this invoice: lines, the GST kind and a best-guess rate."""
    tax_names = {n.strip().lower() for n in masters.get("tax_ledgers") or []}
    credits = [(n, round(a, 2)) for n, a in raw.get("ledger_amounts") or [] if n.strip().lower() != customer.strip().lower() and a > 0]
    is_tax = lambda n: n.strip().lower() in tax_names or any(w in n.lower() for w in ("gst", "igst", "cgst", "sgst"))  # noqa: E731
    sales = [(n, a) for n, a in credits if not is_tax(n)]
    taxes = [(n, a) for n, a in credits if is_tax(n)]
    base, tax_total = sum(a for _n, a in sales), sum(a for _n, a in taxes)
    rate = round(tax_total / base * 100, 2) if base > 0 and tax_total > 0 else 0.0
    nearest = min(invoices.GST_RATES, key=lambda r: abs(r - rate)) if rate else 0
    guess = float(nearest) if rate and abs(nearest - rate) < 0.05 else rate
    narr = _TAG.sub("", raw.get("narration") or "").strip()
    default_narr = narr.lower().startswith("invoice ") and " to " in narr.lower()
    return {
        "invoice_no": raw.get("ref") or "", "invoice_date": iso(raw.get("date")), "credit_days": _credit_days(raw),
        "gst_kind": "inter" if any("igst" in n.lower() for n, _a in taxes) else "intra",
        "gst_rate_guess": guess,
        "lines": [{"ledger": n, "amount": a, "description": ("" if default_narr or len(sales) != 1 else narr), "gst_rate": guess} for n, a in sales],
    }


def restore_invoice_fn(company: str, customer: str, raw: Dict[str, Any]):
    """Posts the original invoice voucher back (used when the edited one is rejected)."""
    def _restore() -> Dict[str, Any]:
        from src.tally_service import post_sales_invoice
        lines = [(n, a) for n, a in raw.get("ledger_amounts") or [] if n.strip().lower() != customer.strip().lower() and a > 0]
        return post_sales_invoice(company, raw.get("date") or "", customer, raw.get("ref") or "", lines[0][0], lines[0][1], [],
                                  _credit_days(raw), narration=raw.get("narration") or "", narration_tag="",
                                  host=tally_gateway._tally_host(), port=tally_gateway._tally_port(),
                                  billwise=bool(raw.get("allocations")), lines=lines)
    return _restore


# ----------------------------------------------------------------------------- receipts

def receipt_shape(raw: Dict[str, Any], customer: str) -> Optional[Dict[str, Any]]:
    """For a plain receipt (one bank / cash ledger, no TDS / write-off, at most one bill allocation):
    {"account", "amount", "invoice_ref"}; None when it has more lines than Receive Payment can rebuild."""
    debits = [(n, -a) for n, a in raw.get("ledger_amounts") or [] if n.strip().lower() != customer.strip().lower() and a < 0]
    allocs = raw.get("allocations") or []
    if len(debits) != 1 or len(allocs) > 1:
        return None
    ref = ""
    if allocs and str(allocs[0].get("type") or "").lower() == "agst ref":
        ref = str(allocs[0].get("name") or "")
    return {"account": debits[0][0], "amount": round(debits[0][1], 2), "invoice_ref": ref}


def receipt_can_delete(raw: Optional[Dict[str, Any]]) -> bool:
    return bool(raw) and str(raw.get("type") or "").strip().lower() == "receipt" and not raw.get("is_note") \
        and bool(str(raw.get("master_id") or "").strip()) and not raw.get("is_opening")


def find_receipt(company: str, customer: str, master_id: str, action: str) -> Dict[str, Any]:
    txs = fresh_transactions(company, customer)
    _invs, recs = split(txs)
    raw = next((r for r in recs if str(r.get("master_id") or "").strip() == str(master_id).strip()), None)
    if raw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This receipt is no longer in Tally for this customer (already changed or deleted).")
    if not receipt_can_delete(raw):
        raise _409(f"This is a {raw.get('type') or 'voucher'}, not a receipt, so it cannot be {action} here.")
    return raw


def restore_receipt_fn(company: str, customer: str, raw: Dict[str, Any], shape: Dict[str, Any]):
    def _restore() -> Dict[str, Any]:
        from src.tally_service import post_single_receipt
        return post_single_receipt(company, raw.get("date") or "", customer, shape["amount"], shape["account"],
                                   invoice_ref=shape["invoice_ref"], narration=raw.get("narration") or "", narration_tag="",
                                   billwise=bool(raw.get("allocations")), host=tally_gateway._tally_host(), port=tally_gateway._tally_port())
    return _restore


# ----------------------------------------------------------------------------- delete in Tally

def delete_voucher(company: str, raw: Dict[str, Any], vch_type: str) -> None:
    """Delete exactly this voucher (by MasterID). Raises 409 when Tally does not report it deleted."""
    from src.tally_service import delete_single_voucher
    res = delete_single_voucher(company=company, vch_date=raw.get("date") or "", vch_type=vch_type, vch_no=str(raw.get("voucher_no") or ""),
                                host=tally_gateway._tally_host(), port=tally_gateway._tally_port(), master_id=str(raw.get("master_id") or ""))
    if int(res.get("deleted") or 0) < 1:
        raise _409(res.get("line_error") or f"Tally did not delete the {vch_type.lower()}; it may have been changed in Tally. Refresh and try again.")


# ----------------------------------------------------------------------------- orchestration (used by the routes)

def _log(user: Any, action: str, company: str, ref: str, old: Dict[str, Any], summary: str) -> None:
    from src.audit_service import log_activity
    try:
        log_activity(username=user.username, role=user.role, action=action, company=company, target_ref=ref,
                     old_values=old, diff_summary=summary, status="SUCCESS")
    except Exception:
        pass


def delete_invoice(db: Any, user: Any, company: str, customer: str, ref: str, reason: str) -> Dict[str, Any]:
    from backend.app.services import customer_posting as cp, voucher_folders
    cp.company_open(company)
    customer = resolve_customer(company, customer)
    raw, item = find_invoice(company, customer, ref, "deleted")
    tally_gateway.execute_tally_write(lambda: delete_voucher(company, raw, "Sales"))
    tally_gateway.clear_read_cache()
    voucher_folders.mark_bill_deleted(db, company, raw.get("ref") or ref, user, kind="invoice")
    invoices.remember_number(db, company, raw.get("ref") or ref)   # a deleted invoice's number is never given out again
    amt = float(item.bill_amount)
    _log(user, "INVOICE_DELETED", company, raw.get("ref") or ref,
         {"customer": customer, "invoice_no": raw.get("ref"), "amount": amt, "date": raw.get("date"), "reason": reason or ""},
         f"Deleted invoice {raw.get('ref')} of {customer} for Rs. {amt:,.2f} ({reason or 'no reason given'})")
    return {"success": True, "ref": raw.get("ref") or ref, "message": f"Invoice {raw.get('ref') or ref} deleted. Its number is not used again."}


def edit_invoice(db: Any, user: Any, req: Any) -> Dict[str, Any]:
    from backend.app.services import customer_posting as cp, voucher_folders
    cp.company_open(req.company)
    customer = resolve_customer(req.company, req.customer)
    raw, item = find_invoice(req.company, customer, req.original_ref, "changed")
    if " ".join(req.customer.split()).lower() != customer.lower():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The customer of an invoice cannot be changed. Delete the invoice and enter it again.")
    ref = raw.get("ref") or req.original_ref
    old = {"customer": customer, "invoice_no": ref, "amount": float(item.bill_amount), "date": raw.get("date"),
           "lines": [{"ledger": n, "amount": a} for n, a in raw.get("ledger_amounts") or [] if n.strip().lower() != customer.lower()]}
    replace = {"delete": lambda: delete_voucher(req.company, raw, "Sales"), "restore": restore_invoice_fn(req.company, customer, raw), "old": old}
    tag = voucher_folders.tag_for(db, req.company, "invoice", ref)
    return cp.post_invoice(db, req, user, tag, invoice_no=ref, replace=replace)


def delete_receipt(db: Any, user: Any, company: str, customer: str, master_id: str, reason: str) -> Dict[str, Any]:
    from backend.app.services import customer_posting as cp, voucher_folders
    cp.company_open(company)
    customer = resolve_customer(company, customer)
    raw = find_receipt(company, customer, master_id, "deleted")
    tally_gateway.execute_tally_write(lambda: delete_voucher(company, raw, "Receipt"))
    tally_gateway.clear_read_cache()
    shape = receipt_shape(raw, customer)
    link = (shape or {}).get("invoice_ref") or "On Account"
    voucher_folders.mark_deleted_by_vch(db, company, "receipt", str(raw.get("voucher_no") or ""))
    amt = float(raw.get("paid_amount") or 0)
    _log(user, "RECEIPT_DELETED", company, link,
         {"customer": customer, "voucher_no": raw.get("voucher_no"), "amount": amt, "date": raw.get("date"), "against": link, "reason": reason or ""},
         f"Deleted receipt {raw.get('voucher_no')} of Rs. {amt:,.2f} from {customer} ({reason or 'no reason given'})")
    return {"success": True, "message": f"Receipt of Rs. {amt:,.2f} deleted." + (f" Invoice {link} is open again." if link != "On Account" else "")}


def edit_receipt(db: Any, user: Any, req: Any) -> Dict[str, Any]:
    from backend.app.services import customer_posting as cp, voucher_folders
    cp.company_open(req.company)
    customer = resolve_customer(req.company, req.customer)
    raw = find_receipt(req.company, customer, req.master_id, "changed")
    shape = receipt_shape(raw, customer)
    if shape is None:
        raise _409("This receipt has TDS, a write-off or several parts, so it cannot be edited here. Delete it and enter it again.")
    if req.tds_amount > 0 or req.writeoff_amount > 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "TDS and write-off cannot be added when editing a receipt. Delete it and enter it again.")
    if " ".join(req.customer.split()).lower() != customer.lower():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The customer of a receipt cannot be changed.")
    if (req.invoice_ref or "").strip().lower() != shape["invoice_ref"].strip().lower():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The invoice of a receipt cannot be changed. Delete the receipt and enter it again.")
    d = iso(raw.get("date")) or ""
    was_cash = shape["account"].strip().lower() in {c.strip().lower() for c in tally_gateway.fetch_masters(req.company).get("cash") or []} | {"cash"}
    old = {"customer": customer, "voucher_no": raw.get("voucher_no"), "amount": shape["amount"], "date": raw.get("date"),
           "account": shape["account"], "against": shape["invoice_ref"] or "On Account"}
    replace = {"delete": lambda: delete_voucher(req.company, raw, "Receipt"), "restore": restore_receipt_fn(req.company, customer, raw, shape),
               "old": old, "old_total": shape["amount"], "invoice_ref": shape["invoice_ref"],
               "cash_date": d if was_cash else "", "cash_amount": shape["amount"]}
    tag = voucher_folders.tag_for_vch(db, req.company, "receipt", str(raw.get("voucher_no") or ""))
    return cp.post_receipt(db, req, user, tag, replace=replace)


def receipt_prefill(raw: Dict[str, Any], shape: Dict[str, Any], cash_names: set) -> Dict[str, Any]:
    """The mode, bank and reference of a receipt, for the edit form (read back from the voucher and its narration)."""
    narr = raw.get("narration") or ""
    m = re.search(r"\((Cash|UPI|Cheque|NEFT/RTGS)\)", narr)
    mode = {"Cash": "Cash", "UPI": "UPI", "Cheque": "Bank Cheque", "NEFT/RTGS": "Net Banking (NEFT)"}.get(m.group(1) if m else "", "")
    if shape["account"].strip().lower() in cash_names:
        mode = "Cash"
    ref = re.search(r"Ref/Inst No:\s*(\S+)", narr)
    return {"account": shape["account"], "mode": mode or "Net Banking (NEFT)", "instrument_ref": ref.group(1) if ref else ""}
