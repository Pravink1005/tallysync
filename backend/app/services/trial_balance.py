"""Trial Balance for the CA screen, built from Tally's own 'Trial Balance' report (closing Debit / Credit).

Every figure comes from Tally. Here we only read the reply, keep Tally's order, and run the checks.
All money is exact paise (Decimal). Tally's signs: a debit is written as a minus, a credit as a plus; on screen both are positive.

The reply is flat: a DSPACCNAME row, then a DSPACCINFO row with DSPCLDRAMT / DSPCLCRAMT. It lists each top-level group and
the ledgers or sub-groups directly under it (not the ledgers inside a sub-group). The group tree tells which is which.
Tally's export does NOT carry its 'Difference in opening balances' line, so when Debit and Credit differ we show the difference
on its own, and say whether it is the opening difference (the same amount sits in the books before they begin).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from backend.app.services import profit_loss as pl

ZERO, CENT = pl.ZERO, pl.CENT
INCOME = {"sales", "direct_income", "indirect_income"}
EXPENSE = {"purchase", "direct_expense", "indirect_expense"}
OPENING_DIFF = "Difference in opening balances"
PL_ACCOUNT = "profit & loss a/c"


def _key(name: str) -> str:
    return name.strip().lower()


def _amount(el: Optional[ET.Element], tag: str) -> Decimal:
    if el is None:
        return ZERO
    return abs(pl._amt(el.findtext(f".//{tag}")))


def parse(xml_text: str, groups: List[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """Tally's reply -> [{'name','dr','cr','children':[{'name','dr','cr','is_group'}]}], in Tally's order."""
    tree = pl._group_tree(groups)
    root = ET.fromstring(xml_text)
    out: List[Dict[str, Any]] = []
    name: Optional[str] = None
    for el in list(root):
        if el.tag == "DSPACCNAME":
            name = pl._name(el)
        elif el.tag == "DSPACCINFO" and name:
            row = {"name": name, "dr": _amount(el, "DSPCLDRAMTA"), "cr": _amount(el, "DSPCLCRAMTA"), "children": []}
            key = name.strip().lower()
            top = (key in tree and tree[key] in ("", "primary")) or key == PL_ACCOUNT     # Tally adds 'Profit & Loss A/c' (the result before the period) mid-year
            if top or not out:
                out.append(row)
            else:
                row["is_group"] = key in tree
                out[-1]["children"].append(row)
            name = None
    return out


def _sum(rows: List[Dict[str, Any]], key: str) -> Decimal:
    return sum((r[key] for r in rows), ZERO)


def net_of(xml_text: str, groups: List[Tuple[str, str]]) -> Decimal:
    """Credits minus debits of the reply (0 when it balances)."""
    rows = parse(xml_text, groups)
    return _sum(rows, "cr") - _sum(rows, "dr")


def day_before(iso: str) -> str:
    return (date.fromisoformat(iso) - timedelta(days=1)).isoformat()


def build(company: str, date_from: str, date_to: str, tb_xml: str, groups: List[Tuple[str, str]], books_from: str = "",
          pre_xml: str = "", pl_xml: str = "", bs_xml: str = "", pending: int = 0) -> Dict[str, Any]:
    """pre_xml: the same report as at the day before the books begin (shows the opening difference); pl_xml / bs_xml:
    Tally's Profit & Loss / Balance Sheet for the period, used only for the profit cross-check."""
    tree = pl._group_tree(groups)
    rows = parse(tb_xml, groups)
    warnings: List[str] = []
    for g in rows:
        g["kind"] = pl._kind_of(g["name"], tree)
    t_dr, t_cr = _sum(rows, "dr"), _sum(rows, "cr")
    diff = t_dr - t_cr                                              # + : debits are more
    opening_diff = ZERO
    if pre_xml:
        try:
            opening_diff = -net_of(pre_xml, groups)                 # same sign as diff
        except ET.ParseError:
            opening_diff = ZERO
    explained = diff != ZERO and abs(diff - opening_diff) <= CENT
    extra: Optional[Dict[str, Any]] = None
    if diff != ZERO:
        extra = {"name": OPENING_DIFF if explained else "Difference", "dr": ZERO if diff > 0 else -diff,
                 "cr": diff if diff > 0 else ZERO, "explained": explained}
    # check 1: Debit = Credit (with the opening difference shown on its own)
    c1 = {"ok": diff == ZERO or explained, "debit": t_dr + (extra["dr"] if extra else ZERO), "credit": t_cr + (extra["cr"] if extra else ZERO),
          "difference": diff, "note": ("Tally keeps a 'Difference in opening balances' of this amount from before the books begin; "
                                       "its export leaves the line out, so it is added here on its own." if explained else "")}
    if diff != ZERO and not explained:
        warnings.append(f"Debit and Credit differ by Rs. {abs(diff):,.2f}. Compare with Tally's Trial Balance before relying on this.")
    # check 3: each group equals what is listed under it
    bad = []
    for g in rows:
        # Tally lists groups inside groups one after another: only the lines directly under this group add up to it
        # (a group inside a sub-group is already part of that sub-group)
        direct = [c for c in g["children"] if not c.get("is_group") or tree.get(c["name"].strip().lower(), "") == g["name"].strip().lower()]
        if direct and (_sum(direct, "dr") != g["dr"] or _sum(direct, "cr") != g["cr"]):
            bad.append(g["name"])
    c3 = {"ok": not bad, "bad": bad}
    if bad:
        warnings.append("These groups do not equal the lines listed under them: " + ", ".join(bad) + ".")
    # check 4: Income - Expenses = nett profit on the Profit & Loss screen
    income = sum((g["cr"] - g["dr"] for g in rows if g["kind"] in INCOME), ZERO)
    expense = sum((g["dr"] - g["cr"] for g in rows if g["kind"] in EXPENSE), ZERO)
    implied = income - expense
    c4: Dict[str, Any] = {"checked": False, "implied": implied, "pl_net": None, "match": None, "reason": ""}
    if not pl_xml:
        c4["reason"] = "Profit & Loss was not read."
    else:
        try:
            p = pl.build(company, date_from, date_to, pl_xml, groups, bs_xml, books_from, pending)
            stock = any(p["sections"][k]["amount"] != ZERO for k in ("opening_stock", "closing_stock"))
            if stock:
                c4["reason"] = "Tally has valued stock, which the Trial Balance does not carry, so the two profits are not comparable."
            else:
                c4.update(checked=True, pl_net=p["profit_loss"]["net"], match=abs(p["profit_loss"]["net"] - implied) <= CENT)
                if not c4["match"]:
                    warnings.append(f"Income less expenses {implied} does not match the Profit & Loss {p['profit_loss']['net']}. Compare with Tally.")
        except Exception:  # noqa: BLE001
            c4["reason"] = "Profit & Loss could not be read."
    return {"company": company, "date_from": date_from, "date_to": date_to, "groups": rows, "extra": extra,
            "totals": {"debit": c1["debit"], "credit": c1["credit"]},
            "cards": {"debit": c1["debit"], "credit": c1["credit"], "difference": diff if not explained else ZERO, "profit": implied},
            "checks": {"balanced": c1, "groups": c3, "profit": c4}, "warnings": warnings, "pending_count": pending}


