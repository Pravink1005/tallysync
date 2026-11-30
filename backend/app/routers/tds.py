"""TDS module, phase 1: the TDS master, per-company switch, PAN checks and supplier tax profiles."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_admin, require_permission, verify_company_scope
from backend.app.models import User
from backend.app.services import excel_export as xl
from backend.app.services import tds_master, tds_pan, tds_register, tds_report, tds_seed

router = APIRouter(prefix="/api/tds", tags=["TDS"])


# ----------------------------------------------------------------------------- master

@router.get("/sections")
def get_sections(
    schedule: Optional[str] = Query(None, description="393(1), 393(2), 393(3) or EXEMPT"),
    q: str = Query("", description="search text"),
    include_hidden: bool = False,
    include_inactive: bool = False,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """TDS sections for the selector. Hidden and switched-off rows are for administrators (the master editor) only."""
    admin = current_user.role == "admin"
    rows = tds_master.list_sections(db, schedule=schedule, q=q, include_hidden=include_hidden and admin,
                                    include_inactive=include_inactive and admin)
    return {
        "schedules": [{"key": k, "label": tds_master.SCHEDULE_LABEL[k]} for k in ("393(1)", "393(3)", "EXEMPT", "393(2)")
                      if k != "393(2)" or any(r["schedule"] == "393(2)" for r in rows) or admin],
        "threshold_types": list(tds_seed.THRESHOLD_TYPES),
        "sections": rows,
    }


class SectionBody(BaseModel):
    category: Optional[str] = Field(None, max_length=200)
    serial: Optional[str] = Field(None, max_length=200)
    schedule: Optional[str] = None
    nature: Optional[str] = None
    payer_payee: Optional[str] = None
    rate_type: Optional[str] = None
    rate: Optional[float] = None
    no_pan_rate: Optional[float] = None
    threshold_type: Optional[str] = None
    threshold_single: Optional[float] = None
    threshold_annual: Optional[float] = None
    notes: Optional[str] = None
    review_note: Optional[str] = None
    tally_ledger: Optional[str] = None
    active: Optional[bool] = None
    hidden: Optional[bool] = None
    ca_verified: Optional[bool] = None
    show_common: Optional[bool] = None


@router.post("/sections", status_code=201)
def add_custom_section(body: SectionBody, current_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Administrators: add a custom section (a rate and threshold the built-in master does not have)."""
    return tds_master.create_custom(db, body.model_dump(exclude_unset=True), current_user)


class Visibility(BaseModel):
    schedule: str
    hidden: bool


