"""Endpoints for Purchase Bill operations (Unpaid listings with pagination, Add, Edit, Delete)."""

from __future__ import annotations

import math
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import PendingEntry, User
from backend.app.schemas import (
    PagedBillsResponse,
    BillItem,
    BillCreateRequest,
    BillEditRequest,
    BillDeleteRequest,
)
from backend.app.deps import (
    get_current_active_user,
    require_permission,
    verify_company_scope,
)
from backend.app.services import attachments, credit_terms, pending_queue, unpaid_bills, voucher_folders
from backend.app.services.tally_gateway import (
    fetch_open_companies_or_last_known,
    fetch_unpaid_bills_or_last_known,
    open_bill_for_change,
    is_tally_reachable,
    find_existing_bill,
    create_bill_transaction,
    update_bill_transaction,
    delete_bill_transaction,
)

router = APIRouter(prefix="/api/bills", tags=["Bills"])


def _normalize_date_for_filter(d_val: Any) -> str:
    """Normalize date to comparable string YYYYMMDD."""
    if not d_val:
        return ""
    clean = str(d_val).strip().replace("-", "").replace("/", "")
    if len(clean) == 8 and clean.isdigit():
        if int(clean[:4]) > 1900:  # YYYYMMDD
            return clean
        else:  # DDMMYYYY
            return f"{clean[4:]}{clean[2:4]}{clean[:2]}"
    return clean


def _get_bill_timestamps() -> dict:
    """Load exact creation/update timestamps for bills from UI logs and Forensic Audit Trail."""
    ts_map = {}
    try:
        from src.tally_service import get_ui_vouchers_log
        for l in get_ui_vouchers_log():
            ref = str(l.get("ref") or l.get("invoice_no") or "").strip().lower()
            comp = str(l.get("company") or "").strip().lower()
            ts = l.get("timestamp")
            if ref and ts:
                ts_map[(comp, ref)] = ts
                ts_map[ref] = ts
    except Exception:
        pass

    try:
        from backend.app.db import SessionLocal
        from backend.app.models import AuditLog
        with SessionLocal() as db:
            logs = db.query(AuditLog).filter(AuditLog.action.in_(["BILL_CREATE", "BILL_EDIT"])).all()
            for al in logs:
                r = str(al.target_ref or "").strip().lower()
                c = str(al.company or "").strip().lower()
                if r and al.timestamp:
                    ts_str = al.timestamp.strftime("%Y-%m-%d %H:%M:%S") if hasattr(al.timestamp, "strftime") else str(al.timestamp)
                    ts_map[(c, r)] = ts_str
                    ts_map[r] = ts_str
    except Exception:
        pass
    return ts_map