def _movement(vouchers: List[Dict[str, Any]]) -> Dict[str, List[Decimal]]:
    """ledger (lower case) -> [debit, credit] of the period, from the vouchers' lines (Tally: debit -, credit +)."""
    out: Dict[str, List[Decimal]] = {}
    for v in vouchers:
        for name, amount in v["lines"]:
            a = Decimal(str(amount)).quantize(CENT)
            m = out.setdefault(name.strip().lower(), [ZERO, ZERO])
            if a < ZERO:
                m[0] += -a
            else:
                m[1] += a
    return out


def _net(dr: Decimal, cr: Decimal) -> Decimal:
    return dr - cr                                               # + is a debit balance


def _pair(net: Decimal) -> Dict[str, Decimal]:
    return {"dr": net if net > ZERO else ZERO, "cr": -net if net < ZERO else ZERO}


def add_full(report: Dict[str, Any], vouchers: List[Dict[str, Any]], ledger_parents: Dict[str, str], groups: List[Tuple[str, str]],
             prior_xml: str = "") -> Dict[str, Any]:
    """The Full CA view: Opening | Transactions | Closing for every line. One balance per line (its net Debit or Credit).
    Transactions are added up from the period's vouchers; Opening = Closing less the transactions (a nominal account, which
    Tally starts afresh each period, must come out nil: that is checked). When the period starts after the books began, Opening is
    also compared with Tally's own Trial Balance for the day before (`prior_xml`)."""
    tree = pl._group_tree(groups)
    mov = _movement(vouchers)
    parents = {k.strip().lower(): (v or "") for k, v in ledger_parents.items()}
    assigned: set = set()
    cache: Dict[str, List[str]] = {}

    def ledgers_of(group: str) -> List[str]:
        k = group.strip().lower()
        if k not in cache:
            cache[k] = [n.strip().lower() for n in pl.group_ledgers(group, parents, groups)]
        return cache[k]

    def line(name: str, dr: Decimal, cr: Decimal, is_group: bool, kind: Optional[str]) -> Dict[str, Any]:
        names = ledgers_of(name) if (is_group or name.strip().lower() in tree) else [name.strip().lower()]
        m_dr = sum((mov.get(n, [ZERO, ZERO])[0] for n in names), ZERO)
        m_cr = sum((mov.get(n, [ZERO, ZERO])[1] for n in names), ZERO)
        close = _net(dr, cr)
        return {"name": name, "is_group": is_group, "kind": kind, "opening": _pair(close - (m_dr - m_cr)),
                "mov_dr": m_dr, "mov_cr": m_cr, "closing": _pair(close), "_names": names}

    rows: List[Dict[str, Any]] = []
    for g in report["groups"]:
        top = line(g["name"], g["dr"], g["cr"], True, g.get("kind"))
        assigned.update(top["_names"])
        top["children"] = [line(c["name"], c["dr"], c["cr"], bool(c.get("is_group")), g.get("kind")) for c in g["children"]]
        rows.append(top)
    extra = report.get("extra")
    extra_row = None
    if extra:
        ex = _net(extra["dr"], extra["cr"])
        extra_row = {"name": extra["name"], "opening": _pair(ex), "mov_dr": ZERO, "mov_cr": ZERO, "closing": _pair(ex), "explained": extra["explained"]}
    def total(key: str, side: str) -> Decimal:
        return sum((r[key][side] if isinstance(r[key], dict) else r[key] for r in rows), ZERO) + \
               ((extra_row[key][side] if isinstance(extra_row[key], dict) else extra_row[key]) if extra_row else ZERO)
    totals = {"opening": {"dr": total("opening", "dr"), "cr": total("opening", "cr")},
              "mov": {"dr": sum((r["mov_dr"] for r in rows), ZERO), "cr": sum((r["mov_cr"] for r in rows), ZERO)},
              "closing": {"dr": total("closing", "dr"), "cr": total("closing", "cr")}}
    warnings: List[str] = []
    # movement: every voucher line sits in a group, and the transactions balance
    lost = sorted(n for n in mov if n not in assigned)
    v_dr = sum((m[0] for m in mov.values()), ZERO)
    v_cr = sum((m[1] for m in mov.values()), ZERO)
    m_ok = not lost and v_dr == v_cr
    c_mov = {"ok": m_ok, "debit": v_dr, "credit": v_cr, "unplaced": lost[:10]}
    if lost:
        warnings.append("Vouchers touch ledgers that are in none of the groups above: " + ", ".join(lost[:5]) + ". Transactions may be incomplete.")
    if v_dr != v_cr:
        warnings.append(f"The period's vouchers do not balance (Debit {v_dr}, Credit {v_cr}).")
    # opening: a nominal account starts nil; real accounts match Tally's own balances the day before
    bad_nominal = [r["name"] for r in rows if r["kind"] is not None and (r["opening"]["dr"] or r["opening"]["cr"])]
    bad_prior: List[str] = []
    prior_checked = False
    if prior_xml:
        try:
            prior = {g["name"].strip().lower(): _net(g["dr"], g["cr"]) for g in parse(prior_xml, groups)}
            prior[PL_ACCOUNT] = None                         # the result before the period is Tally's own sum of the nominal accounts: not compared
            prior_checked = True
            bad_prior = [r["name"] for r in rows if r["kind"] is None and r["name"].strip().lower() != PL_ACCOUNT
                         and abs(_net(r["opening"]["dr"], r["opening"]["cr"]) - prior.get(r["name"].strip().lower(), ZERO)) > CENT]
        except ET.ParseError:
            prior_checked = False
    c_open = {"ok": not bad_nominal and not bad_prior, "nominal_not_nil": bad_nominal, "differs_from_tally": bad_prior, "against_tally": prior_checked}
    if bad_nominal:
        warnings.append("Opening is not nil for: " + ", ".join(bad_nominal) + ". The period's vouchers may be incomplete.")
    if bad_prior:
        warnings.append("Opening differs from Tally's balance the day before for: " + ", ".join(bad_prior) + ".")
    for r in rows:
        r.pop("_names", None)
        for c in r["children"]:
            c.pop("_names", None)
    report["full"] = {"groups": rows, "extra": extra_row, "totals": totals, "checks": {"movement": c_mov, "opening": c_open}}
    report["warnings"] = report["warnings"] + warnings
    return report


