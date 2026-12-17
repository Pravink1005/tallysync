"""Bill images / PDFs and payment proofs (see services/attachments.py)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_admin, verify_company_scope, require_any_permission
from backend.app.models import Attachment, User
from backend.app.services import attachments as svc
from backend.app.services import voucher_folders

router = APIRouter(prefix="/api/attachments", tags=["Attachments"])


def _can_add(user: User) -> None:
    """Anyone who may enter a bill, payment, invoice, receipt or journal may attach its file."""
    require_any_permission("add_bill", "pay_bill", "add_invoice", "receive_payment", "journal")(user)


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload(
    company: str = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Upload one JPG / PNG / PDF (max 10 MB). Returns its id to send with the bill or payment."""
    _can_add(current_user)
    verify_company_scope(company, current_user)
    data = await file.read(svc.MAX_BYTES + 1)
    att = svc.save_upload(db, company=company, filename=file.filename or "file", data=data, user=current_user)
    return svc.to_dict(att)


@router.get("")
def list_attachments(
    company: str = Query(...),
    ref: Optional[str] = Query(None),
    kind: Optional[str] = Query(None, pattern="^(bill|payment|receipt|invoice|journal)$"),
    include_old: bool = Query(False),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    verify_company_scope(company, current_user)
    return [svc.to_dict(a) for a in svc.list_for(db, company=company, ref=ref, kind=kind, include_old=include_old)]


@router.get("/usage")
def get_usage(current_user: User = Depends(require_admin)) -> Dict[str, Any]:
    return svc.usage()


def _get(db: Session, att_id: str, user: User) -> Attachment:
    att = db.get(Attachment, att_id)
    if att is None or (att.status == "unlinked" and att.uploaded_by != user.username):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found.")
    verify_company_scope(att.company, user)
    return att


@router.get("/{att_id}/file")
def get_file(
    att_id: str,
    download: bool = Query(False),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """The file itself (opened inside TallyFlow; only for users with access to its company)."""
    att = _get(db, att_id, current_user)
    path = svc.file_path(att)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The file is missing from the attachments folder.")
    svc._audit(current_user, "ATTACHMENT_VIEWED", att,
               f"{'Downloaded' if download else 'Viewed'} {att.original_name} [{att.id}]")
    return FileResponse(path, media_type=att.mime, filename=att.original_name,
                        content_disposition_type="attachment" if download else "inline")


class LinkRequest(BaseModel):
    company: str
    kind: str = Field(..., pattern="^(bill|payment|receipt|invoice|journal)$")
    ref: str = Field(..., min_length=1)
    vendor: str = ""
    ids: List[str] = Field(..., min_length=1)


@router.post("/link")
def link_more(req: LinkRequest, current_user: User = Depends(get_current_active_user),
              db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """Add files to an existing bill / payment (e.g. from Unpaid Bills)."""
    _can_add(current_user)
    verify_company_scope(req.company, current_user)
    atts = svc.validate_ids(db, req.ids, req.company, current_user)
    svc.link(db, atts, kind=req.kind, ref=req.ref, vendor=req.vendor, user=current_user)
    voucher_folders.attach_more(db, req.company, req.kind, req.ref, atts)
    return [svc.to_dict(a) for a in atts]


class ReplaceRequest(BaseModel):
    new_id: str


@router.post("/{att_id}/replace")
def replace_file(att_id: str, req: ReplaceRequest, current_user: User = Depends(get_current_active_user),
                 db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Replace a file with a new upload; the old one is kept as a previous version."""
    _can_add(current_user)
    old = _get(db, att_id, current_user)
    if old.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a current file can be replaced.")
    new = svc.validate_ids(db, [req.new_id], old.company, current_user)[0]
    svc.replace(db, old, new, current_user)
    voucher_folders.attach_more(db, new.company, new.kind or "bill", new.ref or "", [new])
    return svc.to_dict(new)
