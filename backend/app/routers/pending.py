"""Bills and payments saved while Tally Prime was offline (Pending screen)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_permission, verify_company_scope
from backend.app.models import PendingEntry, User
from backend.app.schemas import BillCreateRequest, PaymentRequest
from backend.app.services import pending_queue

router = APIRouter(prefix="/api/pending", tags=["Saved while Tally offline"])

_PERMISSION = {"bill": "add_bill", "payment": "pay_bill", "invoice": "add_invoice", "receipt": "receive_payment"}


class PostRequest(BaseModel):
    ids: Optional[List[str]] = None  # omit: post everything waiting


def _check_permission(entry: PendingEntry, user: User) -> None:
    require_permission(_PERMISSION[entry.kind])(user)
    verify_company_scope(entry.company, user)


@router.get("/summary")
def get_summary(current_user: User = Depends(require_permission("pending")), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Counts for the badge/banner: waiting, failed, and whether Tally is reachable now."""
    return pending_queue.summary(db, current_user)


@router.get("")
def list_entries(
    show: str = Query("open", pattern="^(open|posted|cancelled|all)$"),
    current_user: User = Depends(require_permission("pending")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Saved entries, in the order they will be posted (bills first, oldest first)."""
    q = pending_queue.visible_query(db, current_user)
    if show == "open":
        q = q.filter(PendingEntry.status.in_(pending_queue.OPEN_STATUSES))
        entries = pending_queue.post_order(q.all())
    else:
        if show != "all":
            q = q.filter(PendingEntry.status == show)
        entries = q.order_by(PendingEntry.created_at.desc()).limit(500).all()
    return [pending_queue.to_dict(e) for e in entries]


@router.post("/post")
def post_entries(
    req: PostRequest,
    current_user: User = Depends(require_permission("pending")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Post waiting entries to Tally Prime now (all of them, or the given ids)."""
    for entry in pending_queue.visible_query(db, current_user).filter(
            PendingEntry.status.in_(pending_queue.OPEN_STATUSES)).all():
        if not req.ids or entry.id in req.ids:
            _check_permission(entry, current_user)
    result = pending_queue.post_all(db, current_user, req.ids)
    if result["stopped_offline"] and not result["posted"] and not result["failed"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tally Prime is still offline. Your entries are safe and will be posted when it is back.",
        )
    return result


@router.put("/{entry_id}")
def edit_entry(
    entry_id: str,
    payload: Dict[str, Any],
    current_user: User = Depends(require_permission("pending")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Change a waiting (or failed) entry before it is posted. Same checks as Add Bill / Pay Bill."""
    entry = pending_queue.get_visible(db, current_user, entry_id)
    _check_permission(entry, current_user)
    if entry.kind in ("invoice", "receipt"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"A saved {entry.kind} cannot be edited here. Delete it and enter it again.")
    model = BillCreateRequest if entry.kind == "bill" else PaymentRequest
    try:
        clean = model(**{**payload, "company": entry.company}).model_dump()
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(x) for x in first.get("loc", []))
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{field}: {first.get('msg')}")
    if entry.kind == "payment":
        from backend.app.routers.payments import validate_instrument
        from backend.app.services import cash_limit
        validate_instrument(PaymentRequest(**clean))
        if clean.get("payment_mode") == "Cash":
            err = cash_limit.single_limit_error(cash_limit.get_rule(db), clean.get("amount") or 0)
            if err:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=err)
    return pending_queue.to_dict(pending_queue.update_entry(db, entry, clean, current_user))


@router.delete("/{entry_id}")
def delete_entry(
    entry_id: str,
    current_user: User = Depends(require_permission("pending")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delete a waiting entry so it is never posted (kept in the audit log)."""
    entry = pending_queue.get_visible(db, current_user, entry_id)
    _check_permission(entry, current_user)
    return pending_queue.to_dict(pending_queue.cancel_entry(db, entry, current_user))
