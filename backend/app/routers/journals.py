"""Endpoints for manual Journal (F7) vouchers."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import require_permission, verify_company_scope
from backend.app.models import User
from backend.app.services import journals

router = APIRouter(prefix="/api/journals", tags=["Journals"])
PERM = require_permission("journal")


@router.get("")
def list_journals(
    company: str = Query(...),
    current_user: User = Depends(PERM),
    db: Session = Depends(get_db),
) -> Dict[str, List[Dict[str, Any]]]:
    """List recent Journal (F7) vouchers created via TallyFlow for `company`."""
    verify_company_scope(company, current_user)
    return {"items": journals.list_recent(db, company)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_journal(
    req: journals.JournalRequest,
    current_user: User = Depends(PERM),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Validate and post a balanced Debit = Credit Journal (F7) voucher to Tally Prime."""
    verify_company_scope(req.company, current_user)
    return journals.post(db, current_user, req)


@router.delete("/{entry_id}")
def delete_journal(
    entry_id: str,
    body: journals.DeleteJournalRequest = Body(...),
    current_user: User = Depends(PERM),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delete / reverse a posted Journal (F7) voucher from Tally Prime by MasterID or entry ID."""
    verify_company_scope(body.company, current_user)
    return journals.delete(db, current_user, body.company, entry_id, body.reason)
