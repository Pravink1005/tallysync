"""TDS master (sections), per-company TDS settings and supplier tax profiles.

Phase 1 of the TDS module: nothing here touches a bill or a Tally voucher. The switch is OFF for every company
until an administrator turns it on in Settings.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.models import AppSetting, TdsSection, User, VendorTaxProfile
from backend.app.services import tds_pan, tds_seed
from src.audit_service import log_activity

SCHEDULE_LABEL = {
    "393(1)": "393(1) Resident payments",
    "393(3)": "393(3) Any person",
    "393(2)": "393(2) Non-resident payments",
    "EXEMPT": "No TDS: exempt (393(4) to (11))",
}

# Settings per company
DEFAULT_SETTINGS: Dict[str, Any] = {
    "enabled": False,         # TDS panel on the bill form
    "rounding": "rupee",      # 'rupee' (nearest rupee) or 'paise'
    "goods_buyer": False,     # Sl. 8(ii): this company is a buyer the rule covers
    "catch_up": True,         # when a yearly limit is crossed, also deduct on the earlier payments (CA to confirm)
    "default_choice": "ask",  # Add Bill: "ask" (must choose), "yes" or "no" (Deduct TDS?) unless the supplier has its own default
}


def _http(code: int, msg: str) -> HTTPException:
    return HTTPException(code, msg)


def _audit(user: User, action: str, company: str, target: str, old: Any, new: Any, summary: str) -> None:
    try:
        log_activity(username=user.username, role=user.role, action=action, company=company or "-", target_ref=target,
                     old_values=old if isinstance(old, dict) else None, new_values=new if isinstance(new, dict) else None,
                     diff_summary=summary, status="SUCCESS")
    except Exception:
        pass


# ----------------------------------------------------------------------------- master: seeding + reading

def seed_missing(db: Session) -> int:
    """Add built-in rows that are not in the table yet. Never changes or removes an existing (possibly edited) row."""
    have = {k for (k,) in db.query(TdsSection.seed_key).filter(TdsSection.seed_key.isnot(None)).all()}
    added = 0
    for r in tds_seed.rows():
        if r["seed_key"] in have:
            continue
        db.add(TdsSection(**r))
        added += 1
    if added:
        db.commit()
    return added


def to_dict(s: TdsSection) -> Dict[str, Any]:
    return {
        "id": s.id, "schedule": s.schedule, "schedule_label": SCHEDULE_LABEL.get(s.schedule, s.schedule), "serial": s.serial,
        "category": s.category, "label": f"{s.category} - {s.schedule} {s.serial}" if s.schedule != "EXEMPT" else f"{s.category} - {s.serial}",
        "nature": s.nature, "payer_payee": s.payer_payee,
        "rate_type": s.rate_type, "rate": s.rate, "no_pan_rate": s.no_pan_rate,
        "threshold_type": s.threshold_type, "threshold_single": s.threshold_single, "threshold_annual": s.threshold_annual,
        "threshold_text": s.threshold_text, "notes": s.notes, "review_note": s.review_note,
        "tally_ledger": s.tally_ledger, "company_switch": s.company_switch,
        "show_common": bool(s.show_common), "hidden": bool(s.hidden_default), "is_custom": bool(s.is_custom),
        "active": bool(s.active), "ca_verified": bool(s.ca_verified), "sort_order": s.sort_order,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None, "updated_by": s.updated_by,
    }


def list_sections(db: Session, *, schedule: Optional[str] = None, include_hidden: bool = False,
                  include_inactive: bool = False, q: str = "") -> List[Dict[str, Any]]:
    query = db.query(TdsSection)
    if schedule:
        query = query.filter(TdsSection.schedule == schedule)
    if not include_inactive:
        query = query.filter(TdsSection.active == 1)
    if not include_hidden:
        # 393(2) (non-resident) rows are always offered; the other hidden rows are bank / platform specific.
        query = query.filter((TdsSection.hidden_default == 0) | (TdsSection.schedule == "393(2)"))
    rows = query.order_by(TdsSection.sort_order, TdsSection.id).all()
    out = [to_dict(r) for r in rows]
    needle = (q or "").strip().lower()
    if needle:
        out = [r for r in out if needle in " ".join(str(r[k]) for k in ("category", "serial", "nature", "payer_payee", "schedule")).lower()]
    return out


def get_section(db: Session, section_id: int) -> TdsSection:
    s = db.get(TdsSection, section_id)
    if not s:
        raise _http(status.HTTP_404_NOT_FOUND, "That TDS section does not exist.")
    return s


# ----------------------------------------------------------------------------- master: editing

_THRESHOLD_NEEDS = {
    "PER_PAYMENT": ("single",), "ANNUAL": ("annual",), "PER_PAYMENT_OR_ANNUAL": ("single", "annual"),
    "PER_MONTH": ("single",), "EXCESS_ONLY": ("annual",), "NIL": (),
}


def _num(v: Any, what: str, lo: float = 0.0, hi: Optional[float] = None) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise _http(422, f"{what} must be a number.") from None
    if x != x or x < lo or (hi is not None and x > hi):
        raise _http(422, f"{what} must be from {lo:g}{f' to {hi:g}' if hi is not None else ' upwards'}.")
    return round(x, 4)


def _apply(s: TdsSection, data: Dict[str, Any], custom: bool) -> None:
    """Validate and copy editable fields onto `s`."""
    if custom:
        for key, label in (("category", "Name"), ("serial", "Reference")):
            if key in data:
                v = str(data[key] or "").strip()
                if not v:
                    raise _http(422, f"{label} is required.")
                setattr(s, key, v[:200])
        for key in ("nature", "payer_payee"):
            if key in data:
                setattr(s, key, str(data[key] or "").strip()[:2000])
    if "rate_type" in data:
        if data["rate_type"] not in tds_seed.RATE_TYPES:
            raise _http(422, "Rate type must be FIXED, IN_FORCE or CUSTOM.")
        s.rate_type = data["rate_type"]
    if "rate" in data:
        s.rate = _num(data["rate"], "Rate", 0, 100)
    if "no_pan_rate" in data:
        s.no_pan_rate = _num(data["no_pan_rate"], "Rate without PAN", 0, 100)
    if "threshold_type" in data:
        if data["threshold_type"] not in tds_seed.THRESHOLD_TYPES:
            raise _http(422, "Unknown threshold type.")
        s.threshold_type = data["threshold_type"]
    if "threshold_single" in data:
        s.threshold_single = _num(data["threshold_single"], "Single-payment / monthly limit")
    if "threshold_annual" in data:
        s.threshold_annual = _num(data["threshold_annual"], "Annual limit")
    if s.schedule != "EXEMPT":
        need = _THRESHOLD_NEEDS[s.threshold_type]
        if "single" in need and not s.threshold_single:
            raise _http(422, "This threshold type needs the single-payment (or monthly) limit.")
        if "annual" in need and not s.threshold_annual:
            raise _http(422, "This threshold type needs the annual limit.")
        if s.rate_type == "FIXED" and s.rate is None:
            raise _http(422, "A fixed-rate section needs a rate.")
        s.threshold_text = tds_seed.describe_threshold(s.threshold_type, s.threshold_single, s.threshold_annual)
    for key in ("notes", "review_note"):
        if key in data:
            setattr(s, key, str(data[key] or "").strip()[:4000])
    if "tally_ledger" in data:
        s.tally_ledger = clean_ledger_name(data["tally_ledger"]) if str(data["tally_ledger"] or "").strip() else s.tally_ledger
    for field, col in (("active", "active"), ("hidden", "hidden_default"), ("ca_verified", "ca_verified"), ("show_common", "show_common")):
        if field in data and data[field] is not None:
            setattr(s, col, 1 if data[field] else 0)


def clean_ledger_name(name: Any) -> str:
    """Tally ledger names: no angle brackets or ampersand-entities, no control characters."""
    n = re.sub(r"[<>\x00-\x1f]", "", str(name or "")).strip()
    return n[:100]


def create_custom(db: Session, data: Dict[str, Any], user: User) -> Dict[str, Any]:
    category = str(data.get("category") or "").strip()
    if not category:
        raise _http(422, "Give the custom section a name.")
    s = TdsSection(schedule="393(1)", serial=str(data.get("serial") or "Custom").strip() or "Custom", category=category,
                   is_custom=1, rate_type=data.get("rate_type") or "FIXED", active=1, ca_verified=0, created_at=datetime.now(),
                   sort_order=(db.query(TdsSection).count() + 1) * 10 + 100000)
    s.schedule = "393(1)" if data.get("schedule") in (None, "", "CUSTOM") else data["schedule"]
    if s.schedule not in tds_seed.SCHEDULES or s.schedule == "EXEMPT":
        raise _http(422, "A custom section belongs to 393(1) or 393(3).")
    s.threshold_type = data.get("threshold_type") or "NIL"
    s.no_pan_rate = tds_seed.NO_PAN_RATE_DEFAULT
    _apply(s, data, custom=True)
    s.tally_ledger = s.tally_ledger or clean_ledger_name(f"TDS Payable - Custom {category}")
    s.updated_at, s.updated_by = datetime.now(), user.username
    db.add(s)
    db.commit()
    db.refresh(s)
    d = to_dict(s)
    _audit(user, "TDS_MASTER_CHANGED", "-", f"{s.category}", None, d, f"TDS master: custom section '{s.category}' added ({s.rate_type} rate {s.rate}%)")
    return d


def update_section(db: Session, section_id: int, data: Dict[str, Any], user: User) -> Dict[str, Any]:
    s = get_section(db, section_id)
    old = to_dict(s)
    _apply(s, data, custom=bool(s.is_custom))
    s.updated_at, s.updated_by = datetime.now(), user.username
    db.commit()
    db.refresh(s)
    new = to_dict(s)
    changed = [f"{k}: {old[k]!r} -> {new[k]!r}" for k in ("rate", "no_pan_rate", "rate_type", "threshold_type", "threshold_single",
                                                          "threshold_annual", "active", "hidden", "ca_verified", "category", "tally_ledger") if old[k] != new[k]]
    _audit(user, "TDS_MASTER_CHANGED", "-", f"{s.schedule} {s.serial}", old, new,
           f"TDS master {s.schedule} {s.serial} ({s.category}): " + ("; ".join(changed) if changed else "saved (no change)"))
    return new


def set_schedule_hidden(db: Session, schedule: str, hidden: bool, user: User) -> int:
    if schedule not in tds_seed.SCHEDULES:
        raise _http(422, "Unknown schedule.")
    rows = db.query(TdsSection).filter(TdsSection.schedule == schedule).all()
    n = 0
    for s in rows:
        if bool(s.hidden_default) != hidden:
            s.hidden_default = 1 if hidden else 0
            s.updated_at, s.updated_by = datetime.now(), user.username
            n += 1
    db.commit()
    _audit(user, "TDS_MASTER_CHANGED", "-", schedule, None, {"hidden": hidden, "rows": n},
           f"TDS master: {n} row(s) of {schedule} {'hidden' if hidden else 'shown'}")
    return n


# ----------------------------------------------------------------------------- per-company settings

def _skey(company: str) -> str:
    return f"tds|{(company or '').strip().lower()}"


def _clean_settings(raw: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(DEFAULT_SETTINGS)
    out["enabled"] = bool(raw.get("enabled", False))
    out["goods_buyer"] = bool(raw.get("goods_buyer", False))
    out["catch_up"] = bool(raw.get("catch_up", True))
    out["rounding"] = raw.get("rounding") if raw.get("rounding") in ("rupee", "paise") else "rupee"
    out["default_choice"] = raw.get("default_choice") if raw.get("default_choice") in ("ask", "yes", "no") else "ask"
    return out


def get_settings(db: Session, company: str) -> Dict[str, Any]:
    row = db.get(AppSetting, _skey(company))
    try:
        return _clean_settings(json.loads(row.value) if row else {})
    except (TypeError, ValueError):
        return dict(DEFAULT_SETTINGS)


def is_enabled(db: Session, company: str) -> bool:
    return bool(get_settings(db, company)["enabled"])


def save_settings(db: Session, company: str, raw: Dict[str, Any], user: User) -> Dict[str, Any]:
    old = get_settings(db, company)
    new = _clean_settings({**old, **raw})
    row = db.get(AppSetting, _skey(company))
    if row is None:
        row = AppSetting(key=_skey(company), value="{}")
        db.add(row)
    row.value = json.dumps(new)
    row.updated_at, row.updated_by = datetime.now(), user.username
    db.commit()
    changes = [f"{k} {old[k]} -> {new[k]}" for k in new if old[k] != new[k]]
    _audit(user, "TDS_SETTINGS_CHANGED", company, "TDS settings", old, new,
           "TDS settings: " + ("; ".join(changes) if changes else "saved (no change)"))
    return new


# ----------------------------------------------------------------------------- supplier tax profiles

def _iso_date(v: Any, what: str) -> Optional[str]:
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        raise _http(422, f"{what} must be a date (YYYY-MM-DD).") from None


def profile_to_dict(p: VendorTaxProfile, others: Optional[List[str]] = None) -> Dict[str, Any]:
    chk = tds_pan.check(p.pan)
    return {
        "supplier": p.supplier, "pan": chk["pan"], "pan_status": chk["status"], "pan_message": chk["message"], "pan_holder": chk["holder"],
        "deductee_type": p.deductee_type, "deductee_label": tds_pan.DEDUCTEE_LABEL.get(p.deductee_type or "", ""),
        "default_section_id": p.default_section_id, "tds_default": p.tds_default or "",
        "cert_no": p.cert_no, "cert_rate": p.cert_rate, "cert_from": p.cert_from, "cert_to": p.cert_to,
        "declaration_type": p.declaration_type, "declaration_valid_to": p.declaration_valid_to,
        "same_pan_as": others or [],
        "updated_at": p.updated_at.isoformat() if p.updated_at else None, "updated_by": p.updated_by,
    }


def _same_pan(db: Session, company: str, pan: str, supplier: str) -> List[str]:
    if not pan:
        return []
    rows = db.query(VendorTaxProfile).filter(VendorTaxProfile.company == company, VendorTaxProfile.pan == pan,
                                             VendorTaxProfile.supplier != supplier).all()
    return sorted(r.supplier for r in rows)


def find_profile(db: Session, company: str, supplier: str) -> Optional[VendorTaxProfile]:
    """Case-insensitive on the supplier name, like Tally."""
    want = (supplier or "").strip().lower()
    for p in db.query(VendorTaxProfile).filter(VendorTaxProfile.company == company).all():
        if p.supplier.strip().lower() == want:
            return p
    return None


def list_profiles(db: Session, company: str, tally_suppliers: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Every saved profile plus (when given) the suppliers Tally knows that have none yet."""
    profiles = {p.supplier.strip().lower(): p for p in db.query(VendorTaxProfile).filter(VendorTaxProfile.company == company).all()}
    by_pan: Dict[str, List[str]] = {}
    for p in profiles.values():
        if p.pan:
            by_pan.setdefault(p.pan, []).append(p.supplier)
    rows: List[Dict[str, Any]] = []
    seen = set()
    for name in sorted(set(tally_suppliers or []) | {p.supplier for p in profiles.values()}, key=str.lower):
        key = name.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        p = profiles.get(key)
        if p:
            d = profile_to_dict(p, sorted(n for n in by_pan.get(p.pan or "", []) if n.lower() != key))
            d["in_tally"] = tally_suppliers is None or name in (tally_suppliers or [])
        else:
            d = {"supplier": name, "pan": "", "pan_status": "missing", "pan_message": tds_pan.check("")["message"], "pan_holder": "",
                 "deductee_type": None, "deductee_label": "", "default_section_id": None, "cert_no": None, "cert_rate": None,
                 "cert_from": None, "cert_to": None, "declaration_type": None, "declaration_valid_to": None, "same_pan_as": [],
                 "updated_at": None, "updated_by": None, "in_tally": True}
        d["has_profile"] = p is not None
        rows.append(d)
    return rows


