"""The quarterly TDS return (TDS statement for payments other than salary) and the TDS certificate details per supplier,
from TallyFlow's TDS register and the challans paid from What to Pay.

Every bill with TDS deducted in the quarter becomes one deductee row: supplier, PAN, section, amount, TDS, and the
challan that paid it (the supplier's own challan, or the month's challan). Before filing, the report lists what would
stop the return or cost money: no PAN or a PAN in the wrong shape, TDS not paid, a challan without its number, TDS paid
after the due date, bills still waiting in Pending.
The data goes to the CA or the return software; the form number and the due dates should be confirmed with the CA.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Tuple

from sqlalchemy.orm import Session

from backend.app.models import TdsEntry, TdsSection
from backend.app.services.to_pay import _deposits, tds_due_date

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
QUARTERS = {1: ((4, 6), "Q1 (Apr-Jun)"), 2: ((7, 9), "Q2 (Jul-Sep)"), 3: ((10, 12), "Q3 (Oct-Dec)"), 4: ((1, 3), "Q4 (Jan-Mar)")}


def quarter_range(fy: str, q: int) -> Tuple[str, str, str, str]:
    """(from, to, label, usual filing due date) for tax year `fy` ('2026-27') and quarter 1-4."""
    start_year = int(fy[:4])
    (m1, m2), label = QUARTERS[q]
    y = start_year + (1 if q == 4 else 0)
    last = date(y + (m2 == 12), 1 if m2 == 12 else m2 + 1, 1).toordinal() - 1
    due = {1: date(start_year, 7, 31), 2: date(start_year, 10, 31), 3: date(start_year + 1, 1, 31), 4: date(start_year + 1, 5, 31)}[q]
    return date(y, m1, 1).isoformat(), date.fromordinal(last).isoformat(), f"{label} {fy}", due.isoformat()


def quarter_of(d: date) -> Tuple[str, int]:
    fy_start = d.year if d.month >= 4 else d.year - 1
    q = {4: 1, 5: 1, 6: 1, 7: 2, 8: 2, 9: 2, 10: 3, 11: 3, 12: 3, 1: 4, 2: 4, 3: 4}[d.month]
    return f"{fy_start}-{str(fy_start + 1)[2:]}", q


def build(db: Session, company: str, fy: str, q: int) -> Dict[str, Any]:
    d_from, d_to, label, due = quarter_range(fy, q)
    deps = _deposits(db, company)
    sections = {s.id: s for s in db.query(TdsSection).all()}
    rows: List[Dict[str, Any]] = []
    checks: List[Dict[str, Any]] = []
    pending = 0
    for e in db.query(TdsEntry).filter(TdsEntry.company == company, TdsEntry.outcome == "DEDUCTED",
                                       TdsEntry.status.in_(("posted", "pending"))).order_by(TdsEntry.bill_date).all():
        if not (d_from <= (e.bill_date or "") <= d_to) or (e.tds_amount or 0) <= 0:
            continue
        if e.status == "pending":
            pending += 1
            continue
        sec = sections.get(e.section_id)
        month = e.bill_date[:7]
        whole, by_sup = deps.get(month, (None, {}))
        dep = by_sup.get((e.supplier or "").strip().lower()) or whole
        pan = (e.pan or "").strip().upper()
        tds_due = tds_due_date(month)
        r = {
            "supplier": (e.supplier or "").strip(), "pan": pan, "pan_ok": bool(PAN_RE.match(pan)),
            "section": f"{sec.schedule} {sec.serial}" if sec else (e.section_label or ""),
            "nature": sec.category if sec else (e.section_label or ""),
            "bill_no": e.invoice_no or "", "date": e.bill_date, "amount": round(float(e.base_amount or 0), 2),
            "tds_on": round(float(e.taxable_base or e.base_amount or 0), 2), "rate": float(e.rate or 0), "tds": round(float(e.tds_amount), 2),
            "tds_due": tds_due, "challan_no": dep.challan_no if dep else None, "challan_date": dep.paid_on if dep else None,
            "bank": dep.bank_account if dep else None, "paid": bool(dep), "problems": [],
        }
        if not pan:
            r["problems"].append("No PAN")
        elif not r["pan_ok"]:
            r["problems"].append("PAN looks wrong")
        if not dep:
            r["problems"].append("TDS not paid")
        elif not dep.challan_no:
            r["problems"].append("Marked paid, no challan number")
        elif dep.paid_on and dep.paid_on > tds_due:
            r["problems"].append("Paid late")
        rows.append(r)

    def add(kind: str, text: str) -> None:
        checks.append({"kind": kind, "text": text})

    for who in sorted({r["supplier"] for r in rows if "No PAN" in r["problems"]}, key=str.lower):
        add("pan", f"{who} has no PAN: the return will show the higher no-PAN rate. Add the PAN on the TDS > Supplier PAN tab if you have it.")
    for who, pan in sorted({(r["supplier"], r["pan"]) for r in rows if "PAN looks wrong" in r["problems"]}):
        add("pan", f"{who}: PAN {pan} is not in the usual shape (5 letters, 4 numbers, 1 letter). Check it.")
    unpaid = [r for r in rows if not r["paid"]]
    if unpaid:
        months = sorted({r["date"][:7] for r in unpaid})
        add("unpaid", f"TDS of Rs. {sum(r['tds'] for r in unpaid):,.2f} on {len(unpaid)} bill(s) is not paid yet ({', '.join(months)}). Pay it from What to Pay > Government TDS before filing.")
    for r in rows:
        if "Marked paid, no challan number" in r["problems"]:
            add("challan", f"{r['supplier']} bill {r['bill_no']} ({r['date']}): the month is ticked as paid but has no challan number. The return needs the challan details.")
        if "Paid late" in r["problems"]:
            add("late", f"{r['supplier']} bill {r['bill_no']}: TDS paid on {r['challan_date']}, after the due date {r['tds_due']}. Interest may be due; ask your CA.")
    if pending:
        add("pending", f"{pending} bill(s) of this quarter with TDS are still waiting in Pending. Post them to Tally first; they are not in this return yet.")

    challans: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r["challan_no"]:
            c = challans.setdefault(r["challan_no"], {"challan_no": r["challan_no"], "date": r["challan_date"], "bank": r["bank"], "tds": 0.0, "bills": 0, "sections": set(), "suppliers": set()})
            c["tds"] = round(c["tds"] + r["tds"], 2)
            c["bills"] += 1
            c["sections"].add(r["section"])
            c["suppliers"].add(r["supplier"])
    challan_rows = [{**c, "sections": sorted(c["sections"]), "suppliers": sorted(c["suppliers"], key=str.lower)}
                    for c in sorted(challans.values(), key=lambda c: (c["date"] or "", c["challan_no"]))]

    sup: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        s = sup.setdefault(r["supplier"].lower(), {"supplier": r["supplier"], "pan": r["pan"], "bills": 0, "amount": 0.0, "tds": 0.0, "paid": 0.0, "challans": set(), "sections": set()})
        s["bills"] += 1
        s["amount"] = round(s["amount"] + r["amount"], 2)
        s["tds"] = round(s["tds"] + r["tds"], 2)
        s["paid"] = round(s["paid"] + (r["tds"] if r["challan_no"] else 0), 2)
        if r["challan_no"]:
            s["challans"].add(r["challan_no"])
        s["sections"].add(r["section"])
    sup_rows = [{**s, "challans": sorted(s["challans"]), "sections": sorted(s["sections"])} for s in sorted(sup.values(), key=lambda s: (-s["tds"], s["supplier"].lower()))]

    total = round(sum(r["tds"] for r in rows), 2)
    paid = round(sum(r["tds"] for r in rows if r["challan_no"]), 2)
    return {
        "company": company, "fy": fy, "quarter": q, "label": label, "date_from": d_from, "date_to": d_to, "due_date": due,
        "rows": rows, "challans": challan_rows, "suppliers": sup_rows, "checks": checks, "pending": pending,
        "totals": {"bills": len(rows), "suppliers": len(sup_rows), "amount": round(sum(r["amount"] for r in rows), 2), "tds": total,
                   "paid": paid, "unpaid": round(total - paid, 2), "challans": len(challan_rows)},
        "ready": bool(rows) and not checks,
    }


def to_xlsx(rep: Dict[str, Any]) -> bytes:
    from backend.app.services import excel_export as xl
    t = rep["totals"]
    head = [f"TDS return data - {rep['company']} - {rep['label']}",
            f"Bills dated {xl.dmy(rep['date_from'])} to {xl.dmy(rep['date_to'])}. Usual filing due date {xl.dmy(rep['due_date'])}.",
            "Quarterly TDS statement for payments other than salary (Form 26Q under the old Act). Confirm the form and dates with your CA."]
    ded = [[i + 1, r["supplier"], r["pan"] or "PANNOTAVBL", r["section"], r["nature"], r["bill_no"], xl.dmy(r["date"]), r["amount"], r["tds_on"],
            r["rate"], r["tds"], xl.dmy(r["date"]), r["challan_no"] or "", xl.dmy(r["challan_date"] or ""), r["bank"] or "", ", ".join(r["problems"])]
           for i, r in enumerate(rep["rows"])]
    ded.append(["Total", "", "", "", "", "", "", t["amount"], "", "", t["tds"], "", "", "", "", ""])
    chal = [[c["challan_no"], xl.dmy(c["date"] or ""), c["bank"] or "", c["bills"], c["tds"], ", ".join(c["sections"]), ", ".join(c["suppliers"])] for c in rep["challans"]]
    chal.append(["Total", "", "", sum(c["bills"] for c in rep["challans"]), t["paid"], "", ""])
    sups = [[s["supplier"], s["pan"] or "none", s["bills"], s["amount"], s["tds"], s["paid"], ", ".join(s["sections"]), ", ".join(s["challans"])] for s in rep["suppliers"]]
    sheets = [
        ("Deductees", ["No", "Supplier (deductee)", "PAN", "Section", "Nature of payment", "Bill no", "Date credited", "Amount paid / credited",
                       "TDS worked on", "Rate %", "TDS", "Date deducted", "Challan no", "Challan date", "Paid from", "To check"],
         ded, [8, 9, 11], [6, 28, 14, 22, 30, 16, 13, 18, 16, 8, 14, 13, 24, 13, 18, 40]),
        ("Challans", ["Challan no", "Date", "Paid from", "Bills", "TDS", "Sections", "Suppliers"], chal, [5], [26, 12, 18, 8, 14, 30, 40]),
        ("Certificates (16A)", ["Supplier", "PAN", "Bills", "Amount paid / credited", "TDS", "TDS paid", "Sections", "Challans"], sups, [4, 5, 6], [28, 14, 8, 20, 14, 14, 30, 40]),
    ]
    if rep["checks"]:
        sheets.append(("To check", ["What to check"], [[c["text"]] for c in rep["checks"]], [], [120]))
    return xl.workbook(head, sheets)
