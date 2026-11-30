"""TDS reports for the accountant / CA: the register, a summary per PAN, a section x month summary for the challan and
return, the exceptions, and the rules that were used. The same data feeds the TDS page and the Excel workbook.

Everything is read from the TDS register (tds_entries), which TallyFlow writes when a bill is posted.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models import TdsEntry, TdsSection, VendorTaxProfile
from backend.app.services import excel_export as xl
from backend.app.services import tds_engine, tds_pan
from backend.app.services.tds_totals import COUNTED, LIVE

OUTCOME_LABEL = {"DEDUCTED": "Deducted", "BELOW_THRESHOLD": "Below threshold", "EXEMPT": "Exempt", "NOT_APPLICABLE": "Not applicable"}
MAX_ROWS = 20000


def current_tax_year(today: Optional[date] = None) -> str:
    return tds_engine.tax_year(today or date.today())


def check_tax_year(ty: Optional[str]) -> str:
    """'2026-27' or default to this tax year; anything else is a 422."""
    if not ty:
        return current_tax_year()
    m = re.fullmatch(r"(\d{4})-(\d{2})", ty.strip())
    if not m or (int(m.group(1)) + 1) % 100 != int(m.group(2)):
        raise HTTPException(422, "Tax year must look like 2026-27 (1 April 2026 to 31 March 2027).")
    return ty.strip()


def tax_years(db: Session, company: str) -> List[str]:
    years = {y for (y,) in db.query(TdsEntry.tax_year).filter(TdsEntry.company == company).distinct().all()}
    years.add(current_tax_year())
    return sorted(years, reverse=True)


def _day(v: Optional[str], what: str) -> Optional[str]:
    if not v:
        return None
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise HTTPException(422, f"{what} must be a date (YYYY-MM-DD).") from None


def entries(db: Session, company: str, ty: str, *, pan: str = "", supplier: str = "", section_id: Optional[int] = None,
            outcome: str = "", date_from: str = "", date_to: str = "", statuses=LIVE) -> List[TdsEntry]:
    q = db.query(TdsEntry).filter(TdsEntry.company == company, TdsEntry.tax_year == ty, TdsEntry.status.in_(tuple(statuses)))
    if section_id is not None:
        q = q.filter(TdsEntry.section_id == section_id)
    if outcome:
        if outcome not in OUTCOME_LABEL:
            raise HTTPException(422, "Outcome must be DEDUCTED, BELOW_THRESHOLD, EXEMPT or NOT_APPLICABLE.")
        q = q.filter(TdsEntry.outcome == outcome)
    d_from, d_to = _day(date_from, "From date"), _day(date_to, "To date")
    if d_from and d_to and d_from > d_to:
        raise HTTPException(422, "The From date must be on or before the To date.")
    if d_from:
        q = q.filter(TdsEntry.bill_date >= d_from)
    if d_to:
        q = q.filter(TdsEntry.bill_date <= d_to)
    rows = q.order_by(TdsEntry.bill_date, TdsEntry.created_at, TdsEntry.id).all()
    pan_q, sup_q = (pan or "").strip().upper(), (supplier or "").strip().lower()
    if pan_q:
        rows = [r for r in rows if (r.pan or "") == pan_q or r.group_key.upper() == pan_q]
    if sup_q:
        rows = [r for r in rows if sup_q in f"{r.supplier} {r.pan or ''} {r.invoice_no or ''}".lower()]
    return rows


def _sections(db: Session) -> Dict[int, TdsSection]:
    return {s.id: s for s in db.query(TdsSection).all()}


def _vch(e: TdsEntry) -> str:
    if e.vch_no:
        return e.vch_no
    return "Waiting for Tally" if e.status == "pending" else ""


def register_rows(rows: List[TdsEntry], secs: Dict[int, TdsSection]) -> List[Dict[str, Any]]:
    out = []
    for e in rows:
        s = secs.get(e.section_id) if e.section_id else None
        out.append({
            "id": e.id, "date": e.bill_date, "vch_type": e.vch_type or "", "vch_no": _vch(e), "supplier": e.supplier, "pan": e.pan or "",
            "group_key": e.group_key, "invoice_no": e.invoice_no or "", "invoice_date": e.bill_date, "gross": e.gross_amount, "gst": e.gst_amount,
            "base": e.base_amount, "section": e.section_label or "", "nature": (s.nature if s else "") or "", "rate": e.rate, "rate_source": e.rate_source or "",
            "outcome": e.outcome, "outcome_label": OUTCOME_LABEL.get(e.outcome, e.outcome), "reason": e.reason, "tds": e.tds_amount, "net": e.net_payable,
            "ytd_before": e.ytd_before, "ytd_after": e.ytd_after, "created_by": e.created_by,
            "posted_at": e.posted_at.strftime("%d-%m-%Y %H:%M") if e.posted_at else "", "status": e.status,
            "is_override": bool(e.is_override), "override_reason": e.override_reason or "", "incomplete": bool(e.incomplete_check),
            "pending": e.status == "pending",
        })
    return out


def summary(rows: List[TdsEntry], exceptions_count: int) -> Dict[str, Any]:
    by = defaultdict(int)
    for e in rows:
        by[e.outcome] += 1
    return {"bills": len(rows), "tds_total": round(sum(e.tds_amount for e in rows), 2),
            "base_deducted": round(sum(e.base_amount for e in rows if e.outcome == "DEDUCTED"), 2),
            "with_tds": by["DEDUCTED"], "without_tds": len(rows) - by["DEDUCTED"], "by_outcome": {k: by[k] for k in OUTCOME_LABEL},
            "exceptions": exceptions_count}


def _profiles(db: Session, company: str) -> Dict[str, VendorTaxProfile]:
    """PAN -> a profile that carries it (for the deductee type and certificate)."""
    out: Dict[str, VendorTaxProfile] = {}
    for p in db.query(VendorTaxProfile).filter(VendorTaxProfile.company == company).all():
        if p.pan and (p.pan not in out or p.cert_to):
            out[p.pan] = p
    return out


def by_pan(db: Session, company: str, rows: List[TdsEntry], today: Optional[date] = None) -> List[Dict[str, Any]]:
    today = today or date.today()
    profs = _profiles(db, company)
    groups: Dict[str, List[TdsEntry]] = defaultdict(list)
    for e in rows:
        groups[e.group_key].append(e)
    out = []
    for key, es in groups.items():
        pan = next((e.pan for e in es if e.pan), "")
        prof = profs.get(pan) if pan else None
        counted = [e for e in es if e.outcome in COUNTED]
        cert = "none"
        if prof and prof.cert_rate is not None and prof.cert_from and prof.cert_to:
            cert = "valid" if prof.cert_from <= today.isoformat() <= prof.cert_to else "expired"
        out.append({
            "key": key, "pan": pan, "pan_status": "valid" if pan else "missing",
            "suppliers": sorted({e.supplier for e in es}, key=str.lower), "deductee": tds_pan.DEDUCTEE_LABEL.get((prof.deductee_type if prof else "") or "", ""),
            "bills": len(es), "with_tds": sum(1 for e in es if e.outcome == "DEDUCTED"), "without_tds": sum(1 for e in es if e.outcome != "DEDUCTED"),
            "gross": round(sum(e.gross_amount for e in es), 2), "base_paid": round(sum(e.base_amount for e in counted), 2),
            "tds": round(sum(e.tds_amount for e in es), 2),
            "status": "Limit crossed: TDS deducted" if any(e.outcome == "DEDUCTED" for e in es)
                      else ("Below the limit" if counted else "Exempt / not applicable"),
            "cert": cert, "cert_to": prof.cert_to if prof and cert != "none" else "", "overrides": sum(1 for e in es if e.is_override),
        })
    out.sort(key=lambda r: (-r["tds"], (r["suppliers"] or [""])[0].lower()))
    return out


def by_section_month(rows: List[TdsEntry]) -> List[Dict[str, Any]]:
    acc: Dict[tuple, Dict[str, Any]] = {}
    for e in rows:
        if e.outcome != "DEDUCTED":
            continue
        k = (e.section_label or "", (e.bill_date or "")[:7])
        a = acc.setdefault(k, {"section": k[0], "month": k[1], "bills": 0, "base": 0.0, "tds": 0.0})
        a["bills"] += 1
        a["base"] = round(a["base"] + e.base_amount, 2)
        a["tds"] = round(a["tds"] + e.tds_amount, 2)
    return [acc[k] for k in sorted(acc)]


def exceptions(db: Session, company: str, ty: str, live_rows: List[TdsEntry], void_rows: List[TdsEntry],
               today: Optional[date] = None) -> List[Dict[str, Any]]:
    """Things the CA should look at, one row each."""
    today = today or date.today()
    out: List[Dict[str, Any]] = []

    def add(issue: str, e: Optional[TdsEntry], detail: str, **kw: Any) -> None:
        out.append({"issue": issue, "date": e.bill_date if e else "", "vch": _vch(e) if e else "", "supplier": (e.supplier if e else kw.get("supplier", "")),
                    "pan": (e.pan or "") if e else kw.get("pan", ""), "invoice_no": (e.invoice_no or "") if e else "",
                    "section": (e.section_label or "") if e else "", "tds": e.tds_amount if e else 0.0, "detail": detail, "entry_id": e.id if e else ""})

    for e in live_rows:
        if not e.pan and e.outcome not in ("EXEMPT", "NOT_APPLICABLE"):
            add("PAN missing", e, f"No valid PAN for {e.supplier}" + (f"; deducted at the higher rate {e.rate:g}%" if e.outcome == "DEDUCTED" else ""))
        if e.is_override:
            add("Rate overridden", e, f"{e.rate:g}% used instead of the master rate: {e.override_reason or '(no reason)'}")
        if e.incomplete_check:
            add("Check incomplete", e, "The PAN's totals could not be read from Tally when this bill was entered; the limit check may be short")
        try:
            snap = json.loads(e.snapshot or "{}")
        except ValueError:
            snap = {}
        if (snap.get("section") or {}).get("ca_verified") is False:
            add("Section not CA-verified", e, f"{e.section_label}: the rate and limits were not yet confirmed by a CA")
        ytd = snap.get("ytd_detail") or {}
        if ytd.get("external"):
            add("Outside bills counted in full", e, f"{len(ytd['external'])} bill(s) entered directly in Tally were counted at their full amount, GST included")
    for e in void_rows:
        add("Voided", e, f"{OUTCOME_LABEL.get(e.outcome, e.outcome)}, Rs. {e.tds_amount:,.2f}: {e.void_reason or ''} (by {e.voided_by or '?'})")
    seen = {e.pan for e in live_rows if e.pan}
    for p in db.query(VendorTaxProfile).filter(VendorTaxProfile.company == company).all():
        if p.cert_rate is not None and p.cert_to and p.cert_to < today.isoformat() and (p.pan in seen or p.supplier in {e.supplier for e in live_rows}):
            add("Certificate expired", None, f"Lower-deduction certificate {p.cert_no or ''} ended on {p.cert_to}", supplier=p.supplier, pan=p.pan or "")
    order = {"PAN missing": 0, "Rate overridden": 1, "Check incomplete": 2, "Certificate expired": 3, "Voided": 4, "Section not CA-verified": 5, "Outside bills counted in full": 6}
    out.sort(key=lambda r: (order.get(r["issue"], 9), r["date"], r["supplier"].lower()))
    return out


def _num(x: Any) -> Optional[float]:
    return None if x is None else float(x)


def rules_used(db: Session, rows: List[TdsEntry], secs: Dict[int, TdsSection]) -> List[Dict[str, Any]]:
    """The rule each bill actually used (saved with the decision), grouped; flags rules the master has changed since."""
    acc: Dict[tuple, Dict[str, Any]] = {}
    for e in rows:
        try:
            s = (json.loads(e.snapshot or "{}")).get("section")
        except ValueError:
            s = None
        if not s:
            continue
        k = (s.get("id"), s.get("rate"), s.get("no_pan_rate"), s.get("threshold_type"), s.get("threshold_single"), s.get("threshold_annual"), s.get("ca_verified"))
        a = acc.setdefault(k, {"section": f"{s.get('schedule')} {s.get('serial')}", "category": s.get("category"), "rate_type": s.get("rate_type"),
                               "rate": _num(s.get("rate")), "no_pan_rate": _num(s.get("no_pan_rate")), "threshold_type": s.get("threshold_type"),
                               "threshold_single": _num(s.get("threshold_single")), "threshold_annual": _num(s.get("threshold_annual")),
                               "ca_verified": bool(s.get("ca_verified")), "ledger": s.get("tally_ledger") or "", "bills": 0, "first": e.bill_date, "last": e.bill_date,
                               "section_id": s.get("id")})
        a["bills"] += 1
        a["first"], a["last"] = min(a["first"], e.bill_date), max(a["last"], e.bill_date)
    out = []
    for a in acc.values():
        cur = secs.get(a["section_id"])
        a["changed_since"] = bool(cur and any(_num(x) != _num(y) for x, y in (
            (cur.rate, a["rate"]), (cur.no_pan_rate, a["no_pan_rate"]), (cur.threshold_single, a["threshold_single"]), (cur.threshold_annual, a["threshold_annual"]))))
        out.append(a)
    out.sort(key=lambda r: (r["section"], r["first"]))
    return out


# ----------------------------------------------------------------------------- the whole report

def build(db: Session, company: str, ty: str, **filters: Any) -> Dict[str, Any]:
    secs = _sections(db)
    live_rows = entries(db, company, ty, **filters)
    void_rows = entries(db, company, ty, statuses=("void",), **filters)
    truncated = len(live_rows) > MAX_ROWS
    live_rows = live_rows[:MAX_ROWS]
    exc = exceptions(db, company, ty, live_rows, void_rows)
    return {
        "company": company, "tax_year": ty, "years": tax_years(db, company), "filters": {k: v for k, v in filters.items() if v not in (None, "")},
        "summary": summary(live_rows, len(exc)), "rows": register_rows(live_rows, secs), "pans": by_pan(db, company, live_rows),
        "sections": by_section_month(live_rows), "exceptions": exc, "rules": rules_used(db, live_rows, secs), "truncated": truncated,
        "unverified_sections": sum(1 for r in rules_used(db, live_rows, secs) if not r["ca_verified"]),
    }


# ----------------------------------------------------------------------------- Excel

THRESHOLD_TEXT = {"NIL": "None", "PER_PAYMENT": "Per payment", "ANNUAL": "Per tax year", "PER_PAYMENT_OR_ANNUAL": "Per payment or per tax year",
                  "PER_MONTH": "Per month", "EXCESS_ONLY": "Only the part above the limit"}


def _limit_text(r: Dict[str, Any]) -> str:
    t = r.get("threshold_type")
    s, a = r.get("threshold_single"), r.get("threshold_annual")
    bits = [f"{THRESHOLD_TEXT.get(t, t)}"]
    if s:
        bits.append(f"single/monthly limit {tds_engine.money(float(s))}")
    if a:
        bits.append(f"yearly limit {tds_engine.money(float(a))}")
    return "; ".join(bits)


def to_xlsx(rep: Dict[str, Any], version: str = "") -> bytes:
    f = rep["filters"]
    shown = [f"{k.replace('_', ' ')}: {v}" for k, v in f.items()]
    s = rep["summary"]
    title = [f"TDS register - {rep['company']}",
             f"Tax year {rep['tax_year']} (1 April to 31 March)" + (f" · {'; '.join(shown)}" if shown else ""),
             f"Generated {datetime.now():%d-%m-%Y %H:%M}" + (f" · TallyFlow v{version}" if version else "") +
             f" · {s['bills']} bill(s), TDS deducted {tds_engine.money(s['tds_total'])}"]
    if rep.get("unverified_sections"):
        title.append(f"{rep['unverified_sections']} rule(s) used here have not yet been confirmed by a CA (see the 'Rules used' sheet).")
    if rep.get("truncated"):
        title.append(f"Only the first {MAX_ROWS} rows are shown; narrow the filters.")

    reg_rows = []
    for r in rep["rows"]:
        reg_rows.append([xl.dmy(r["date"]), r["vch_type"], r["vch_no"], r["supplier"], r["pan"] or "(none)", r["invoice_no"], xl.dmy(r["invoice_date"]),
                         r["gross"], r["gst"], r["base"], r["section"] or "-", r["nature"], r["rate"], r["outcome_label"], r["reason"], r["tds"], r["net"],
                         r["ytd_before"], r["ytd_after"], r["created_by"], r["posted_at"], r["status"].capitalize(), r["override_reason"],
                         "Yes" if r["incomplete"] else "No"])
    if reg_rows:
        reg_rows.append(["Total", "", "", "", "", "", "", round(sum(r["gross"] for r in rep["rows"]), 2), round(sum(r["gst"] for r in rep["rows"]), 2),
                         round(sum(r["base"] for r in rep["rows"]), 2), "", "", "", "", "", round(sum(r["tds"] for r in rep["rows"]), 2),
                         round(sum(r["net"] for r in rep["rows"]), 2)])
    register = ("TDS Register",
                ["Date", "Voucher type", "Voucher number", "Supplier", "PAN", "Invoice number", "Invoice date", "Gross amount", "GST", "Base amount (before GST)",
                 "Section", "Nature of payment", "Rate %", "Outcome", "Reason", "TDS deducted", "Net payable", "PAN total before", "PAN total after",
                 "Entered by", "Posted on", "Status", "Override reason", "Check incomplete"],
                reg_rows, [8, 9, 10, 16, 17, 18, 19], [11, 12, 15, 26, 12, 16, 11, 14, 12, 16, 34, 40, 8, 16, 80, 14, 14, 16, 16, 14, 17, 10, 28, 11])

    pans = [[r["pan"] or "(none)", ", ".join(r["suppliers"]), r["deductee"], r["bills"], r["with_tds"], r["without_tds"], r["gross"], r["base_paid"], r["tds"],
             r["status"], {"valid": "Valid", "expired": "Expired", "none": "None"}[r["cert"]] + (f" (to {xl.dmy(r['cert_to'])})" if r["cert_to"] else ""), r["overrides"]]
            for r in rep["pans"]]
    if pans:
        pans.append(["Total", "", "", sum(r["bills"] for r in rep["pans"]), sum(r["with_tds"] for r in rep["pans"]), sum(r["without_tds"] for r in rep["pans"]),
                     round(sum(r["gross"] for r in rep["pans"]), 2), round(sum(r["base_paid"] for r in rep["pans"]), 2), round(sum(r["tds"] for r in rep["pans"]), 2)])
    pan_sheet = ("PAN Summary", ["PAN", "Supplier name(s)", "Supplier is", "Bills", "Bills with TDS", "Bills without TDS", "Total gross", "Base paid (counted)", "TDS deducted",
                                 "Threshold status", "Lower-deduction certificate", "Rate overrides"], pans, [7, 8, 9], [14, 36, 22, 7, 9, 10, 15, 16, 15, 28, 26, 10])

    secs = [[r["section"], r["month"], r["bills"], r["base"], r["tds"]] for r in rep["sections"]]
    if secs:
        secs.append(["Total", "", sum(r["bills"] for r in rep["sections"]), round(sum(r["base"] for r in rep["sections"]), 2), round(sum(r["tds"] for r in rep["sections"]), 2)])
    sec_sheet = ("Section Summary", ["Section", "Month (bill date)", "Bills", "Base amount", "TDS deducted"], secs, [4, 5], [44, 16, 8, 16, 16])

    exc = [[r["issue"], xl.dmy(r["date"]), r["vch"], r["supplier"], r["pan"] or "(none)", r["invoice_no"], r["section"], r["tds"], r["detail"]] for r in rep["exceptions"]]
    exc_sheet = ("Exceptions", ["Issue", "Date", "Voucher", "Supplier", "PAN", "Invoice number", "Section", "TDS", "Detail"], exc, [8], [26, 11, 14, 26, 12, 16, 34, 12, 100])

    rules = [[r["section"], r["category"], "Rates in force (typed)" if r["rate_type"] == "IN_FORCE" else "Fixed", r["rate"] if r["rate"] is not None else "", r["no_pan_rate"] if r["no_pan_rate"] is not None else "",
              _limit_text(r), r["ledger"], "Yes" if r["ca_verified"] else "No", r["bills"], f"{xl.dmy(r['first'])} to {xl.dmy(r['last'])}",
              "Yes: the master has changed since" if r["changed_since"] else ""] for r in rep["rules"]]
    rules_sheet = ("Rules used", ["Section", "Category", "Rate type", "Rate %", "Rate % if no PAN", "Limit", "TDS Payable ledger", "CA verified", "Bills", "Used between",
                                  "Changed since"], rules, [], [26, 44, 20, 8, 12, 60, 36, 11, 7, 24, 30])
    return xl.workbook(title, [register, pan_sheet, sec_sheet, exc_sheet, rules_sheet])