def save_profile(db: Session, company: str, supplier: str, data: Dict[str, Any], user: User) -> Dict[str, Any]:
    supplier = (supplier or "").strip()
    if not supplier:
        raise _http(422, "Choose a supplier.")
    existing = find_profile(db, company, supplier)
    if existing:   # a field that is not sent keeps its value; send null / "" to clear it
        keep = {k: getattr(existing, k) for k in ("pan", "deductee_type", "default_section_id", "cert_no", "cert_rate", "cert_from", "cert_to",
                                                  "declaration_type", "declaration_valid_to", "tds_default")}
        data = {**keep, **data}
    chk = tds_pan.check(data.get("pan"))
    if chk["status"] == "invalid":
        raise _http(422, chk["message"])
    deductee = data.get("deductee_type") or chk["deductee_type"]
    if deductee not in (None, *tds_pan.DEDUCTEE_TYPES):
        raise _http(422, "Deductee type must be Individual / HUF or Company / Firm / Other.")
    # the 4th PAN letter decides the type; a different choice is allowed but never silent
    section_id = data.get("default_section_id")
    if section_id not in (None, ""):
        sec = get_section(db, int(section_id))
        if sec.schedule == "EXEMPT" or not sec.active:
            raise _http(422, "Choose an active deduction section (not an exemption) as the supplier's default.")
        section_id = sec.id
    else:
        section_id = None
    cert_rate = _num(data.get("cert_rate"), "Certificate rate", 0, 100)
    cert_from, cert_to = _iso_date(data.get("cert_from"), "Certificate valid from"), _iso_date(data.get("cert_to"), "Certificate valid to")
    if cert_from and cert_to and cert_to < cert_from:
        raise _http(422, "The certificate's 'valid to' date is before its 'valid from' date.")
    if cert_rate is not None and not (cert_from and cert_to):
        raise _http(422, "A lower-deduction certificate needs both its valid-from and valid-to dates.")
    decl = (data.get("declaration_type") or "").strip().upper() or None
    if decl not in (None, "15G", "15H"):
        raise _http(422, "Declaration must be Form 15G or 15H.")
    decl_to = _iso_date(data.get("declaration_valid_to"), "Declaration valid to")
    if decl and not decl_to:
        raise _http(422, "A declaration needs its valid-to date.")

    old = profile_to_dict(existing) if existing else None
    p = existing or VendorTaxProfile(company=company, supplier=supplier)
    if existing is None:
        db.add(p)
    p.pan = chk["pan"] or None
    p.deductee_type = deductee
    p.default_section_id = section_id
    if "tds_default" in data:   # only when sent: the PAN-on-bill save must not clear it
        td = str(data.get("tds_default") or "").strip().lower()
        if td not in ("", "yes", "no"):
            raise _http(422, "The TDS default must be Yes, No or left empty.")
        p.tds_default = td or None
    p.cert_no = (str(data.get("cert_no") or "").strip()[:60] or None)
    p.cert_rate, p.cert_from, p.cert_to = cert_rate, cert_from, cert_to
    p.declaration_type, p.declaration_valid_to = decl, decl_to
    p.updated_at, p.updated_by = datetime.now(), user.username
    db.commit()
    db.refresh(p)
    new = profile_to_dict(p, _same_pan(db, company, p.pan or "", p.supplier))
    old_pan = (old or {}).get("pan") or ""
    if old_pan != (new["pan"] or ""):
        action = "SUPPLIER_PAN_SET" if not old_pan else "SUPPLIER_PAN_CHANGED"
        _audit(user, action, company, supplier, old, new,
               f"Supplier {supplier}: PAN {old_pan or '(none)'} -> {new['pan'] or '(none)'}")
    else:
        _audit(user, "SUPPLIER_TAX_PROFILE_CHANGED", company, supplier, old, new, f"Supplier {supplier}: TDS details saved")
    return new
