"""Bill images / PDFs and payment proofs.

Files are stored in <data dir>/attachments/<company>/<year>/<month>/ (never in
Tally). Each file gets an id (TF-ATT-XXXXXXXX), a SHA-256 fingerprint (proves
it was not changed later) and a row in the attachments table. The id is
written into the Tally voucher narration as [Doc: TF-ATT-...].

Flow: the screen uploads files first (status "unlinked"), then saves the bill
or payment with their ids; they become "active" and linked to it. Files are
never deleted: a replaced file becomes "replaced", a deleted bill's files
become "bill_deleted".
"""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.models import Attachment, User
from src.app_paths import get_data_dir
from src.audit_service import log_activity

MAX_BYTES = 10 * 1024 * 1024
MAX_FILES_PER_ENTRY = 10
SHRINK_ABOVE_BYTES = 1_500_000
SHRINK_MAX_SIDE = 2200
TYPES = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}


def attachments_root() -> Path:
    root = get_data_dir() / "attachments"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe(name: str, limit: int = 40) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", str(name or "")).strip(" ._")
    return (cleaned or "file")[:limit]


def sniff_type(data: bytes) -> Optional[str]:
    """Real file type from its first bytes (a renamed .exe is not a PDF)."""
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def _shrink_photo(data: bytes, mime: str) -> tuple[bytes, str]:
    """Make large phone photos smaller (PDFs and small images are kept exactly)."""
    if len(data) <= SHRINK_ABOVE_BYTES:
        return data, mime
    try:
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.thumbnail((SHRINK_MAX_SIDE, SHRINK_MAX_SIDE))
        out = io.BytesIO()
        if mime == "image/png" and img.mode in ("RGBA", "LA", "P"):
            img.save(out, format="PNG", optimize=True)
            new_mime = "image/png"
        else:
            img.convert("RGB").save(out, format="JPEG", quality=82, optimize=True)
            new_mime = "image/jpeg"
        small = out.getvalue()
        return (small, new_mime) if len(small) < len(data) else (data, mime)
    except Exception:
        return data, mime


def _audit(user: User, action: str, att: Attachment, summary: str) -> None:
    try:
        log_activity(
            username=user.username, role=user.role, action=action, company=att.company,
            target_ref=att.ref or att.id,
            new_values={"attachment": att.id, "file": att.original_name, "size": att.size,
                        "sha256": att.sha256, "kind": att.kind, "ref": att.ref, "status": att.status},
            diff_summary=summary, status="SUCCESS",
        )
    except Exception:
        pass


def to_dict(att: Attachment) -> Dict[str, Any]:
    return {
        "id": att.id, "company": att.company, "kind": att.kind, "ref": att.ref, "vendor": att.vendor,
        "name": att.original_name, "mime": att.mime, "size": att.size, "sha256": att.sha256,
        "status": att.status, "replaces": att.replaces, "uploaded_by": att.uploaded_by,
        "uploaded_at": att.uploaded_at.strftime("%Y-%m-%d %H:%M:%S") if att.uploaded_at else None,
    }


# ---------------------------------------------------------------------------
def save_upload(db: Session, *, company: str, filename: str, data: bytes, user: User) -> Attachment:
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The file is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            f"'{filename}' is {len(data) / 1048576:.1f} MB. The limit is 10 MB per file.")
    mime = sniff_type(data)
    if mime is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            f"'{filename}' is not a JPG, PNG or PDF file.")
    original_sha = hashlib.sha256(data).hexdigest()
    data, mime = _shrink_photo(data, mime) if mime != "application/pdf" else (data, mime)

    att_id = "TF-ATT-" + uuid.uuid4().hex[:8].upper()
    now = datetime.now()
    rel = Path(_safe(company, 60)) / f"{now:%Y}" / f"{now:%m}" / f"{att_id}{TYPES[mime]}"
    dest = attachments_root() / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)

    base = Path(filename or "file").name
    stem = Path(base).stem or "file"
    att = Attachment(
        id=att_id, company=company.strip(), original_name=_safe(stem, 80) + TYPES[mime],
        stored_path=rel.as_posix(), mime=mime, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
        original_sha256=original_sha, status="unlinked", uploaded_by=user.username, uploaded_at=now,
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return att


def validate_ids(db: Session, ids: Optional[Iterable[str]], company: str, user: User, *,
                 pending_id: Optional[str] = None) -> List[Attachment]:
    """The user's own just-uploaded files for this company (or files already linked to this pending entry)."""
    ids = [i for i in (ids or []) if i]
    if not ids:
        return []
    if len(ids) > MAX_FILES_PER_ENTRY:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"At most {MAX_FILES_PER_ENTRY} files per entry.")
    found = db.query(Attachment).filter(Attachment.id.in_(ids)).all()
    by_id = {a.id: a for a in found}
    out = []
    for i in ids:
        a = by_id.get(i)
        usable = a is not None and (a.status == "unlinked" or (pending_id is not None and a.status == "active" and a.pending_id == pending_id))
        if not usable or a.uploaded_by != user.username \
                or a.company.strip().lower() != company.strip().lower():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Attachment {i} is not available (upload it again).")
        out.append(a)
    return out


