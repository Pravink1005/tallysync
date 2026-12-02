"""One folder per voucher: <data dir>/vouchers/<Company>/<YYYY-MM-DD>/<Type>_Vch-<No>/

After a bill or payment is posted, TallyFlow asks Tally for the voucher's real
type and number (found by the TF-xxxxxxxx tag in its narration), creates the
folder, writes a one-page details PDF (bill_details.pdf / payment_details.pdf)
and copies the attached files into it. A tallyflow.json file in the folder
keeps the TallyFlow id, so the link survives renumbering in Tally.

* Saved while Tally is offline: Pending_TF-xxxxxxxx, renamed when posted.
* Voucher number not readable: Unnumbered_TF-xxxxxxxx (fixed by Refresh).
* Tally renumbered vouchers: "Refresh Vch numbers" renames changed folders.
* Bill deleted: folder renamed "... (deleted)"; nothing is removed.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from backend.app.models import Attachment, User, VoucherRecord
from src.app_paths import get_data_dir
from src.audit_service import log_activity

_log = logging.getLogger("tallyflow_api")


def new_tag() -> str:
    return "TF-" + uuid.uuid4().hex[:8].upper()


def vouchers_root() -> Path:
    root = get_data_dir() / "vouchers"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe(name: str, limit: int = 60) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(name or "")).strip(" .")
    return (cleaned or "_")[:limit]


def _date_folder(yyyymmdd: str) -> str:
    d = re.sub(r"\D", "", yyyymmdd or "")
    if len(d) != 8:
        d = datetime.now().strftime("%Y%m%d")
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


def folder_name(rec: VoucherRecord) -> str:
    if rec.status == "pending":
        name = f"Pending_{rec.id}"
    elif rec.vch_no:
        name = f"{_safe(rec.vch_type or DEFAULT_TYPE.get(rec.kind, 'Payment'), 30)}_Vch-{_safe(rec.vch_no, 30)}"
    else:
        name = f"Unnumbered_{rec.id}"
    if rec.status == "deleted":
        name += " (deleted)"
    return f"{_safe(rec.company)}/{_date_folder(rec.vch_date)}/{name}"


def folder_path(rec: VoucherRecord) -> Path:
    path = (vouchers_root() / rec.folder).resolve()
    if vouchers_root().resolve() not in path.parents:
        raise ValueError("bad folder")
    return path


# ---------------------------------------------------------------------------
# details PDF
# ---------------------------------------------------------------------------
LABELS = {
    "bill": [("company", "Company"), ("vch", "Tally voucher"), ("date", "Bill date"), ("vendor", "Supplier"),
             ("ref", "Bill number"), ("item", "Item / expense"), ("group", "Tally group"), ("amount", "Amount"),
             ("gst", "GST included"), ("tds_pan", "Supplier PAN"), ("tds_section", "TDS section"), ("tds_rate", "TDS rate %"),
             ("tds_amount", "TDS deducted"), ("tds_net", "Payable to supplier"), ("tds_reason", "TDS decision")],
    "payment": [("company", "Company"), ("vch", "Tally voucher"), ("date", "Payment date"), ("vendor", "Paid to"),
                ("ref", "Against bill"), ("mode", "Payment method"), ("account", "Paid from"),
                ("instrument_ref", "UTR / cheque no."), ("instrument_date", "Cheque date"), ("amount", "Amount"),
                ("cleared", "Bill amount cleared"), ("advance", "Advance"), ("cash_notice", "Cash notice (s.40A(3))")],
    "invoice": [("company", "Company"), ("vch", "Tally voucher"), ("date", "Invoice date"), ("vendor", "Customer"),
                ("ref", "Invoice number"), ("item", "Description"), ("group", "Sales ledger"), ("amount", "Amount before GST"),
                ("gst", "GST"), ("total", "Invoice total"), ("credit_days", "Credit days")],
    "receipt": [("company", "Company"), ("vch", "Tally voucher"), ("date", "Receipt date"), ("vendor", "Received from"),
                ("ref", "Against invoice"), ("mode", "Received by"), ("account", "Received into"),
                ("instrument_ref", "UTR / cheque no."), ("instrument_date", "Cheque date"), ("amount", "Amount received"),
                ("tds", "TDS deducted by customer"), ("writeoff", "Small difference written off"),
                ("settled", "Invoice amount settled")],
}
DEFAULT_TYPE = {"bill": "Journal", "payment": "Payment", "receipt": "Receipt", "invoice": "Sales"}


def _money(v: Any) -> str:
    try:
        return f"Rs. {float(v):,.2f}"
    except (TypeError, ValueError):
        return str(v or "")


def _ddmmyyyy(d: str) -> str:
    d = re.sub(r"\D", "", d or "")
    return f"{d[6:]}-{d[4:6]}-{d[:4]}" if len(d) == 8 else (d or "")


def write_details_pdf(rec: VoucherRecord, path: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet

    d = json.loads(rec.details or "{}")
    styles = getSampleStyleSheet()
    title = {"bill": "Bill details", "receipt": "Receipt details", "invoice": "Invoice details"}.get(rec.kind, "Payment details")
    rows = []
    shown = dict(d)
    shown["vch"] = (f"{rec.vch_type or ''} Vch No. {rec.vch_no}" if rec.vch_no
                    else ("Waiting for Tally (saved offline)" if rec.status == "pending" else "Not read yet"))
    shown["date"] = _ddmmyyyy(d.get("date", ""))
    shown["instrument_date"] = _ddmmyyyy(d.get("instrument_date", "")) if d.get("instrument_date") else ""
    for key, label in LABELS[rec.kind]:
        val = shown.get(key)
        if val in (None, "", 0, 0.0) and key not in ("amount",):
            continue
        if key in ("amount", "cleared", "advance") or (rec.kind == "bill" and key in ("gst", "tds_amount", "tds_net")):
            val = _money(val)
        rows.append([label, Paragraph(str(val), styles["BodyText"])])
    rows += [
        ["TallyFlow id", rec.id + "  (in the Tally narration)"],
        ["Entered by", f"{rec.created_by}, {rec.created_at:%d-%m-%Y %H:%M}" if rec.created_at else rec.created_by],
    ]
    files = d.get("files") or []
    if files:
        rows.append(["Attached files", Paragraph("<br/>".join(
            f"{f.get('name')} ({f.get('id')}, SHA-256 {str(f.get('sha256', ''))[:16]}...)" for f in files),
            styles["BodyText"])])
    if rec.status == "deleted":
        rows.append(["Status", "Deleted in Tally"])

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=title)
    table = Table(rows, colWidths=[45 * mm, 125 * mm])
    table.setStyle(TableStyle([
        ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 9),
        ("FONT", (1, 0), (1, -1), "Helvetica", 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    doc.build([
        Paragraph(f"<b>TallyFlow - {title}</b>", styles["Title"]),
        Paragraph(f"{rec.company} &nbsp;&middot;&nbsp; generated {datetime.now():%d-%m-%Y %H:%M}", styles["Normal"]),
        Spacer(1, 6 * mm), table,
    ])


def _write_folder(rec: VoucherRecord, atts: Iterable[Attachment]) -> None:
    from backend.app.services import attachments as att_svc
    folder = folder_path(rec)
    folder.mkdir(parents=True, exist_ok=True)
    for a in atts:
        src = att_svc.attachments_root() / a.stored_path
        dest = folder / f"{Path(a.original_name).stem}_{a.id}{Path(a.stored_path).suffix}"
        try:
            if src.exists() and not dest.exists():
                shutil.copy2(src, dest)
        except OSError as exc:
            _log.warning("Could not copy %s into %s: %s", src, folder, exc)
    try:
        write_details_pdf(rec, folder / f"{rec.kind if rec.kind in LABELS else 'payment'}_details.pdf")
    except Exception as exc:  # never fail the posting because of the PDF
        _log.warning("Could not write details PDF for %s: %s", rec.id, exc)
    (folder / "tallyflow.json").write_text(json.dumps({
        "tallyflow_id": rec.id, "company": rec.company, "kind": rec.kind, "voucher_type": rec.vch_type,
        "voucher_no": rec.vch_no, "date": rec.vch_date, "status": rec.status,
        "details": json.loads(rec.details or "{}"),
    }, indent=2), encoding="utf-8")


def _move_to_current_name(rec: VoucherRecord) -> bool:
    """Rename the folder if its name no longer matches the record. True if moved."""
    new_rel = folder_name(rec)
    if new_rel == rec.folder:
        return False
    old = vouchers_root() / rec.folder
    new = vouchers_root() / new_rel
    if new.exists():  # another voucher has that number now: keep both, add the id
        new_rel = new_rel + f" [{rec.id}]"
        new = vouchers_root() / new_rel
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        if old.exists():
            old.rename(new)
        rec.folder = new_rel
        return True
    except OSError as exc:
        _log.warning("Could not rename %s to %s: %s", old, new, exc)
        return False


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def lookup(company: str, date: str, tag: str) -> Optional[Dict[str, str]]:
    """Ask Tally for the voucher with this tag; None if it cannot be read."""
    from backend.app.services import tally_gateway
    from src.tally_service import find_voucher_by_tag
    try:
        return find_voucher_by_tag(company, date, tag, host=tally_gateway._tally_host(), port=tally_gateway._tally_port())
    except Exception as exc:
        _log.warning("Could not read voucher %s from Tally: %s", tag, exc)
        return None


def record(db: Session, *, tag: str, company: str, kind: str, details: Dict[str, Any], user: User,
           atts: Iterable[Attachment] = (), posted: bool = True, pending_id: Optional[str] = None) -> VoucherRecord:
    """Create (or update) the voucher's record and folder. For posted entries the
    real voucher type / number / date are read from Tally."""
    atts = list(atts)
    details = {**details, "files": [{"id": a.id, "name": a.original_name, "sha256": a.sha256} for a in atts]
               or details.get("files", [])}
    rec = db.get(VoucherRecord, tag)
    if rec is None:
        rec = VoucherRecord(id=tag, company=company, kind=kind, created_by=user.username, created_at=datetime.now(),
                            folder="", details="{}")
        db.add(rec)
    rec.ref = str(details.get("ref") or "")
    rec.vendor = str(details.get("vendor") or "")
    rec.details = json.dumps(details, default=str)
    rec.pending_id = pending_id or rec.pending_id
    rec.vch_date = re.sub(r"\D", "", str(details.get("date") or ""))[:8] or rec.vch_date
    if posted:
        rec.status = "posted"
        found = lookup(company, details.get("date", ""), tag)
        if found:
            rec.vch_no, rec.vch_type, rec.vch_date = found["voucher_no"] or None, found["type"] or rec.vch_type, found["date"]
        rec.vch_type = rec.vch_type or DEFAULT_TYPE.get(kind, "Payment")
    else:
        rec.status = "pending"
    if not rec.folder:
        rec.folder = folder_name(rec)
    else:
        _move_to_current_name(rec)
    rec.updated_at = datetime.now()
    db.commit()
    try:
        _write_folder(rec, atts)
    except Exception as exc:
        _log.warning("Could not write voucher folder %s: %s", rec.folder, exc)
    _refresh_entries(db, company)
    return rec


def _refresh_entries(db: Session, company: str) -> None:
    """Keep TallyFlow_Entries.xlsx (every entry, from SQLite) in step; never stops a posting."""
    try:
        from backend.app.services import entries
        entries.refresh(db, company)
    except Exception as exc:  # noqa: BLE001
        _log.warning("Could not refresh the entries workbook of %s: %s", company, exc)


def attach_more(db: Session, company: str, kind: str, ref: str, atts: List[Attachment]) -> None:
    """Files added later (📎 Add / Replace): copy them into the voucher's folder too."""
    for rec in db.query(VoucherRecord).filter(VoucherRecord.kind == kind).all():
        if rec.company.strip().lower() == company.strip().lower() and (rec.ref or "").strip().lower() == ref.strip().lower():
            d = json.loads(rec.details or "{}")
            d["files"] = (d.get("files") or []) + [{"id": a.id, "name": a.original_name, "sha256": a.sha256} for a in atts]
            rec.details = json.dumps(d, default=str)
            db.commit()
            _write_folder(rec, atts)


