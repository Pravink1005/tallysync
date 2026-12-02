"""The TDS register: decide TDS for a supplier bill, record the decision, and keep it in step with the Tally voucher.

The client only sends what the user CHOSE (deduct under a section / exempt / not applicable, an optional rate override).
The server computes the numbers itself, every time, with `tds_engine`, and stores the decision with its reason.

Phase 3: the PAN's running totals come from this register (bills entered through TallyFlow). Reading them from Tally,
so that bills entered directly in Tally also count, is Phase 4.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models import TdsEntry, User
from backend.app.services import tds_engine, tds_master, tds_pan, tds_totals
from src.audit_service import log_activity

YTD_NOTE = ("Totals so far count only bills entered through TallyFlow. Bills entered directly in Tally are not included yet, "
            "so check the yearly limits before relying on this.")
COUNTED = (tds_engine.DEDUCTED, tds_engine.BELOW_THRESHOLD)       # outcomes that add to a PAN's running total
LIVE = ("posted", "pending")                                       # statuses that are not void

CHOICE_KEYS = ("mode", "section_id", "reference", "typed_rate", "rate_override", "override_reason", "gross_up", "gst_kind")


def parse_bill_date(value: str) -> date:
    s = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y%m%d", "%d-%b-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise HTTPException(422, f"The bill date '{value}' is not a date TallyFlow understands (use YYYY-MM-DD).")


def group_key(pan: Optional[str], supplier: str) -> str:
    return pan if pan else "name:" + (supplier or "").strip().lower()


def clean_choice(choice: Any) -> Dict[str, Any]:
    raw = choice.model_dump() if hasattr(choice, "model_dump") else dict(choice or {})
    out = {k: raw.get(k) for k in CHOICE_KEYS}
    out["mode"] = out["mode"] or "DEDUCT"
    out["gross_up"] = bool(out["gross_up"])
    return out


@dataclass
class Decided:
    decision: tds_engine.TdsDecision
    choice: Dict[str, Any]
    company: str
    supplier: str
    pan: str
    pan_status: str
    section_id: Optional[int]
    section_label: str
    mode: str
    settings: Dict[str, Any]
    ytd_detail: Optional[Dict[str, Any]] = None

    @property
    def plan(self) -> Optional[Dict[str, Any]]:
        """What to add to the Tally voucher; None when no tax is deducted."""
        d = self.decision
        if d.outcome != tds_engine.DEDUCTED or d.tds_amount <= 0:
            return None
        ledger = ((d.snapshot.get("section") or {}).get("tally_ledger") or "").strip() or f"TDS Payable - {self.section_label}"
        return {"tds_ledger": ledger, "tds_amount": float(d.tds_amount), "gross_up": bool(self.choice.get("gross_up")),
                "label": self.section_label, "rate": float(d.rate)}


# ----------------------------------------------------------------------------- the decision

def register_totals(db: Session, company: str, key: str, section_id: Optional[int], ty: str, bill_date_iso: str,
                    exclude_ids: Iterable[str] = ()) -> Dict[str, float]:
    """What this PAN (or supplier name) already has under this section in the tax year, from the register."""
    q = db.query(TdsEntry).filter(TdsEntry.company == company, TdsEntry.group_key == key, TdsEntry.tax_year == ty,
                                  TdsEntry.status.in_(LIVE), TdsEntry.outcome.in_(COUNTED))
    q = q.filter(TdsEntry.section_id == section_id) if section_id is not None else q.filter(TdsEntry.section_id.is_(None))
    skip = set(exclude_ids)
    rows = [r for r in q.all() if r.id not in skip]
    return {"base": sum(r.base_amount for r in rows), "tds": sum(r.tds_amount for r in rows),
            "month": sum(r.base_amount for r in rows if (r.bill_date or "")[:7] == bill_date_iso[:7])}


def decide(db: Session, company: str, supplier: str, bill_date: date, gross: float, gst: float, choice: Any, *,
           ytd: Optional[Dict[str, float]] = None, exclude_ids: Iterable[str] = ()) -> Decided:
    """Run the engine for one bill. Raises HTTP 4xx with a message the user can act on."""
    settings = tds_master.get_settings(db, company)
    if not settings["enabled"]:
        raise HTTPException(409, "TDS is switched off for this company. An administrator can turn it on in Settings.")
    ch = clean_choice(choice)
    if ch["mode"] not in ("DEDUCT", "EXEMPT", "NOT_APPLICABLE"):
        raise HTTPException(422, "Choose: deduct TDS, exempt, or not applicable.")

    profile = tds_master.find_profile(db, company, supplier)
    chk = tds_pan.check(profile.pan if profile else "")
    cert = decl = None
    if profile:
        def d(v: Optional[str]) -> Optional[date]:
            try:
                return date.fromisoformat(v) if v else None
            except ValueError:
                return None
        if profile.cert_rate is not None:
            cert = tds_engine.Certificate(rate=tds_engine.D(profile.cert_rate), valid_from=d(profile.cert_from),
                                          valid_to=d(profile.cert_to), number=profile.cert_no or "")
        if profile.declaration_type:
            decl = tds_engine.Declaration(form=profile.declaration_type, valid_to=d(profile.declaration_valid_to))

    rule, reference, label, section_id = None, ch["reference"] or "", "", None
    if ch["mode"] != "NOT_APPLICABLE":
        if not ch["section_id"]:
            raise HTTPException(422, "Choose the TDS section." if ch["mode"] == "DEDUCT" else "Choose the exemption.")
        sec = tds_master.get_section(db, int(ch["section_id"]))
        if not sec.active:
            raise HTTPException(422, "That TDS section is switched off.")
        row = tds_master.to_dict(sec)
        label, section_id = row["label"], sec.id
        if ch["mode"] == "EXEMPT":
            if sec.schedule != "EXEMPT":
                raise HTTPException(422, "Choose one of the exemptions (393(4) to (11)).")
            reference = f"{sec.serial}: {sec.category}"
        else:
            rule = tds_engine.Rule.from_row(row)

    iso = bill_date.isoformat()
    ty = tds_engine.tax_year(bill_date)
    extra: List[str] = []
    detail: Optional[Dict[str, Any]] = None
    if ytd is None:
        # the PAN's whole year: Tally's vouchers together with TallyFlow's register (register alone if Tally cannot be read)
        t = tds_totals.compute(db, company, supplier, chk["pan"] or None, section_id, bill_date, exclude_ids)
        ytd, complete, note, extra, detail = {"base": t.base, "tds": t.tds, "month": t.month}, t.complete, t.note, t.warnings, t.detail
    else:
        complete, note = True, ""
    try:
        decision = tds_engine.evaluate(tds_engine.TdsInput(
            bill_date=bill_date, gross_amount=gross, gst_amount=gst, mode=ch["mode"], rule=rule, reference=reference,
            pan_status=chk["status"], certificate=cert, declaration=decl,
            ytd_base_before=ytd.get("base", 0), ytd_tds_before=ytd.get("tds", 0), month_base_before=ytd.get("month", 0),
            ytd_complete=complete, ytd_note=note, ytd_warnings=extra, typed_rate=ch["typed_rate"], rate_override=ch["rate_override"],
            override_reason=ch["override_reason"] or "", gross_up=ch["gross_up"], rounding=settings["rounding"],
            catch_up=settings["catch_up"], goods_buyer=settings["goods_buyer"]))
    except tds_engine.TdsInputError as e:
        raise HTTPException(422, str(e)) from None
    if decision.outcome == tds_engine.DEDUCTED and not ch["gross_up"] and decision.tds_amount >= decision.gross_amount:
        m = tds_engine.money
        raise HTTPException(422, (
            f"The TDS worked out ({m(decision.tds_amount)}) is not less than the whole bill ({m(decision.gross_amount)}), so the supplier "
            "would be paid nothing. "
            + (f"{m(decision.catch_up_amount)} of it is tax on earlier payments to this PAN that have no TDS recorded (for example "
               "bills entered directly in Tally). " if decision.catch_up_amount > 0 else "")
            + (f"The supplier's PAN is missing, so the higher rate {tds_engine.pct(decision.rate)} applies: add the PAN under TDS > Supplier PAN. "
               if decision.rate_source == "no_pan" else "")
            + "Ask your CA what to do (the tax may have to come from a later payment), or choose 'No TDS: exempt' / 'Not applicable' and write the reason."))
    if detail is not None:
        decision.snapshot["ytd_detail"] = detail          # saved with the decision: how the totals were put together
    return Decided(decision=decision, choice=ch, company=company, supplier=supplier, pan=chk["pan"], pan_status=chk["status"],
                   section_id=section_id, section_label=label, mode=ch["mode"], settings=settings, ytd_detail=detail)


# ----------------------------------------------------------------------------- the register

def _audit(user: Optional[User], action: str, company: str, target: str, summary: str, new: Optional[dict] = None,
           old: Optional[dict] = None) -> None:
    try:
        log_activity(username=user.username if user else "system", role=user.role if user else "system", action=action, company=company,
                     target_ref=target, old_values=old, new_values=new, diff_summary=summary, status="SUCCESS")
    except Exception:
        pass


def to_dict(e: TdsEntry) -> Dict[str, Any]:
    return {
        "id": e.id, "company": e.company, "supplier": e.supplier, "pan": e.pan or "", "tax_year": e.tax_year,
        "voucher_tag": e.voucher_tag, "pending_id": e.pending_id, "vch_type": e.vch_type, "vch_no": e.vch_no,
        "invoice_no": e.invoice_no, "bill_date": e.bill_date, "gross_amount": e.gross_amount, "gst_amount": e.gst_amount,
        "base_amount": e.base_amount, "mode": e.mode, "section_id": e.section_id, "section": e.section_label,
        "outcome": e.outcome, "rate": e.rate, "rate_source": e.rate_source, "reason": e.reason, "tds_amount": e.tds_amount,
        "net_payable": e.net_payable, "taxable_base": e.taxable_base, "ytd_before": e.ytd_before, "ytd_after": e.ytd_after,
        "tds_ytd_after": e.tds_ytd_after, "tds_ledger": e.tds_ledger, "gross_up": bool(e.gross_up), "is_override": bool(e.is_override),
        "override_reason": e.override_reason, "incomplete_check": bool(e.incomplete_check), "choice": json.loads(e.choice or "{}"),
        "warnings": json.loads(e.warnings or "[]"), "status": e.status, "supersedes": e.supersedes, "created_by": e.created_by,
        "created_at": e.created_at.isoformat() if e.created_at else None,
        "posted_at": e.posted_at.isoformat() if e.posted_at else None,
        "voided_by": e.voided_by, "voided_at": e.voided_at.isoformat() if e.voided_at else None, "void_reason": e.void_reason,
    }


def record(db: Session, user: User, dec: Decided, *, bill_date: date, invoice_no: str, status: str, voucher_tag: Optional[str] = None,
           pending_id: Optional[str] = None, supersedes: Optional[str] = None) -> TdsEntry:
    d = dec.decision
    plan = dec.plan
    e = TdsEntry(
        id="TDS-" + uuid.uuid4().hex[:8].upper(), company=dec.company, supplier=dec.supplier,
        group_key=group_key(dec.pan, dec.supplier), pan=dec.pan or None, tax_year=d.tax_year, voucher_tag=voucher_tag,
        pending_id=pending_id, invoice_no=invoice_no, bill_date=bill_date.isoformat(), gross_amount=float(d.gross_amount),
        gst_amount=float(d.gst_amount), base_amount=float(d.base_amount), mode=dec.mode, section_id=dec.section_id,
        section_label=dec.section_label or None, outcome=d.outcome, rate=float(d.rate), rate_source=d.rate_source, reason=d.reason,
        tds_amount=float(d.tds_amount), net_payable=float(d.net_payable), taxable_base=float(d.taxable_base),
        ytd_before=float(d.ytd_before), ytd_after=float(d.ytd_after), tds_ytd_after=float(d.tds_ytd_after),
        tds_ledger=plan["tds_ledger"] if plan else None, gross_up=1 if dec.choice.get("gross_up") else 0,
        is_override=1 if d.is_override else 0, override_reason=(dec.choice.get("override_reason") or None) if d.is_override else None,
        incomplete_check=1 if d.incomplete_check else 0, choice=json.dumps(dec.choice), warnings=json.dumps(d.warnings),
        snapshot=json.dumps(d.snapshot), status=status, supersedes=supersedes, created_by=user.username, created_at=datetime.now(),
        posted_at=datetime.now() if status == "posted" else None)
    db.add(e)
    db.commit()
    db.refresh(e)
    _audit(user, "TDS_DECISION", dec.company, invoice_no or e.id,
           f"TDS on bill #{invoice_no} from {dec.supplier}: {d.outcome.replace('_', ' ').lower()}, Rs. {d.tds_amount:,.2f}. {d.reason}",
           new={"entry": e.id, "outcome": d.outcome, "tds": float(d.tds_amount), "section": dec.section_label, "pan": dec.pan,
                "status": status})
    if d.is_override:
        _audit(user, "TDS_OVERRIDE", dec.company, invoice_no or e.id,
               f"TDS rate overridden on bill #{invoice_no} from {dec.supplier}: {d.rate}% ({dec.choice.get('override_reason')})")
    return e


def mark_posted(db: Session, *, entry_id: Optional[str] = None, pending_id: Optional[str] = None, voucher_tag: Optional[str] = None,
                vch_type: Optional[str] = None, vch_no: Optional[str] = None) -> Optional[TdsEntry]:
    q = db.query(TdsEntry).filter(TdsEntry.status == "pending")
    q = q.filter(TdsEntry.id == entry_id) if entry_id else q.filter(TdsEntry.pending_id == pending_id)
    e = q.first()
    if e is None:
        return None
    e.status, e.posted_at = "posted", datetime.now()
    if voucher_tag:
        e.voucher_tag = voucher_tag
    e.vch_type, e.vch_no = vch_type or e.vch_type, vch_no or e.vch_no
    db.commit()
    return e


def set_voucher(db: Session, e: TdsEntry, *, vch_type: Optional[str], vch_no: Optional[str]) -> None:
    e.vch_type, e.vch_no = vch_type or e.vch_type, vch_no or e.vch_no
    db.commit()


def void(db: Session, entries: Iterable[TdsEntry], user: Optional[User], reason: str) -> int:
    n = 0
    for e in entries:
        if e.status == "void":
            continue
        e.status, e.voided_by, e.voided_at, e.void_reason = "void", (user.username if user else "system"), datetime.now(), reason
        n += 1
        _audit(user, "TDS_VOID", e.company, e.invoice_no or e.id,
               f"TDS record of bill #{e.invoice_no} from {e.supplier} voided ({reason}): was {e.outcome.replace('_', ' ').lower()}, Rs. {e.tds_amount:,.2f}",
               old={"entry": e.id, "outcome": e.outcome, "tds": e.tds_amount})
    if n:
        db.commit()
    return n


def live_for_bill(db: Session, company: str, ref: str, *, tag: Optional[str] = None, vendor: Optional[str] = None) -> List[TdsEntry]:
    """Live (not void) entries of a bill: by its voucher tag, else by company + bill number (+ supplier when known)."""
    rows = db.query(TdsEntry).filter(TdsEntry.company == company, TdsEntry.status.in_(LIVE)).all()
    if tag:
        hit = [r for r in rows if r.voucher_tag == tag]
        if hit:
            return hit
    want = (ref or "").strip().lower()
    hit = [r for r in rows if (r.invoice_no or "").strip().lower() == want]
    if vendor:
        narrowed = [r for r in hit if r.supplier.strip().lower() == vendor.strip().lower()]
        hit = narrowed or hit
    return hit


def for_pending(db: Session, pending_id: str, statuses: Iterable[str] = ("pending",)) -> List[TdsEntry]:
    return db.query(TdsEntry).filter(TdsEntry.pending_id == pending_id, TdsEntry.status.in_(tuple(statuses))).all()


def by_bills(db: Session, companies: Iterable[str]) -> Dict[tuple, TdsEntry]:
    """(company, bill no, supplier) -> live entry, for the Unpaid Bills list."""
    cos = {c for c in companies}
    out: Dict[tuple, TdsEntry] = {}
    if not cos:
        return out
    for r in db.query(TdsEntry).filter(TdsEntry.company.in_(cos), TdsEntry.status.in_(LIVE)).all():
        out[(r.company.strip().lower(), (r.invoice_no or "").strip().lower(), r.supplier.strip().lower())] = r
    return out


def details_for_voucher(dec: Decided) -> Dict[str, Any]:
    """Extra keys for the voucher folder's details (PDF + json)."""
    d = dec.decision
    return {"gst": float(d.gst_amount), "tds_section": dec.section_label or "", "tds_outcome": d.outcome,
            "tds_rate": float(d.rate), "tds_amount": float(d.tds_amount), "tds_net": float(d.net_payable), "tds_reason": d.reason,
            "tds_pan": dec.pan or ""}


