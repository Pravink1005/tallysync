"""Voucher folders: <data dir>/vouchers/<Company>/<YYYY-MM-DD>/<Type>_Vch-<No>/."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_admin, verify_company_scope
from backend.app.models import User, VoucherRecord
from backend.app.services import voucher_folders

router = APIRouter(prefix="/api/vouchers", tags=["Voucher folders"])


@router.get("")
def list_vouchers(
    company: str = Query(...),
    ref: Optional[str] = Query(None),
    kind: Optional[str] = Query(None, pattern="^(bill|payment)$"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Bills / payments entered through TallyFlow with their Tally Vch No. and folder."""
    verify_company_scope(company, current_user)
    out = []
    for rec in db.query(VoucherRecord).order_by(VoucherRecord.created_at.desc()).all():
        if rec.company.strip().lower() != company.strip().lower():
            continue
        if ref is not None and (rec.ref or "").strip().lower() != ref.strip().lower():
            continue
        if kind and rec.kind != kind:
            continue
        out.append(voucher_folders.to_dict(rec))
    return out


class RefreshRequest(BaseModel):
    company: str


@router.post("/refresh")
def refresh(req: RefreshRequest, current_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Re-read voucher numbers from Tally (it may renumber) and rename folders that changed."""
    from backend.app.services.tally_gateway import ensure_tally_online
    ensure_tally_online()
    return voucher_folders.refresh(db, req.company, current_user)