def mark_bill_deleted(db: Session, company: str, ref: str, user: User, kind: str = "bill") -> None:
    for rec in db.query(VoucherRecord).filter(VoucherRecord.kind == kind, VoucherRecord.status != "deleted").all():
        if rec.company.strip().lower() == company.strip().lower() and (rec.ref or "").strip().lower() == ref.strip().lower():
            rec.status = "deleted"
            _move_to_current_name(rec)
            db.commit()
            _write_folder(rec, [])
    _refresh_entries(db, company)


def mark_deleted_by_tag(db: Session, tag: str) -> None:
    """Mark ONE voucher's record deleted (by its TF tag), e.g. a bill deleted by an import's Undo."""
    rec = db.get(VoucherRecord, tag)
    if rec is None or rec.status == "deleted":
        return
    rec.status = "deleted"
    _move_to_current_name(rec)
    db.commit()
    _write_folder(rec, [])
    _refresh_entries(db, rec.company)


def refresh(db: Session, company: str, user: User) -> Dict[str, Any]:
    """Re-read voucher numbers from Tally and rename folders that changed."""
    changed, unchanged, missing = [], 0, []
    for rec in db.query(VoucherRecord).filter(VoucherRecord.status == "posted").all():
        if rec.company.strip().lower() != company.strip().lower():
            continue
        found = lookup(company, rec.vch_date or "", rec.id)
        if not found:
            missing.append(rec.id)
            continue
        old = (rec.vch_type, rec.vch_no, rec.folder)
        rec.vch_no, rec.vch_type, rec.vch_date = found["voucher_no"] or None, found["type"] or rec.vch_type, found["date"]
        if _move_to_current_name(rec) or (old[0], old[1]) != (rec.vch_type, rec.vch_no):
            db.commit()
            _write_folder(rec, [])
            changed.append({"id": rec.id, "from": old[2], "to": rec.folder})
            try:
                log_activity(username=user.username, role=user.role, action="VOUCHER_RENUMBERED", company=company,
                             target_ref=rec.ref or rec.id,
                             old_values={"voucher": f"{old[0]} {old[1]}", "folder": old[2]},
                             new_values={"voucher": f"{rec.vch_type} {rec.vch_no}", "folder": rec.folder},
                             diff_summary=f"Tally voucher {old[0]} {old[1]} is now {rec.vch_type} {rec.vch_no}; folder renamed [{rec.id}]",
                             status="SUCCESS")
            except Exception:
                pass
        else:
            unchanged += 1
    db.commit()
    return {"changed": changed, "unchanged": unchanged, "not_found": missing}