# ---------------------------------------------------------------------------- downloads (Excel / PDF)

def _d(x: str) -> str:
    return f"{x[8:10]}-{x[5:7]}-{x[0:4]}"


def _title(report: Dict[str, Any]) -> List[str]:
    lines = [report["company"], "Trial Balance", f"{_d(report['date_from'])} to {_d(report['date_to'])}  -  as read from Tally Prime"]
    if report.get("pending_count"):
        n = report["pending_count"]
        lines.append(f"Note: {n} {'entry is' if n == 1 else 'entries are'} still in TallyFlow's Pending list and not in Tally, so left out.")
    lines += [f"Note: {w}" for w in report["warnings"]]
    return lines


def check_lines(report: Dict[str, Any]) -> List[Tuple[str, Optional[bool], str]]:
    """The checks in words: (label, ok - None means not compared, detail)."""
    m = lambda v: f"{v:,.2f}"  # noqa: E731
    c = report["checks"]
    b, p = c["balanced"], c["profit"]
    out: List[Tuple[str, Optional[bool], str]] = [
        ("Debit = Credit", b["ok"], f"Debit {m(b['debit'])}, Credit {m(b['credit'])}" + (f". {b['note']}" if b.get("note") else "")),
        ("Every group = its lines", c["groups"]["ok"], "Each group total equals the lines listed under it" if c["groups"]["ok"] else "Does not add up: " + ", ".join(c["groups"]["bad"])),
        ("Profit agrees with Profit & Loss", p["match"] if p["checked"] else None,
         f"Income less expenses {m(p['implied'])}, Profit & Loss {m(p['pl_net'])}" if p["checked"] else "Not compared. " + p["reason"])]
    f = report.get("full")
    if f:
        mv, op = f["checks"]["movement"], f["checks"]["opening"]
        out.append(("Transactions: every voucher line is in a group", mv["ok"], f"Debit {m(mv['debit'])}, Credit {m(mv['credit'])}"
                    + ("" if mv["ok"] and not mv["unplaced"] else ". In no group: " + ", ".join(mv["unplaced"]))))
        why = [f"{n} should start nil" for n in op["nominal_not_nil"]] + [f"{n} differs from Tally's balance the day before" for n in op["differs_from_tally"]]
        out.append(("Closing = Opening + Debit - Credit", op["ok"], ("Every line adds up" + (", and Opening agrees with Tally's balance the day before" if op["against_tally"] else "; income and expense lines start nil")) if op["ok"] else "; ".join(why)))
    return out


