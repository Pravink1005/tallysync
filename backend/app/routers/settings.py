"""Administrator settings (cash limit rule, where data is saved)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_admin
from backend.app.models import User
from backend.app.services import cash_limit

router = APIRouter(prefix="/api/settings", tags=["Settings"])


class CashRule(BaseModel):
    single_limit: float = Field(10000.0, ge=1, description="One cash payment may not be above this (no exceptions)")
    day_notice: bool = Field(True, description="Tell the user when a supplier's cash for the day goes above day_limit")
    day_limit: float = Field(10000.0, ge=1)


@router.get("/cash-limit")
def get_cash_limit(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return cash_limit.get_rule(db)


@router.put("/cash-limit")
def put_cash_limit(rule: CashRule, current_user: User = Depends(require_admin),
                   db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Change the cash rules (administrators only; recorded in the audit log)."""
    return cash_limit.save_rule(db, rule.model_dump(), current_user)


# Fixed list: the browser names a key, never a path.
_LOCATIONS = [
    ("vouchers", "Voucher folders", "vouchers", "One folder per bill / payment: Company > Date > Type_Vch-No, with a details PDF and the attached files"),
    ("attachments", "Bill images and payment proofs", "attachments", "Every file attached to a bill or payment (never deleted)"),
    ("excel", "Excel copy of bills and payments", "data/input", "Per company"),
    ("database", "Database", ".state", "Users, audit log, entries saved while Tally was offline, settings (tallyflow_system.db)"),
    ("backups", "Backups", "backups", "Database backup before each update (last 5) and a copy of every attached file"),
    ("logs", "Logs", "logs", "errors.log and app.log, for support"),
    ("updates", "Update logs", "updates", "Update checks and installer runs"),
]


def _usage(path: Path) -> Dict[str, int]:
    files = size = 0
    for root, _dirs, names in os.walk(path):
        for n in names:
            try:
                size += os.path.getsize(os.path.join(root, n))
                files += 1
            except OSError:
                pass
    return {"files": files, "bytes": size}


@router.get("/storage")
def get_storage(current_user: User = Depends(require_admin)) -> Dict[str, Any]:
    """Where TallyFlow saves everything on this PC (administrators)."""
    from src.app_paths import get_data_dir
    root = get_data_dir()
    items: List[Dict[str, Any]] = []
    for key, label, rel, what in _LOCATIONS:
        path = root / rel
        items.append({"key": key, "label": label, "path": str(path), "what": what, "exists": path.exists(),
                      **(_usage(path) if path.exists() else {"files": 0, "bytes": 0})})
    return {"root": str(root), "items": items, "can_open": sys.platform == "win32"}


class OpenRequest(BaseModel):
    key: str


@router.post("/storage/open")
def open_storage(req: OpenRequest, current_user: User = Depends(require_admin)) -> Dict[str, Any]:
    """Open one of the folders above in Windows Explorer on the TallyFlow PC."""
    from src.app_paths import get_data_dir
    root = get_data_dir()
    rel = "." if req.key == "root" else next((r for k, _l, r, _w in _LOCATIONS if k == req.key), None)
    if rel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown folder.")
    path = (root / rel).resolve()
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"Open it on the TallyFlow PC: {path}")
    os.startfile(str(path))  # noqa: S606 - local desktop app, path is one of our own folders
    return {"opened": str(path)}


class CreditTerms(BaseModel):
    company: str
    side: str = Field("supplier", pattern="^(supplier|customer)$", description="supplier: bills you pay; customer: invoices you collect")
    default: int = Field(30, ge=0, le=365, description="Days for suppliers without their own")
    suppliers: Dict[str, int] = Field(default_factory=dict, description="Supplier name -> credit days")


@router.get("/credit-days")
def get_credit_days(company: str, side: str = "supplier", current_user: User = Depends(get_current_active_user),
                    db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Credit days for due dates: company default and per-supplier days (Add Bill fills them in)."""
    from backend.app.deps import verify_company_scope
    from backend.app.services import credit_terms
    verify_company_scope(company, current_user)
    side = side if side in credit_terms.SIDES else "supplier"
    return {"company": company, "side": side, **credit_terms.get_terms(db, company, side)}


@router.put("/credit-days")
def put_credit_days(req: CreditTerms, current_user: User = Depends(require_admin),
                    db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Change credit days (administrators; recorded in the audit log)."""
    from backend.app.deps import verify_company_scope
    from backend.app.services import credit_terms
    verify_company_scope(req.company, current_user)
    for name, days in req.suppliers.items():
        if not 0 <= int(days) <= 365:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{name}: credit days must be 0 to 365.")
    saved = credit_terms.save_terms(db, req.company, req.model_dump(exclude={"company", "side"}), current_user, req.side)
    return {"company": req.company, "side": req.side, **saved}


class ReceiptRules(BaseModel):
    writeoff_limit: float = Field(100.0, ge=0, le=10000, description="Small difference that may be written off on a receipt")


@router.get("/receipt-rules")
def get_receipt_rules(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    from backend.app.services import receipts
    return receipts.get_rules(db)


@router.put("/receipt-rules")
def put_receipt_rules(req: ReceiptRules, current_user: User = Depends(require_admin),
                      db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Change the write-off limit (administrators; in the audit log). The cash limit is the law (s.269ST)."""
    from backend.app.services import receipts
    return receipts.save_rules(db, req.writeoff_limit, current_user)



class InvoicePrefix(BaseModel):
    company: str
    prefix: str = Field(..., min_length=1, max_length=12, description="e.g. INV or SK: numbers become SK/2026-27/001")


@router.get("/invoice-prefix")
def get_invoice_prefix(company: str, current_user: User = Depends(get_current_active_user),
                       db: Session = Depends(get_db)) -> Dict[str, Any]:
    from backend.app.deps import verify_company_scope
    from backend.app.services import invoices
    verify_company_scope(company, current_user)
    p = invoices.get_prefix(db, company)
    return {"company": company, "prefix": p, "example": f"{invoices.series(_today(), p)}001"}


@router.put("/invoice-prefix")
def put_invoice_prefix(req: InvoicePrefix, current_user: User = Depends(require_admin),
                       db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Change the invoice number prefix of a company (administrators; in the audit log)."""
    from backend.app.deps import verify_company_scope
    from backend.app.services import invoices
    from src.audit_service import log_activity
    verify_company_scope(req.company, current_user)
    old = invoices.get_prefix(db, req.company)
    try:
        p = invoices.save_prefix(db, req.company, req.prefix)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    try:
        log_activity(username=current_user.username, role=current_user.role, action="INVOICE_PREFIX_CHANGED",
                     company=req.company, target_ref="invoice numbers", old_values={"prefix": old}, new_values={"prefix": p},
                     diff_summary=f"Invoice number prefix {old} -> {p}", status="SUCCESS")
    except Exception:
        pass
    return {"company": req.company, "prefix": p, "example": f"{invoices.series(_today(), p)}001"}


def _today() -> str:
    from datetime import date
    return date.today().isoformat()
