"""Manual Journal (F7) vouchers for CAs and authorised accountants.

Supports multi-line balanced (Debit = Credit) non-cash accounting adjustments such as depreciation,
expense accruals, provisions, and ledger reclassifications, while blocking Bank/Cash accounts and
Sundry Creditors/Debtors so Bank Reconciliation, GST, TDS, and party bills stay clean.
"""

from __future__ import annotations

import json
import uuid
from datetime import date as _date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Literal, Tuple

from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.models import JournalEntry, User
from backend.app.services import attachments, direct_entry, tally_gateway
from src.audit_service import log_activity

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


class JournalLine(BaseModel):
    side: Literal["Dr", "Cr"]
    ledger: str = Field(..., min_length=1, max_length=120)
    amount: float = Field(..., gt=0)
    new_group: str = Field(default="", max_length=120)
    new_group_parent: str = Field(default="", max_length=120)


class JournalRequest(BaseModel):
    company: str = Field(..., min_length=1)
    date: str = Field(..., min_length=10, max_length=10)
    lines: List[JournalLine] = Field(..., min_length=2, max_length=50)
    reference: str = Field(default="", max_length=80)
    narration: str = Field(..., min_length=1, max_length=400)
    attachment_ids: List[str] = Field(default_factory=list)


class DeleteJournalRequest(BaseModel):
    company: str = Field(..., min_length=1)
    reason: str = Field(default="", max_length=300)