@router.get("/unpaid", response_model=None)
def get_unpaid_bills(
    company: Optional[str] = Query(None, description="Filter by company, or omit for all assigned companies"),
    search: Optional[str] = Query(None, description="Search by supplier name, bill ref, or item"),
    start_date: Optional[str] = Query(None, description="Filter bills from date (YYYY-MM-DD, DD-MM-YYYY or YYYYMMDD)"),
    end_date: Optional[str] = Query(None, description="Filter bills to date (YYYY-MM-DD, DD-MM-YYYY or YYYYMMDD)"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(10, ge=1, le=2000, description="Items per page"),
    due: Optional[str] = Query(None, pattern="^(late|week)?$", description="late: past the due date; week: due in the next 7 days"),
    sort: Optional[str] = Query(None, pattern="^(date_new|date_old|due|amount_high|amount_low|name)$"),
    format: str = Query("json", pattern="^(json|xlsx)$", description="xlsx: download every matching bill"),
    current_user: User = Depends(require_permission("unpaid_bills")),
    db: Session = Depends(get_db),
) -> PagedBillsResponse:
    """Fetch open, unpaid supplier bills with server-side pagination, search, and date range filters."""
    # Company access check must stay outside the try below, otherwise its 403
    # would be swallowed and the request would silently return an empty list.
    specific_company = bool(company and company != "ALL" and company != "🌐 All Companies")
    if specific_company:
        verify_company_scope(company, current_user)

    as_of = None
    target_companies: List[str] = []
    try:
        # Determine company scope
        if specific_company:
            target_companies = [company]
        else:
            open_comps, as_of = fetch_open_companies_or_last_known()
            if current_user.role == "admin" or (current_user.assigned_companies or "ALL") == "ALL":
                target_companies = open_comps
            else:
                allowed = [c.strip().lower() for c in current_user.assigned_companies.split(",") if c.strip()]
                target_companies = [c for c in open_comps if c.strip().lower() in allowed]

        all_unpaid, bills_as_of = fetch_unpaid_bills_or_last_known(target_companies)
        as_of = as_of or bills_as_of
    except Exception:
        all_unpaid = []

    # Bills saved while Tally was offline are unpaid too (marked pending).
    wanted = {c.strip().lower() for c in target_companies}
    for e in db.query(PendingEntry).filter(PendingEntry.kind == "bill",
                                           PendingEntry.status.in_(pending_queue.OPEN_STATUSES)).all():
        if e.company.strip().lower() in wanted:
            p = pending_queue.payload_of(e)
            all_unpaid.append({
                "company": e.company, "vendor": p.get("vendor", ""), "ref": p.get("ref", ""),
                "date": p.get("date", ""), "amount": float(p.get("amount") or 0),
                "original_amount": float(p.get("amount") or 0), "item": p.get("item"),
                "group": p.get("group"), "pending": True,
                "created_at": e.created_at.strftime("%Y-%m-%d %H:%M:%S") if e.created_at else None,
            })

    # Search filter
    if search and search.strip():
        s = search.strip().lower()
        all_unpaid = [
            b for b in all_unpaid
            if s in str(b.get("vendor", "")).lower()
            or s in str(b.get("ref", "")).lower()
            or s in str(b.get("item", "")).lower()
        ]

    # Date range filter
    if start_date and start_date.strip():
        s_norm = _normalize_date_for_filter(start_date)
        if s_norm:
            all_unpaid = [
                b for b in all_unpaid
                if _normalize_date_for_filter(b.get("date")) >= s_norm
            ]

    if end_date and end_date.strip():
        e_norm = _normalize_date_for_filter(end_date)
        if e_norm:
            all_unpaid = [
                b for b in all_unpaid
                if _normalize_date_for_filter(b.get("date")) <= e_norm
            ]

    # Due date / late (Tally's own due date, else bill date + credit days) and the Late / This week filter
    billwise_off: set = set()
    for c in target_companies:
        try:
            from backend.app.services.tally_gateway import fetch_masters
            billwise_off |= {(c, n) for n in fetch_masters(c).get("billwise_off") or []}
        except Exception:
            pass
    terms_cache: dict = {}
    unpaid_bills.add_due(all_unpaid, lambda c: terms_cache.setdefault(c, credit_terms.get_terms(db, c)))
    if due:
        all_unpaid = unpaid_bills.due_filter(all_unpaid, due)

    if sort:
        nd = lambda b: _normalize_date_for_filter(b.get("date"))  # noqa: E731
        amt = lambda b: float(b.get("amount") or 0)  # noqa: E731
        keys = {"date_new": (nd, True), "date_old": (nd, False), "due": (lambda b: str(b.get("due_date") or "9999"), False),
                "amount_high": (amt, True), "amount_low": (amt, False),
                "name": (lambda b: (str(b.get("vendor") or "").lower(), nd(b)), False)}
        key, rev = keys[sort]
        all_unpaid = sorted(all_unpaid, key=key, reverse=rev)
    if format == "xlsx":
        from datetime import date as _d
        from fastapi.responses import Response
        from backend.app.services import excel_export as xl
        rows = [[xl.dmy(_normalize_date_for_filter(b.get("date"))), b.get("company", ""), b.get("vendor", ""), b.get("ref", ""),
                 "Opening balance" if b.get("is_opening") else ("Not in Tally yet" if b.get("pending") else f"Journal {b.get('voucher_no') or ''}"),
                 b.get("item") or "", float(b.get("original_amount") or b.get("amount") or 0), float(b.get("amount") or 0),
                 xl.dmy(b.get("due_date") or ""), b.get("overdue_days") or ""] for b in all_unpaid]
        rows.append(["Total", "", "", "", "", "", "", round(sum(float(b.get("amount") or 0) for b in all_unpaid), 2)])
        title = f"Unpaid bills - {company if specific_company else 'all companies'}"
        body = xl.workbook([title, f"As of {_d.today():%d-%m-%Y}" + (f" (Tally offline: copy of {as_of})" if as_of else "")],
                           [("Unpaid bills", ["Bill date", "Company", "Supplier", "Bill no", "Tally Vch", "Item", "Bill amount",
                                              "Still to pay", "Due date", "Days late"], rows, [7, 8], [12, 18, 28, 16, 16, 22, 14, 14, 12, 10])])
        return Response(body, media_type=xl.XLSX, headers={"Content-Disposition":
                        f'attachment; filename="{xl.safe_name("Unpaid_bills_" + (company if specific_company else "All"))}.xlsx"'})

    total_amount = sum(float(b.get("amount", 0.0)) for b in all_unpaid)
    total_count = len(all_unpaid)
    total_pages = max(1, math.ceil(total_count / page_size))

    # Slice for pagination
    start_idx = (page - 1) * page_size
    end_idx = min(start_idx + page_size, total_count)
    paged_slice = all_unpaid[start_idx:end_idx]

    ts_map = _get_bill_timestamps()
    items = []
    for b in paged_slice:
        orig = float(b.get("original_amount") or b.get("amount", 0.0))
        amt = float(b.get("amount", 0.0))
        b_ref = str(b.get("ref", "")).strip()
        b_comp = b.get("company", target_companies[0] if target_companies else "Demo")

        # Resolve created_at and 12-hour formatted time
        raw_ts = b.get("created_at") or ts_map.get((b_comp.strip().lower(), b_ref.lower())) or ts_map.get(b_ref.lower())
        formatted_time = None
        if raw_ts and " " in raw_ts:
            parts = raw_ts.split(" ")
            if len(parts) >= 2:
                time_part = parts[1][:5]
                try:
                    hr, mn = map(int, time_part.split(":")[:2])
                    ampm = "AM" if hr < 12 else "PM"
                    hr12 = hr if 1 <= hr <= 12 else (12 if hr == 0 else hr - 12)
                    formatted_time = f"{hr12:02d}:{mn:02d} {ampm}"
                except Exception:
                    formatted_time = time_part

        # Bills entered directly in Tally have no entry time: show none rather than an invented one.

        items.append(
            BillItem(
                company=b_comp,
                vendor=b.get("vendor", "Unknown Vendor"),
                ref=b_ref,
                date=b.get("date") or "",
                amount=amt,
                original_amount=orig,
                item=b.get("item") or "Goods/Services",
                group=b.get("group") or "Fixed Assets",
                partially_paid=(orig > amt),
                created_at=raw_ts,
                time=formatted_time,
                pending=bool(b.get("pending")),
                voucher_no=(str(b.get("voucher_no")) if b.get("voucher_no") and not b.get("pending") else None),
                due_date=b.get("due_date") or None,
                is_opening=bool(b.get("is_opening")),
                billwise_off=(b_comp, b.get("vendor", "")) in billwise_off,
                overdue_days=b.get("overdue_days"),
                days_to_due=b.get("days_to_due"),
            )
        )

    return PagedBillsResponse(
        items=items,
        total=total_count,
        page=page,
        pages=total_pages,
        page_size=page_size,
        total_amount=total_amount,
        as_of=as_of,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_bill(
    req: BillCreateRequest,
    current_user: User = Depends(require_permission("add_bill")),
    db: Session = Depends(get_db),
) -> dict:
    """Create a new purchase bill in Tally Prime and auto-append to Excel.

    If Tally Prime cannot be reached, the bill is saved and posted later
    (response has queued=true); see services/pending_queue.py.
    """
    verify_company_scope(req.company, current_user)

    if pending_queue.waiting_bill(db, req.company, req.ref, req.vendor):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Bill #{req.ref} from {req.vendor} is already saved and waiting to be posted (see Pending).",
        )
    atts = attachments.validate_ids(db, req.attachment_ids, req.company, current_user)

    if not is_tally_reachable():
        entry = pending_queue.enqueue(db, "bill", req.model_dump(exclude={"allow_duplicate"}), current_user, "Tally Prime offline")
        attachments.link(db, atts, kind="bill", ref=req.ref, vendor=req.vendor, user=current_user, pending_id=entry.id)
        voucher_folders.record(db, tag=pending_queue.tag_of(entry), company=req.company, kind="bill",
                               details=_bill_details(req), user=current_user, atts=atts, posted=False,
                               pending_id=entry.id)
        return {
            "success": True,
            "queued": True,
            "pending_id": entry.id,
            "message": f"Tally Prime is offline. Bill #{req.ref} is saved and will be posted to Tally when it is back (see Pending).",
            "ref": req.ref,
            "company": req.company,
        }

    # Same supplier + same bill number already in Tally? Ask before posting it twice.
    if not req.allow_duplicate:
        try:
            existing = find_existing_bill(req.company, req.vendor, req.ref)
        except HTTPException:
            raise
        except Exception:
            existing = None  # could not check: do not block the user
        if existing:
            d = str(existing.get("date") or "")
            if len(d) == 8 and d.isdigit():
                d = f"{d[6:]}-{d[4:6]}-{d[:4]}"
            existing["date"] = d
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "duplicate_bill",
                    "message": (f"Bill #{req.ref} from {req.vendor} is already in Tally "
                                f"(dated {existing.get('date')}, Rs. {existing.get('amount', 0):,.2f}). "
                                "Posting it again would count it twice."),
                    "existing": existing,
                },
            )

    tag = voucher_folders.new_tag()
    success, msg = create_bill_transaction(
        narration_tag=tag,
        company=req.company,
        vendor=req.vendor,
        ref=req.ref,
        date=req.date,
        amount=req.amount,
        item=req.item,
        item_group=req.group or "Fixed Assets",
        username=current_user.username,
        role=current_user.role,
        extra_narration=attachments.narration_note(atts),
        credit_days=credit_terms.resolve(db, req.company, req.vendor, req.credit_days),
    )

    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    attachments.link(db, atts, kind="bill", ref=req.ref, vendor=req.vendor, user=current_user)
    rec = voucher_folders.record(db, tag=tag, company=req.company, kind="bill", details=_bill_details(req),
                                 user=current_user, atts=atts)

    return {"success": True, "message": msg, "ref": req.ref, "company": req.company,
            "attachments": [a.id for a in atts], "voucher_no": rec.vch_no, "vch_type": rec.vch_type,
            "folder": voucher_folders.to_dict(rec)["full_path"], "tally_id": tag}