@router.put("/sections/visibility")
def set_visibility(body: Visibility, current_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Administrators: show or hide a whole schedule (e.g. the non-resident 393(2) rows)."""
    return {"changed": tds_master.set_schedule_hidden(db, body.schedule, body.hidden, current_user)}


@router.put("/sections/{section_id}")
def edit_section(section_id: int, body: SectionBody, current_user: User = Depends(require_admin),
                 db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Administrators: change a rate, threshold or flag. Built-in rows keep their section and serial."""
    return tds_master.update_section(db, section_id, body.model_dump(exclude_unset=True), current_user)


# ----------------------------------------------------------------------------- per-company switch

class TdsSettings(BaseModel):
    company: str
    enabled: Optional[bool] = None
    rounding: Optional[str] = Field(None, pattern="^(rupee|paise)$")
    goods_buyer: Optional[bool] = None
    catch_up: Optional[bool] = None
    default_choice: Optional[str] = Field(None, pattern="^(ask|yes|no)$")


@router.get("/settings")
def get_tds_settings(company: str, current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    verify_company_scope(company, current_user)
    return {"company": company, **tds_master.get_settings(db, company)}


@router.put("/settings")
def put_tds_settings(body: TdsSettings, current_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Administrators: switch TDS on or off for a company. Off by default; nothing else changes while it is off."""
    verify_company_scope(body.company, current_user)
    return {"company": body.company, **tds_master.save_settings(db, body.company, body.model_dump(exclude={"company"}, exclude_none=True), current_user)}


# ----------------------------------------------------------------------------- PAN + supplier tax profiles

@router.get("/pan/check")
def check_pan(pan: str = "", current_user: User = Depends(get_current_active_user)) -> Dict[str, Any]:
    return tds_pan.check(pan)


@router.get("/suppliers")
def get_suppliers(company: str, current_user: User = Depends(require_permission("all_suppliers")),
                  db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Suppliers with their PAN details: the ones saved here plus the supplier ledgers Tally has (last copy if Tally is offline)."""
    verify_company_scope(company, current_user)
    tally_names: Optional[List[str]] = None
    as_of: Optional[str] = None
    try:
        from backend.app.services.tally_gateway import fetch_masters_or_last_known
        masters, as_of = fetch_masters_or_last_known(company)
        tally_names = [str(v) for v in (masters.get("vendors") or []) if str(v).strip()]
    except HTTPException:
        tally_names = None  # Tally offline and never seen: show what is saved
    except Exception:
        tally_names = None
    rows = tds_master.list_profiles(db, company, tally_names)
    return {"company": company, "enabled": tds_master.is_enabled(db, company), "as_of": as_of,
            "tally_known": tally_names is not None, "suppliers": rows,
            "missing_pan": sum(1 for r in rows if r["pan_status"] != "valid")}


class ProfileBody(BaseModel):
    company: str
    supplier: str = Field(..., min_length=1, max_length=200)
    pan: Optional[str] = ""
    deductee_type: Optional[str] = None
    default_section_id: Optional[int] = None
    cert_no: Optional[str] = None
    cert_rate: Optional[float] = None
    cert_from: Optional[str] = None
    cert_to: Optional[str] = None
    declaration_type: Optional[str] = None
    declaration_valid_to: Optional[str] = None
    tds_default: Optional[str] = Field(None, pattern="^(yes|no)?$", description="yes / no: deduct TDS on this supplier's bills by default; empty: use the company default")
    save_in_tally: bool = Field(False, description="Also write the PAN into the supplier's Tally ledger (not yet verified on a live Tally)")


@router.put("/suppliers")
def put_supplier(body: ProfileBody, current_user: User = Depends(require_permission("all_suppliers")),
                 db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Save a supplier's PAN, deductee type, default section, certificate and declaration."""
    verify_company_scope(body.company, current_user)
    saved = tds_master.save_profile(db, body.company, body.supplier, body.model_dump(exclude={"company", "supplier", "save_in_tally"}, exclude_unset=True), current_user)
    tally_note = ""
    if body.save_in_tally and saved["pan"]:
        from backend.app.services.tally_gateway import set_supplier_pan_transaction
        try:
            ok, tally_note = set_supplier_pan_transaction(body.company, body.supplier, saved["pan"])
        except HTTPException as e:  # Tally offline or rejected: the PAN is saved here regardless
            ok, tally_note = False, f"Saved in TallyFlow, but not in Tally: {e.detail}"
        saved["tally_saved"] = ok
    saved["tally_note"] = tally_note
    return saved


@router.get("/supplier-default")
def supplier_default(company: str, supplier: str, current_user: User = Depends(get_current_active_user),
                     db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Add Bill: should TDS be deducted by default for this supplier? The supplier's own choice wins over the company's.
    Also how many bills of this supplier (or its PAN) had TDS deducted in this tax year, for the warning on a "No"."""
    verify_company_scope(company, current_user)
    from backend.app.models import TdsEntry
    company_default = tds_master.get_settings(db, company)["default_choice"]
    profile = tds_master.find_profile(db, company, supplier)
    own = (profile.tds_default or "") if profile else ""
    q = db.query(TdsEntry).filter(TdsEntry.company == company, TdsEntry.status.in_(("posted", "pending")),
                                  TdsEntry.outcome == "DEDUCTED", TdsEntry.tax_year == tds_report.current_tax_year())
    key = tds_register.group_key(profile.pan if profile else None, supplier)
    return {"default": own or company_default, "source": "supplier" if own else "company",
            "deducted_this_year": q.filter(TdsEntry.group_key == key).count()}


# ----------------------------------------------------------------------------- calculation preview

def _can_enter_bills(current_user: User = Depends(get_current_active_user)) -> User:
    """Anyone who can add a bill or pay one may preview TDS on it."""
    if current_user.role == "admin":
        return current_user
    raw = (current_user.permissions or "").strip()
    perms = {p.strip().lower() for p in raw.split(",") if p.strip()}
    if raw == "ALL" or perms & {"add_bill", "pay_bill"}:
        return current_user
    raise HTTPException(403, "Access Denied: Account lacks required permission 'add_bill'")


class PreviewBody(BaseModel):
    company: str
    supplier: str = Field(..., min_length=1, max_length=200)
    bill_date: date
    gross_amount: float = Field(..., gt=0, description="The whole bill, GST included")
    gst_amount: float = Field(0, ge=0, description="GST shown separately on the invoice")
    mode: str = Field("DEDUCT", pattern="^(DEDUCT|EXEMPT|NOT_APPLICABLE)$")
    section_id: Optional[int] = Field(None, description="DEDUCT: the TDS section. EXEMPT: the exemption row.")
    reference: str = Field("", max_length=500, description="NOT_APPLICABLE: why TDS does not apply")
    typed_rate: Optional[float] = Field(None, ge=0, le=100)
    rate_override: Optional[float] = Field(None, ge=0, le=100)
    override_reason: str = Field("", max_length=500)
    gross_up: bool = False
    # What this PAN has had so far in the tax year under this section. Left out = unknown (the answer is flagged incomplete).
    ytd_base_before: Optional[float] = Field(None, ge=0)
    ytd_tds_before: Optional[float] = Field(None, ge=0)
    month_base_before: Optional[float] = Field(None, ge=0)
    exclude_entry_ids: List[str] = Field(default_factory=list, description="Register rows to leave out of the totals (the bill being edited)")


@router.post("/preview")
def preview_tds(body: PreviewBody, current_user: User = Depends(_can_enter_bills), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """What TDS would be deducted on this bill, and why. Saves nothing and posts nothing to Tally.

    It runs exactly the code that Add Bill runs when it posts, so what the form shows is what is posted. The PAN's
    running totals come from the TDS register unless the caller supplies them (`ytd_base_before`).
    """
    verify_company_scope(body.company, current_user)
    ytd = None
    if body.ytd_base_before is not None:
        ytd = {"base": body.ytd_base_before, "tds": body.ytd_tds_before or 0, "month": body.month_base_before or 0}
    dec = tds_register.decide(
        db, body.company, body.supplier, body.bill_date, body.gross_amount, body.gst_amount,
        {"mode": body.mode, "section_id": body.section_id, "reference": body.reference, "typed_rate": body.typed_rate,
         "rate_override": body.rate_override, "override_reason": body.override_reason, "gross_up": body.gross_up},
        ytd=ytd, exclude_ids=body.exclude_entry_ids)
    out = dec.decision.to_dict()
    out.update({"supplier": body.supplier, "pan": dec.pan, "pan_status": dec.pan_status, "section": dec.section_label,
                "posting": dec.plan, "ytd_detail": dec.ytd_detail})
    return out


@router.get("/entries/by-bill")
def entry_of_bill(company: str, ref: str, vendor: str = "", current_user: User = Depends(_can_enter_bills),
                  db: Session = Depends(get_db)) -> Dict[str, Any]:
    """The live TDS record of a bill (the Edit Bill screen shows it), or null."""
    verify_company_scope(company, current_user)
    rows = tds_register.live_for_bill(db, company, ref, vendor=vendor or None)
    return {"entry": tds_register.to_dict(rows[0]) if rows else None}


# ----------------------------------------------------------------------------- reports (register, per PAN, Excel)

def _report(db: Session, company: str, tax_year: Optional[str], pan: str, supplier: str, section_id: Optional[int], outcome: str,
            date_from: str, date_to: str) -> Dict[str, Any]:
    return tds_report.build(db, company, tds_report.check_tax_year(tax_year), pan=pan, supplier=supplier, section_id=section_id,
                            outcome=outcome, date_from=date_from, date_to=date_to)


@router.get("/report")
def tds_report_json(
    company: str = Query(...),
    tax_year: Optional[str] = Query(None, description="e.g. 2026-27; default: this tax year"),
    pan: str = Query("", description="a PAN, or the key of a supplier without one"),
    supplier: str = Query("", description="search supplier name, PAN or invoice number"),
    section_id: Optional[int] = Query(None),
    outcome: str = Query(""),
    date_from: str = Query(""),
    date_to: str = Query(""),
    current_user: User = Depends(require_permission("reports")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """The TDS register for a tax year: every bill's decision with its reason, a summary per PAN, a section x month summary,
    the exceptions and the rules used. Read from TallyFlow's TDS register."""
    verify_company_scope(company, current_user)
    return _report(db, company, tax_year, pan, supplier, section_id, outcome, date_from, date_to)


@router.get("/report.xlsx")
def tds_report_xlsx(
    company: str = Query(...),
    tax_year: Optional[str] = Query(None),
    pan: str = Query(""),
    supplier: str = Query(""),
    section_id: Optional[int] = Query(None),
    outcome: str = Query(""),
    date_from: str = Query(""),
    date_to: str = Query(""),
    current_user: User = Depends(require_permission("reports")),
    db: Session = Depends(get_db),
) -> Response:
    """The same report as an Excel workbook: TDS Register, PAN Summary, Section Summary, Exceptions, Rules used."""
    verify_company_scope(company, current_user)
    from src.version import __version__
    rep = _report(db, company, tax_year, pan, supplier, section_id, outcome, date_from, date_to)
    name = xl.safe_name(f"TDS_Register_{company}_{rep['tax_year']}") + ".xlsx"
    return Response(tds_report.to_xlsx(rep, __version__), media_type=xl.XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})