def _err(msg: str, code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> HTTPException:
    return HTTPException(code, msg)


def _money(val: Any) -> Decimal:
    try:
        return Decimal(str(val)).quantize(CENT)
    except (InvalidOperation, ValueError):
        raise _err("Enter valid positive amounts.")


def _validate_structure(req: JournalRequest) -> Tuple[str, str, List[Tuple[JournalLine, Decimal]], List[Tuple[JournalLine, Decimal]], Decimal]:
    try:
        _date.fromisoformat(req.date)
    except ValueError:
        raise _err("The voucher date must be YYYY-MM-DD.")
    narration = " ".join((req.narration or "").split())
    if len(narration) < 2:
        raise _err("Enter a narration explaining this Journal entry (for the audit trail).")
    reference = " ".join((req.reference or "").split())

    dr_items: List[Tuple[JournalLine, Decimal]] = []
    cr_items: List[Tuple[JournalLine, Decimal]] = []
    dr_keys: set[str] = set()
    cr_keys: set[str] = set()

    for ln in req.lines:
        clean_name = " ".join((ln.ledger or "").split())
        if not clean_name:
            raise _err("Choose or enter a ledger name on every line.")
        amt = _money(ln.amount)
        if amt <= ZERO:
            raise _err(f"Amount on '{clean_name}' must be greater than 0.")
        k = direct_entry._key(clean_name)
        if ln.side == "Dr":
            dr_keys.add(k)
            dr_items.append((ln.model_copy(update={"ledger": clean_name}), amt))
        else:
            cr_keys.add(k)
            cr_items.append((ln.model_copy(update={"ledger": clean_name}), amt))

    if not dr_items or not cr_items:
        raise _err("A Journal needs at least one Debit (Dr) line and one Credit (Cr) line.")
    overlap = dr_keys & cr_keys
    if overlap:
        sample = next((ln.ledger for ln, _ in dr_items if direct_entry._key(ln.ledger) in overlap), "")
        raise _err(f"'{sample}' cannot appear on both Debit and Credit in the same Journal.")

    sum_dr = sum((a for _, a in dr_items), ZERO)
    sum_cr = sum((a for _, a in cr_items), ZERO)
    if sum_dr != sum_cr:
        diff = abs(sum_dr - sum_cr)
        raise _err(f"Debit (Rs. {sum_dr:,.2f}) and Credit (Rs. {sum_cr:,.2f}) do not match (difference Rs. {diff:,.2f}).")

    books = tally_gateway.fetch_books_from(req.company)
    if books and req.date < books:
        raise _err(f"The books of {req.company} begin on {books}. Pick a date from then onwards.")

    return reference, narration, dr_items, cr_items, sum_dr


def _blocked_ledger_reason(key: str, display_name: str, masters: Dict[str, Any]) -> str:
    banks = {direct_entry._key(n) for n in [*(masters.get("bank_ledgers") or []), *(masters.get("banks") or [])]}
    cash = {direct_entry._key(n) for n in [*(masters.get("cash") or []), *(masters.get("cash_ledgers") or [])]}
    if key in banks or key in cash:
        return (f"'{display_name}' is a Bank or Cash account and cannot be used in Journal (F7). "
                "Use Payment (F5), Receipt (F6), or Bank Reconciliation instead.")
    vendors = {direct_entry._key(n) for n in masters.get("vendors") or []}
    customers = {direct_entry._key(n) for n in masters.get("customers") or []}
    if key in vendors:
        return f"'{display_name}' is a Supplier. Use Add Bill (F9) or Pay Bill (F5) so GST, TDS, and bills stay accurate."
    if key in customers:
        return f"'{display_name}' is a Customer. Use Add Invoice (F8) or Receive Payment (F6) so GST and collections stay accurate."
    details = masters.get("ledger_details") or {}
    parent = direct_entry._key((details.get(display_name) or {}).get("parent") or "")
    if not parent:
        parent = next(
            (direct_entry._key(d.get("parent") or "") for n, d in details.items() if direct_entry._key(n) == key),
            "",
        )
    if parent in direct_entry.NOT_HERE:
        return f"'{display_name}' ({parent}) cannot be used in Journal (F7)."
    return ""


def _to_dict(row: JournalEntry) -> Dict[str, Any]:
    try:
        lines = json.loads(row.lines_json or "[]")
    except ValueError:
        lines = []
    try:
        att_ids = json.loads(row.attachment_ids or "[]")
    except ValueError:
        att_ids = []
    return {
        "id": row.id,
        "company": row.company,
        "master_id": row.master_id or "",
        "date": row.voucher_date,
        "reference": row.reference or "",
        "narration": row.narration or "",
        "total": float(row.total or 0.0),
        "dr": [l for l in lines if l.get("side") == "Dr"],
        "cr": [l for l in lines if l.get("side") == "Cr"],
        "attachments": att_ids,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "undone": row.undone_at is not None,
        "undone_by": row.undone_by,
        "undo_reason": row.undo_reason,
    }


def post(db: Session, user: User, req: JournalRequest) -> Dict[str, Any]:
    """Validate, ensure any new ledgers/groups exist in Tally, post Journal (F7), save history, and clear cache."""
    tally_gateway.ensure_tally_online()
    reference, narration, dr_items, cr_items, total = _validate_structure(req)
    masters = tally_gateway.fetch_masters(req.company)
    names = {direct_entry._key(n): n for n in masters.get("all_ledgers") or []}

    new_ledgers: Dict[str, Tuple[str, str, str]] = {}

    def resolve_side(items: List[Tuple[JournalLine, Decimal]]) -> List[Tuple[str, Decimal]]:
        out: List[Tuple[str, Decimal]] = []
        for ln, amt in items:
            k = direct_entry._key(ln.ledger)
            if k in names:
                canon = names[k]
                blocked = _blocked_ledger_reason(k, canon, masters)
                if blocked:
                    raise _err(blocked)
                out.append((canon, amt))
            else:
                if k in new_ledgers:
                    prev_name, prev_grp, prev_inside = new_ledgers[k]
                    if ln.new_group.strip():
                        grp, inside = direct_entry.resolve_new_group(masters, ln.new_group, ln.new_group_parent)
                        if direct_entry._key(grp) != direct_entry._key(prev_grp) or direct_entry._key(inside) != direct_entry._key(prev_inside):
                            raise _err(f"Conflicting Tally Groups given for new ledger '{prev_name}'.")
                    out.append((prev_name, amt))
                    continue
                if not ln.new_group.strip():
                    raise _err(f"'{ln.ledger}' is not a ledger in {req.company}. Choose a Tally group to create it.")
                grp, inside = direct_entry.resolve_new_group(masters, ln.new_group, ln.new_group_parent)
                new_ledgers[k] = (ln.ledger, grp, inside)
                out.append((new_ledgers[k][0], amt))
        return out

    dr_resolved = resolve_side(dr_items)
    cr_resolved = resolve_side(cr_items)
    atts = attachments.validate_ids(db, req.attachment_ids, req.company, user)

    from src.tally_service import create_journal_voucher, ensure_master_ledger

    for _k, (lname, grp, inside) in new_ledgers.items():
        direct_entry.create_group_if_needed(req.company, grp, inside)
        made = tally_gateway.execute_tally_write(
            ensure_master_ledger, req.company, lname, grp,
            tally_gateway._tally_host(), tally_gateway._tally_port(),
        )
        if not made.get("success"):
            raise _err(f"Tally could not create ledger '{lname}': {made.get('line_error') or 'unknown error'}", 400)

    tally_narr = narration + (f" {attachments.narration_note(atts)}" if atts else "")
    res = tally_gateway.execute_tally_write(
        create_journal_voucher,
        req.company, req.date, dr_resolved, cr_resolved,
        reference=reference, narration=tally_narr,
        host=tally_gateway._tally_host(), port=tally_gateway._tally_port(),
    )
    if not res.get("success"):
        raise _err(res.get("line_error") or "Tally Prime did not accept this Journal voucher.", 400)

    master_id = str(res.get("master_id") or "").strip()
    jid = f"jrn_{uuid.uuid4().hex[:12]}"
    att_ref = f"JRN-{master_id or jid}"
    if atts:
        attachments.link(db, atts, kind="journal", ref=att_ref, vendor="Journal", user=user)

    serialized_lines = (
        [{"side": "Dr", "ledger": n, "amount": float(a)} for n, a in dr_resolved]
        + [{"side": "Cr", "ledger": n, "amount": float(a)} for n, a in cr_resolved]
    )
    entry = JournalEntry(
        id=jid,
        company=req.company,
        master_id=master_id,
        voucher_date=req.date,
        reference=reference,
        narration=narration,
        total=float(total),
        lines_json=json.dumps(serialized_lines),
        attachment_ids=json.dumps([a.id for a in atts]),
        created_by=user.username,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    summary = f"Journal {req.date} for Rs. {total:,.2f}: {narration}"
    if reference:
        summary = f"Journal #{reference} ({req.date}) Rs. {total:,.2f}: {narration}"

    log_activity(
        username=user.username,
        role=user.role,
        action="JOURNAL_CREATED",
        company=req.company,
        target_ref=reference or att_ref,
        new_values={
            "id": jid,
            "master_id": master_id,
            "date": req.date,
            "reference": reference,
            "narration": narration,
            "total": float(total),
            "dr": [{"ledger": n, "amount": float(a)} for n, a in dr_resolved],
            "cr": [{"ledger": n, "amount": float(a)} for n, a in cr_resolved],
            "attachments": [a.id for a in atts],
        },
        diff_summary=summary,
        status="SUCCESS",
    )
    tally_gateway.forget_company_reads(req.company)
    tally_gateway.clear_read_cache()

    return {
        **_to_dict(entry),
        "success": True,
        "message": f"Journal voucher (Rs. {total:,.2f}) posted to {req.company} in Tally Prime.",
    }


def list_recent(db: Session, company: str) -> List[Dict[str, Any]]:
    """Return recent Journals created via TallyFlow for `company`, newest first."""
    rows = db.query(JournalEntry).order_by(JournalEntry.created_at.desc()).all()
    want = direct_entry._key(company)
    return [_to_dict(r) for r in rows if direct_entry._key(r.company) == want][:100]


def delete(db: Session, user: User, company: str, entry_or_master_id: str, reason: str = "") -> Dict[str, Any]:
    """Delete / reverse a TallyFlow-posted Journal from Tally by MasterID."""
    key = (entry_or_master_id or "").strip()
    if not key:
        raise _err("Missing Journal identifier.")
    want = direct_entry._key(company)
    rows = [r for r in db.query(JournalEntry).all() if direct_entry._key(r.company) == want]
    entry = next((r for r in rows if r.id == key or (r.master_id and r.master_id == key)), None)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Journal '{key}' was not found for {company}.")
    if entry.undone_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This Journal has already been deleted from Tally.")
    if user.role != "admin" and entry.created_by != user.username:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an administrator or the person who posted this Journal may delete it.")
    if not (entry.master_id or "").strip():
        raise HTTPException(status.HTTP_409_CONFLICT, "Tally did not give a MasterID for this Journal, so delete it inside Tally Prime.")

    tally_gateway.ensure_tally_online()
    from src.tally_service import delete_single_voucher

    res = tally_gateway.execute_tally_write(
        delete_single_voucher,
        entry.company, entry.voucher_date, "Journal", "",
        host=tally_gateway._tally_host(), port=tally_gateway._tally_port(),
        master_id=entry.master_id,
    )
    if not res.get("success"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, res.get("line_error") or res.get("message") or "Tally did not delete the Journal.")

    clean_reason = " ".join((reason or "").split()) or "Reversed from Recent Journals"
    entry.undone_at = datetime.now()
    entry.undone_by = user.username
    entry.undo_reason = clean_reason
    db.commit()

    attachments.mark_deleted(db, entry.company, "journal", f"JRN-{entry.master_id}")
    log_activity(
        username=user.username,
        role=user.role,
        action="JOURNAL_DELETED",
        company=entry.company,
        target_ref=entry.reference or f"JRN-{entry.master_id}",
        old_values={"id": entry.id, "master_id": entry.master_id, "date": entry.voucher_date, "total": entry.total, "narration": entry.narration},
        new_values={"master_id": entry.master_id, "reason": clean_reason},
        diff_summary=f"Deleted Journal #{entry.reference or entry.master_id} (Rs. {entry.total:,.2f}): {clean_reason}",
        status="SUCCESS",
    )
    tally_gateway.forget_company_reads(entry.company)
    tally_gateway.clear_read_cache()

    return {"success": True, "id": entry.id, "master_id": entry.master_id, "message": "Journal deleted from Tally Prime."}