def to_dict(rec: VoucherRecord) -> Dict[str, Any]:
    return {"id": rec.id, "company": rec.company, "kind": rec.kind, "ref": rec.ref, "vendor": rec.vendor,
            "vch_type": rec.vch_type, "vch_no": rec.vch_no, "vch_date": rec.vch_date, "status": rec.status,
            "folder": rec.folder, "full_path": str(vouchers_root() / rec.folder)}


def tag_for(db: Session, company: str, kind: str, ref: str) -> str:
    """The tag of the posted record of this invoice / receipt (kept when it is edited), else a new one."""
    for rec in db.query(VoucherRecord).filter(VoucherRecord.kind == kind, VoucherRecord.status == "posted").all():
        if rec.company.strip().lower() == company.strip().lower() and (rec.ref or "").strip().lower() == ref.strip().lower():
            return rec.id
    return new_tag()


def _by_vch(db: Session, company: str, kind: str, vch_no: str):
    return [r for r in db.query(VoucherRecord).filter(VoucherRecord.kind == kind, VoucherRecord.status != "deleted").all()
            if r.company.strip().lower() == company.strip().lower() and vch_no and (r.vch_no or "").strip() == str(vch_no).strip()]


def mark_deleted_by_vch(db: Session, company: str, kind: str, vch_no: str) -> None:
    """Mark the record of ONE voucher (by its Tally voucher number) deleted; several receipts can share an invoice."""
    for rec in _by_vch(db, company, kind, vch_no):
        rec.status = "deleted"
        _move_to_current_name(rec)
        db.commit()
        _write_folder(rec, [])
    _refresh_entries(db, company)


def tag_for_vch(db: Session, company: str, kind: str, vch_no: str) -> str:
    found = _by_vch(db, company, kind, vch_no)
    return found[0].id if found else new_tag()