def export_table(report: Dict[str, Any], view: str = "closing", show_zero: bool = False, detailed: bool = True):
    """What both downloads print: (column titles, rows [(label, level, [amounts or None])], total amounts, extra-row index list).
    closing -> Debit, Credit.  full -> Opening Dr/Cr, Transactions Dr/Cr, Closing Dr/Cr."""
    full = view == "full" and report.get("full")
    if full:
        def vals(r):
            return [r["opening"]["dr"], r["opening"]["cr"], r["mov_dr"], r["mov_cr"], r["closing"]["dr"], r["closing"]["cr"]]
        groups, extra, t = report["full"]["groups"], report["full"]["extra"], report["full"]["totals"]
        totals = [t["opening"]["dr"], t["opening"]["cr"], t["mov"]["dr"], t["mov"]["cr"], t["closing"]["dr"], t["closing"]["cr"]]
        cols = ["Opening Dr", "Opening Cr", "Transactions Dr", "Transactions Cr", "Closing Dr", "Closing Cr"]
    else:
        def vals(r):
            return [r["dr"], r["cr"]]
        groups, extra, totals = report["groups"], report.get("extra"), [report["totals"]["debit"], report["totals"]["credit"]]
        cols = ["Debit", "Credit"]
    keep = lambda r: show_zero or any(vals(r))  # noqa: E731
    rows: List[Tuple[str, int, List[Decimal]]] = []
    for g in groups:
        if not keep(g):
            continue
        rows.append((g["name"], 0, vals(g)))
        if detailed:
            rows += [(c["name"], 1, vals(c)) for c in g["children"] if keep(c)]
    if extra:
        rows.append((extra["name"], 0, vals(extra) if full else [extra["dr"], extra["cr"]]))
    return cols, rows, totals