# ----------------------------------------------------------------------------- helpers shared by Add / Edit Bill and the offline queue

def decision_for_bill(db: Session, company: str, vendor: str, date_str: str, gross: float, gst: Optional[float], choice: Any,
                      exclude_ids: Iterable[str] = ()) -> Optional[Decided]:
    """The TDS decision for a bill, or None when TDS is off and none was asked for. Raises 409 / 422."""
    if not tds_master.is_enabled(db, company):
        if choice is not None:
            raise HTTPException(409, "TDS is switched off for this company. An administrator can turn it on in Settings.")
        return None
    if choice is None:
        raise HTTPException(422, "TDS is on for this company. Choose TDS for this bill: deduct under a section, exempt, or not applicable.")
    return decide(db, company, vendor, parse_bill_date(date_str), gross, gst or 0, choice, exclude_ids=exclude_ids)


def narration_note(dec: Optional[Decided]) -> str:
    """Words for the Tally narration so the voucher itself says what happened to TDS."""
    if not dec:
        return ""
    d = dec.decision
    if dec.plan:
        return f"[TDS Rs. {d.tds_amount:,.2f} {d.rate.normalize():f}% u/s {dec.section_label}" + (f", PAN {dec.pan}" if dec.pan else "") + "]"
    return f"[No TDS: {d.outcome.replace('_', ' ').lower()}]"


def summary(dec: Decided) -> Dict[str, Any]:
    d = dec.decision
    return {"outcome": d.outcome, "tds_amount": float(d.tds_amount), "net_payable": float(d.net_payable), "rate": float(d.rate),
            "section": dec.section_label, "reason": d.reason, "warnings": d.warnings}


def queue_fields(dec: Decided) -> Dict[str, Any]:
    """Saved with a bill that waits for Tally, so it posts exactly the TDS the user saw."""
    return {"tds_posting": dec.plan or {"tds_amount": 0}, "tds_note": narration_note(dec), "tds_details": details_for_voucher(dec)}