def narration_note(atts: Iterable[Attachment]) -> str:
    ids = [a.id for a in atts]
    return f"[Doc: {', '.join(ids)}]" if ids else ""


def link(db: Session, atts: List[Attachment], *, kind: str, ref: str, vendor: str, user: User,
         pending_id: Optional[str] = None) -> None:
    """Attach uploaded files to a bill / payment; renames them to <KIND>_<ref>_<id>.<ext>."""
    root = attachments_root()
    prefix = {'bill': 'BILL', 'receipt': 'RCPT', 'invoice': 'INV', 'journal': 'JRN'}.get(kind, 'PAY')
    for a in atts:
        was_linked = a.status == "active"
        old = root / a.stored_path
        if not Path(a.stored_path).name.startswith(f"{prefix}_"):
            new_rel = Path(a.stored_path).parent / f"{prefix}_{_safe(ref, 30)}_{Path(a.stored_path).name}"
            try:
                if old.exists():
                    old.rename(root / new_rel)
                    a.stored_path = new_rel.as_posix()
            except OSError:
                pass  # keep the old name; the row still points to the file
        a.kind, a.ref, a.vendor, a.pending_id = kind, ref, vendor, pending_id
        a.status, a.linked_at = "active", datetime.now()
        db.commit()
        if not was_linked:
            _audit(user, "ATTACHMENT_ADDED", a,
                   f"Attached {a.original_name} ({a.size / 1024:.0f} KB, SHA-256 {a.sha256[:12]}...) "
                   f"to {kind} #{ref} [{a.id}]")


def replace(db: Session, old: Attachment, new: Attachment, user: User) -> None:
    link(db, [new], kind=old.kind or "bill", ref=old.ref or "", vendor=old.vendor or "", user=user,
         pending_id=old.pending_id)
    new.replaces = old.id
    old.status = "replaced"
    db.commit()
    _audit(user, "ATTACHMENT_REPLACED", old, f"{old.original_name} [{old.id}] replaced by {new.original_name} [{new.id}]")


def mark_deleted(db: Session, company: str, kind: str, ref: str) -> int:
    rows = db.query(Attachment).filter(Attachment.kind == kind, Attachment.status == "active").all()
    n = 0
    for a in rows:
        if a.company.strip().lower() == company.strip().lower() and (a.ref or "").strip().lower() == ref.strip().lower():
            a.status = "bill_deleted"
            n += 1
    db.commit()
    return n


def mark_bill_deleted(db: Session, company: str, ref: str) -> int:
    return mark_deleted(db, company, "bill", ref)


def list_for(db: Session, *, company: str, ref: Optional[str] = None, kind: Optional[str] = None,
             include_old: bool = False) -> List[Attachment]:
    q = db.query(Attachment).filter(Attachment.status != "unlinked")
    if not include_old:
        q = q.filter(Attachment.status == "active")
    out = []
    for a in q.order_by(Attachment.uploaded_at).all():
        if a.company.strip().lower() != company.strip().lower():
            continue
        if ref is not None and (a.ref or "").strip().lower() != ref.strip().lower():
            continue
        if kind and a.kind != kind:
            continue
        out.append(a)
    return out


def file_path(att: Attachment) -> Path:
    path = (attachments_root() / att.stored_path).resolve()
    if attachments_root().resolve() not in path.parents:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    return path


def usage() -> Dict[str, Any]:
    total, count = 0, 0
    for f in attachments_root().rglob("*"):
        if f.is_file():
            total += f.stat().st_size
            count += 1
    return {"files": count, "bytes": total, "folder": str(attachments_root())}