def to_xlsx(report: Dict[str, Any], view: str = "closing", show_zero: bool = False, detailed: bool = True) -> bytes:
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    money, bold, top = "#,##0.00", Font(bold=True), Border(top=Side(style="thin"))
    head_fill = PatternFill("solid", fgColor="E8EEF7")
    wb = Workbook()
    ws = wb.active
    ws.title = "Trial Balance"
    for i, line in enumerate(_title(report)):
        ws.append([line])
        ws.cell(row=i + 1, column=1).font = Font(bold=(i < 2), size=13 if i == 0 else 10)
    ws.append([])
    cols, rows, totals = export_table(report, view, show_zero, detailed)

    def head(sheet, titles):
        sheet.append(titles)
        for c in range(1, len(titles) + 1):
            cell = sheet.cell(row=sheet.max_row, column=c)
            cell.font, cell.fill = bold, head_fill
            if c > 1:
                cell.alignment = Alignment(horizontal="right")

    head(ws, ["Particulars"] + cols)
    for label, level, vals in rows:
        ws.append([label] + [float(v) if v else None for v in vals])
        r = ws.max_row
        if level == 0:
            ws.cell(row=r, column=1).font = bold
            for c in range(2, len(vals) + 2):
                ws.cell(row=r, column=c).font = bold
        else:
            ws.cell(row=r, column=1).alignment = Alignment(indent=2)
    ws.append(["Grand Total"] + [float(v) for v in totals])
    for c in range(1, len(totals) + 2):
        cell = ws.cell(row=ws.max_row, column=c)
        cell.font, cell.border = bold, top
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=2, max_col=len(cols) + 1):
        for cell in row:
            cell.number_format = money
    ws.column_dimensions["A"].width = 46
    for i in range(len(cols)):
        ws.column_dimensions[chr(66 + i)].width = 18
    # Ledger-wise: one flat line per ledger / sub-group, with its group, for filtering and totalling
    lw = wb.create_sheet("Ledger-wise")
    head(lw, ["Group", "Line"] + cols)
    full = view == "full" and report.get("full")
    vals = (lambda r: [r["opening"]["dr"], r["opening"]["cr"], r["mov_dr"], r["mov_cr"], r["closing"]["dr"], r["closing"]["cr"]]) if full else (lambda r: [r["dr"], r["cr"]])
    for g in (report["full"]["groups"] if full else report["groups"]):
        for c in (g["children"] or [g]):
            lw.append([g["name"], c["name"]] + [float(v) if v else None for v in vals(c)])
    for row in lw.iter_rows(min_row=2, max_row=lw.max_row, min_col=3, max_col=len(cols) + 2):
        for cell in row:
            cell.number_format = money
    lw.column_dimensions["A"].width = lw.column_dimensions["B"].width = 36
    for i in range(len(cols)):
        lw.column_dimensions[chr(67 + i)].width = 18
    # Checks
    ck = wb.create_sheet("Checks")
    head(ck, ["Check", "Result", "Detail"])
    for label, ok, detail in check_lines(report):
        ck.append([label, "OK" if ok else "NOT COMPARED" if ok is None else "DIFFERS", detail])
        ck.cell(row=ck.max_row, column=2).font = Font(bold=True, color="15803D" if ok else "6B7280" if ok is None else "B91C1C")
    ck.column_dimensions["A"].width, ck.column_dimensions["B"].width, ck.column_dimensions["C"].width = 46, 16, 100
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(report: Dict[str, Any], view: str = "closing", show_zero: bool = False, detailed: bool = True) -> bytes:
    import io
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("tb_small", fontSize=8, leading=10)
    cols, rows, totals = export_table(report, view, show_zero, detailed)
    full = len(cols) == 6
    page = landscape(A4) if full else A4
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=14 * mm,
                            title=f"Trial Balance - {report['company']}")
    lines = _title(report)
    story = [Paragraph(f"<b>{escape(lines[0])}</b>", styles["Title"]), Paragraph(f"<b>{escape(lines[1])}</b>", styles["Heading3"]), Paragraph(escape(lines[2]), small)]
    story += [Paragraph(f"<font color='#92400E'>{escape(x)}</font>", small) for x in lines[3:]]
    story.append(Spacer(1, 3 * mm))
    m = lambda v: f"{v:,.2f}" if v else ""  # noqa: E731
    usable = page[0] - 28 * mm
    first = usable * (0.32 if full else 0.6)
    each = (usable - first) / len(cols)
    data: List[List[Any]] = []
    style = [("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#B8C2D0")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("ALIGN", (1, 0), (-1, -1), "RIGHT")]
    if full:
        data.append(["Particulars", "Opening", "", "Transactions", "", "Closing", ""])
        data.append(["", "Debit", "Credit", "Debit", "Credit", "Debit", "Credit"])
        style += [("SPAN", (1, 0), (2, 0)), ("SPAN", (3, 0), (4, 0)), ("SPAN", (5, 0), (6, 0)), ("ALIGN", (1, 0), (-1, 0), "CENTER"), ("SPAN", (0, 0), (0, 1)),
                  ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#E8EEF7")), ("FONT", (0, 0), (-1, 1), "Helvetica-Bold", 8)]
        head_rows = 2
    else:
        data.append(["Particulars", "Debit (Rs.)", "Credit (Rs.)"])
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8)]
        head_rows = 1
    for i, (label, level, vals) in enumerate(rows, start=head_rows):
        data.append([Paragraph(("&nbsp;" * 6 if level else "") + (f"<b>{escape(label)}</b>" if level == 0 else escape(label)), small)] + [m(v) for v in vals])
        if level == 0:
            style.append(("FONT", (1, i), (-1, i), "Helvetica-Bold", 8))
    data.append(["Grand Total"] + [f"{v:,.2f}" for v in totals])
    style += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8), ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black)]
    tbl = Table(data, colWidths=[first] + [each] * len(cols), repeatRows=head_rows)
    tbl.setStyle(TableStyle(style))
    story += [tbl, Spacer(1, 4 * mm), Paragraph("<b>Checks</b>", styles["Heading4"])]
    for label, ok, detail in check_lines(report):
        colour, word = ("#15803D", "OK") if ok else ("#6B7280", "Not compared") if ok is None else ("#B91C1C", "DIFFERS")
        story.append(Paragraph(f"<font color='{colour}'><b>{word}</b></font> &nbsp; <b>{escape(label)}</b>: {escape(detail)}", small))

    def footer(canvas, d):
        canvas.saveState(); canvas.setFont("Helvetica", 7); canvas.setFillColor(colors.HexColor("#6B7280"))
        canvas.drawString(14 * mm, 8 * mm, f"{report['company']} - Trial Balance {_d(report['date_from'])} to {_d(report['date_to'])}")
        canvas.drawRightString(page[0] - 14 * mm, 8 * mm, f"Page {d.page}")
        canvas.restoreState()
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def _f(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dict):
        return {k: _f(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_f(x) for x in v]
    return v


def to_json(report: Dict[str, Any]) -> Dict[str, Any]:
    return _f(report)