def _bill_details(req) -> dict:
    return {"company": req.company, "date": req.date, "vendor": req.vendor, "ref": req.ref,
            "item": req.item, "group": req.group or "Fixed Assets", "amount": float(req.amount)}


@router.put("/{bill_ref}")
def edit_bill(
    bill_ref: str,
    req: BillEditRequest,
    current_user: User = Depends(require_permission("add_bill")),
    db: Session = Depends(get_db),
) -> dict:
    """Modify an existing unpaid bill in Tally Prime (Invoice reference is audit-locked)."""
    verify_company_scope(req.company, current_user)

    # Paid-bill protection, read fresh from Tally: any payment against the bill
    # (also one entered in Tally by hand) blocks the edit (409 with the reason).
    open_bill_for_change(req.company, bill_ref, "edited")

    from backend.app.models import VoucherRecord
    old_rec = next((r for r in db.query(VoucherRecord).filter(VoucherRecord.kind == "bill", VoucherRecord.status == "posted").all()
                    if r.company.strip().lower() == req.company.strip().lower()
                    and (r.ref or "").strip().lower() == bill_ref.strip().lower()), None)
    tag = old_rec.id if old_rec else voucher_folders.new_tag()
    success, msg = update_bill_transaction(
        narration_tag=tag,
        company=req.company,
        orig_ref=bill_ref,
        vendor=req.vendor,
        date=req.date,
        amount=req.amount,
        item=req.item,
        item_group=req.group or "Fixed Assets",
        username=current_user.username,
        role=current_user.role,
        credit_days=credit_terms.resolve(db, req.company, req.vendor, req.credit_days),
    )

    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    rec = voucher_folders.record(db, tag=tag, company=req.company, kind="bill", user=current_user, details={
        "company": req.company, "date": req.date, "vendor": req.vendor, "ref": bill_ref, "item": req.item,
        "group": req.group or "Fixed Assets", "amount": float(req.amount), "edited": True})

    return {"success": True, "message": msg, "ref": bill_ref, "voucher_no": rec.vch_no}


@router.delete("/{bill_ref}")
def delete_bill(
    bill_ref: str,
    req: BillDeleteRequest,
    current_user: User = Depends(require_permission("add_bill")),
    db: Session = Depends(get_db),
) -> dict:
    """Delete an open purchase bill from Tally Prime (Paid-bill protection enforced)."""
    verify_company_scope(req.company, current_user)

    # Paid-bill protection, read fresh from Tally (see edit_bill).
    open_bill_for_change(req.company, bill_ref, "deleted")

    success, msg = delete_bill_transaction(
        company=req.company,
        ref=bill_ref,
        reason=req.reason,
        username=current_user.username,
        role=current_user.role,
    )

    if not success:
        # Strict Tally delete verification: 404 when Tally reports DELETED=0
        if "not found" in msg.lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)

    attachments.mark_bill_deleted(db, req.company, bill_ref)  # files kept for audit
    voucher_folders.mark_bill_deleted(db, req.company, bill_ref, current_user)
    return {"success": True, "message": msg, "ref": bill_ref}
