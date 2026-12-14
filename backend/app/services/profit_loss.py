"""Profit & Loss A/c for the CA screen, built from Tally's own 'Profit and Loss' report.

TallyFlow never works out sales, purchases or stock itself: every group total comes from Tally.
Only the two lines Tally's XML leaves out - Gross Profit / Loss and Nett Profit / Loss - are worked out here
(in exact paise, with Decimal) and then checked against Tally's Balance Sheet.

Tally's signs: a credit (income) is +, a debit (expense) is -.
The XML is flat: group rows (DSPACCNAME + PLAMT) and, after each, its lines (BSNAME + BSAMT).
A line is a ledger, or a sub-group that Tally shows collapsed; the group tree tells which.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

ZERO = Decimal("0.00")
CENT = Decimal("0.01")

# Tally's reserved groups that make up the statement, and the side / part of the statement they sit in
PRIMARY = {
    "sales accounts": "sales", "direct incomes": "direct_income", "income (direct)": "direct_income",
    "purchase accounts": "purchase", "direct expenses": "direct_expense", "expenses (direct)": "direct_expense",
    "indirect incomes": "indirect_income", "income (indirect)": "indirect_income",
    "indirect expenses": "indirect_expense", "expenses (indirect)": "indirect_expense",
    "opening stock": "opening_stock", "closing stock": "closing_stock",
}
TITLES = {"sales": "Sales Accounts", "direct_income": "Direct Incomes", "purchase": "Purchase Accounts",
          "direct_expense": "Direct Expenses", "indirect_income": "Indirect Incomes", "indirect_expense": "Indirect Expenses",
          "opening_stock": "Opening Stock", "closing_stock": "Closing Stock"}
CREDIT_KINDS = {"sales", "direct_income", "indirect_income", "closing_stock"}     # shown on the right (Cr) side
TRADING_DEBIT = ("opening_stock", "purchase", "direct_expense")
TRADING_CREDIT = ("sales", "direct_income", "closing_stock")


def _amt(text: Optional[str]) -> Decimal:
    """Tally leaves an amount empty when it is nil."""
    t = (text or "").strip().replace(",", "")
    if not t:
        return ZERO
    try:
        return Decimal(t).quantize(CENT)
    except InvalidOperation:
        return ZERO


def _name(el: ET.Element) -> str:
    return (el.findtext(".//DSPDISPNAME") or "").strip()


def parse(xml_text: str) -> List[Dict[str, Any]]:
    """Tally's P&L reply -> [{'name', 'amount' (Tally sign), 'lines': [{'name','amount'}]}], in Tally's order.
    A blank group or line amount is nil. Rows that only wrap other groups (such as 'Cost of Sales :') are dropped."""
    root = ET.fromstring(xml_text)
    groups: List[Dict[str, Any]] = []
    pending_group: Optional[str] = None
    pending_line: Optional[str] = None
    for el in list(root):
        if el.tag == "DSPACCNAME":
            pending_group = _name(el)
        elif el.tag == "PLAMT" and pending_group is not None:
            main, sub = _amt(el.findtext("BSMAINAMT")), _amt(el.findtext("PLSUBAMT"))
            groups.append({"name": pending_group, "amount": main if main != ZERO else sub, "lines": [],
                           "wrapper": pending_group.endswith(":")})
            pending_group = None
        elif el.tag == "BSNAME":
            pending_line = _name(el)
        elif el.tag == "BSAMT" and pending_line is not None:
            if groups:
                amount = _amt(el.findtext("BSSUBAMT")) or _amt(el.findtext("BSMAINAMT"))
                groups[-1]["lines"].append({"name": pending_line, "amount": amount})
            pending_line = None
    return [g for g in groups if not g["wrapper"]]


def tally_net_profit(bs_xml: str) -> Optional[Decimal]:
    """The 'Profit & Loss A/c' line of Tally's Balance Sheet (profit +, loss -), or None if the reply has none."""
    try:
        root = ET.fromstring(bs_xml)
    except ET.ParseError:
        return None
    name = None
    for el in list(root):
        if el.tag == "BSNAME":
            name = _name(el)
        elif el.tag == "BSAMT" and name and name.lower().replace("&amp;", "&") == "profit & loss a/c":
            return _amt(el.findtext("BSMAINAMT")) or _amt(el.findtext("BSSUBAMT"))
        elif el.tag == "BSAMT":
            name = None
    return None


def _group_tree(groups: List[Tuple[str, str]]) -> Dict[str, str]:
    return {n.strip().lower(): (p or "").strip().lower() for n, p in groups if n and n.strip()}


def _kind_of(name: str, tree: Dict[str, str]) -> Optional[str]:
    """Which part of the statement a group belongs to: walk up its parents to a reserved group."""
    g = name.strip().lower().rstrip(":").strip()
    for _ in range(30):
        if not g:
            return None
        if g in PRIMARY:
            return PRIMARY[g]
        g = tree.get(g, "")
    return None


def _disp(kind: str, tally_amount: Decimal) -> Decimal:
    """Amount as printed on its own side: expenses and opening stock are debits, so Tally's minus becomes plus."""
    return tally_amount if kind in CREDIT_KINDS else -tally_amount


def build(company: str, date_from: str, date_to: str, pl_xml: str, groups: List[Tuple[str, str]],
          bs_xml: str = "", books_from: str = "", pending: int = 0) -> Dict[str, Any]:
    tree = _group_tree(groups)
    warnings: List[str] = []
    sections: Dict[str, Dict[str, Any]] = {k: {"kind": k, "name": TITLES[k], "amount": ZERO, "lines": []} for k in TITLES}
    for g in parse(pl_xml):
        kind = _kind_of(g["name"], tree)
        if kind is None:
            # A group of its own (not under Tally's reserved ones): file it by which way the money went
            kind = "indirect_income" if g["amount"] > 0 else "indirect_expense"
            warnings.append(f"'{g['name']}' is not under a standard P&L group; it is shown under {TITLES[kind]}.")
        sec = sections[kind]
        lines = []
        for ln in g["lines"]:
            is_group = ln["name"].strip().lower() in tree
            lines.append({"name": ln["name"], "amount": _disp(kind, ln["amount"]), "is_group": is_group})
        total = _disp(kind, g["amount"])
        if g["name"].strip().lower() != TITLES[kind].lower() and not lines:
            lines_sum = ZERO                                     # e.g. 'Closing Stock' reported as one row
            sec["lines"].append({"name": g["name"], "amount": total, "is_group": False})
        else:
            lines_sum = sum((l["amount"] for l in lines), ZERO)
            sec["lines"].extend(lines)
        sec["amount"] += total
        if lines and abs(lines_sum - total) > CENT:
            warnings.append(f"{g['name']}: Tally's total {total} differs from the sum of its lines {lines_sum}.")

    def val(k: str) -> Decimal:
        return sections[k]["amount"]

    debit_trading = sum((val(k) for k in TRADING_DEBIT), ZERO)
    credit_trading = sum((val(k) for k in TRADING_CREDIT), ZERO)
    gross = credit_trading - debit_trading                      # + profit, - loss
    trading_total = max(debit_trading, credit_trading)
    left_pl = val("indirect_expense") + (-gross if gross < 0 else ZERO)
    right_pl = val("indirect_income") + (gross if gross > 0 else ZERO)
    net = right_pl - left_pl                                    # + profit, - loss
    pl_total = max(left_pl, right_pl)
    revenue = val("sales") + val("direct_income") + val("indirect_income")
    expenses = val("purchase") + val("direct_expense") + val("indirect_expense")
    sales_base = val("sales") + val("direct_income")

    check: Dict[str, Any] = {"checked": False, "tally_net_profit": None, "match": None}
    if bs_xml and books_from and date_from == books_from:
        tnp = tally_net_profit(bs_xml)
        if tnp is not None:
            check = {"checked": True, "tally_net_profit": tnp, "match": abs(tnp - net) <= CENT}
            if not check["match"]:
                warnings.append(f"Nett profit {net} does not match Tally's Balance Sheet figure {tnp}. Compare with Tally before relying on this.")
    return {
        "company": company, "date_from": date_from, "date_to": date_to,
        "sections": sections,
        "trading": {"debit_total": trading_total, "credit_total": trading_total, "gross": gross,
                    "gross_label": "Gross Profit" if gross >= 0 else "Gross Loss"},
        "profit_loss": {"debit_total": pl_total, "credit_total": pl_total, "net": net,
                        "net_label": "Nett Profit" if net >= 0 else "Nett Loss"},
        "cards": {"revenue": revenue, "gross": gross, "gross_pct": (gross / sales_base * 100).quantize(CENT) if sales_base > 0 else None,
                  "expenses": expenses, "net": net},
        "check": check, "warnings": warnings, "pending_count": pending,
    }


def to_json(report: Dict[str, Any]) -> Dict[str, Any]:
    """Money as plain numbers for the API."""
    def conv(o: Any) -> Any:
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, dict):
            return {k: conv(v) for k, v in o.items()}
        if isinstance(o, list):
            return [conv(v) for v in o]
        return o
    return conv(report)


# ---------------------------------------------------------------------------
# Layout: one list of rows, used by the screen, the Excel file and the PDF so they never differ
# ---------------------------------------------------------------------------
def _section_rows(sec: Dict[str, Any]) -> List[Dict[str, Any]]:
    heading = {"key": sec["kind"], "label": sec["name"], "amount": sec["amount"], "level": 0,
               "drill": None if sec["kind"] in ("opening_stock", "closing_stock") else sec["name"],
               "zero": sec["amount"] == ZERO and not any(l["amount"] != ZERO for l in sec["lines"])}
    return [heading] + [{"key": f"{sec['kind']}-{i}", "label": l["name"], "amount": l["amount"], "level": 1, "drill": l["name"],
                         "zero": l["amount"] == ZERO} for i, l in enumerate(sec["lines"])]


def layout(report: Dict[str, Any]) -> Dict[str, Any]:
    """The statement as rows. 'zero' marks a nil row and 'level' 1 a ledger line (a condensed view keeps level 0 only).
    t: the four columns of the Dr | Cr (Tally) form. vertical: one column, income then cost."""
    S, g, n = report["sections"], report["trading"]["gross"], report["profit_loss"]["net"]
    rows = lambda *k: [r for x in k for r in _section_rows(S[x])]  # noqa: E731
    tone = lambda key, label, amount, tn: {"key": key, "label": label, "amount": amount, "level": 0, "tone": tn, "drill": None, "zero": False}  # noqa: E731
    t_dr, t_cr = rows("opening_stock", "purchase", "direct_expense"), rows("sales", "direct_income", "closing_stock")
    (t_dr if g >= 0 else t_cr).append(tone("gp-co" if g >= 0 else "gl-co", "Gross Profit c/o" if g >= 0 else "Gross Loss c/o", abs(g), "good" if g >= 0 else "bad"))
    p_dr = ([tone("gl-bf", "Gross Loss b/f", -g, "bad")] if g < 0 else []) + rows("indirect_expense")
    p_cr = ([tone("gp-bf", "Gross Profit b/f", g, "good")] if g > 0 else []) + rows("indirect_income")
    (p_dr if n >= 0 else p_cr).append(tone("np" if n >= 0 else "nl", "Nett Profit" if n >= 0 else "Nett Loss", abs(n), "good" if n >= 0 else "bad"))
    tr, pl_ = report["trading"], report["profit_loss"]
    total = lambda key, label, amount: {"key": key, "label": label, "amount": amount, "level": 0, "tone": "total", "drill": None, "zero": False}  # noqa: E731
    vertical = (rows("sales", "direct_income", "closing_stock")
                + [total("v-income", "Total income (trading)", sum((S[k]["amount"] for k in TRADING_CREDIT), ZERO))]
                + rows("opening_stock", "purchase", "direct_expense")
                + [total("v-cost", "Total cost (trading)", sum((S[k]["amount"] for k in TRADING_DEBIT), ZERO)),
                   tone("v-gross", tr["gross_label"], abs(g), "good" if g >= 0 else "bad")]
                + rows("indirect_income", "indirect_expense")
                + [tone("v-net", pl_["net_label"], abs(n), "good" if n >= 0 else "bad")])
    return {"t": {"trading_dr": t_dr, "trading_cr": t_cr, "pl_dr": p_dr, "pl_cr": p_cr}, "vertical": vertical}


def pick(rows: List[Dict[str, Any]], show_zero: bool = False, detailed: bool = True) -> List[Dict[str, Any]]:
    """Rows to show: nil ones only when asked for, ledger lines only in the detailed view."""
    out = []
    for r in rows:
        if r["level"] > 0 and not detailed:
            continue
        if r["zero"] and not show_zero:
            continue
        out.append(r)
    return out


def _title(report: Dict[str, Any]) -> List[str]:
    def d(x: str) -> str:
        return f"{x[8:10]}-{x[5:7]}-{x[0:4]}"
    c = report["check"]
    lines = [report["company"], "Profit & Loss A/c", f"{d(report['date_from'])} to {d(report['date_to'])}  -  as read from Tally Prime"]
    if c["checked"]:
        lines.append("Nett profit " + ("matches Tally's Balance Sheet." if c["match"] else "DOES NOT match Tally's Balance Sheet: compare with Tally."))
    if report.get("pending_count"):
        n = report["pending_count"]
        lines.append(f"Note: {n} {'entry is' if n == 1 else 'entries are'} still in TallyFlow's Pending list and not in Tally, so left out.")
    lines += [f"Note: {w}" for w in report["warnings"]]
    return lines


def _blocks(report: Dict[str, Any], view: str, show_zero: bool, detailed: bool):
    """[(heading, left rows, right rows, left total, right total)] for the T form, or [(heading, rows, None, None, None)] vertical."""
    lay = layout(report)
    if view == "vertical":
        return [("Profit & Loss A/c", pick(lay["vertical"], show_zero, detailed), None, None, None)]
    t, tr, pl_ = lay["t"], report["trading"], report["profit_loss"]
    return [("Trading Account", pick(t["trading_dr"], show_zero, detailed), pick(t["trading_cr"], show_zero, detailed), tr["debit_total"], tr["credit_total"]),
            ("Profit & Loss Account", pick(t["pl_dr"], show_zero, detailed), pick(t["pl_cr"], show_zero, detailed), pl_["debit_total"], pl_["credit_total"])]


def to_xlsx(report: Dict[str, Any], view: str = "t", show_zero: bool = False, detailed: bool = True) -> bytes:
    import io
    from itertools import zip_longest
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    money = "#,##0.00"
    ws = Workbook().active
    ws.title = "Profit & Loss"
    for i, line in enumerate(_title(report)):
        ws.append([line])
        ws.cell(row=i + 1, column=1).font = Font(bold=(i < 2), size=13 if i == 0 else 10)
    ws.append([])
    head_fill, bold, top = PatternFill("solid", fgColor="E8EEF7"), Font(bold=True), Border(top=Side(style="thin"))
    green, red = Font(bold=True, color="15803D"), Font(bold=True, color="B91C1C")

    def put(cells):
        ws.append(cells)
        return ws.max_row

    def style(rown, row, col):
        if row is None:
            return
        c, a = ws.cell(row=rown, column=col), ws.cell(row=rown, column=col + 1)
        a.number_format = money
        a.alignment = Alignment(horizontal="right")
        if row["level"] == 0:
            c.font = a.font = {"good": green, "bad": red}.get(row.get("tone"), bold)
        else:
            c.alignment = Alignment(indent=2)
        if row.get("tone") == "total":
            c.border = a.border = top

    for heading, left, right, lt, rt in _blocks(report, view, show_zero, detailed):
        r = put([heading]); ws.cell(row=r, column=1).font = Font(bold=True, size=11)
        if right is None:
            r = put(["Particulars", "Amount (Rs.)"])
            for col in (1, 2):
                ws.cell(row=r, column=col).font = bold; ws.cell(row=r, column=col).fill = head_fill
            for row in left:
                rn = put([row["label"], float(row["amount"])]); style(rn, row, 1)
        else:
            r = put(["Particulars (Dr)", "Amount (Rs.)", "Particulars (Cr)", "Amount (Rs.)"])
            for col in range(1, 5):
                ws.cell(row=r, column=col).font = bold; ws.cell(row=r, column=col).fill = head_fill
            for a, b in zip_longest(left, right):
                rn = put([a["label"] if a else None, float(a["amount"]) if a else None, b["label"] if b else None, float(b["amount"]) if b else None])
                style(rn, a, 1); style(rn, b, 3)
            rn = put(["Total", float(lt), "Total", float(rt)])
            for col in range(1, 5):
                ws.cell(row=rn, column=col).font = bold; ws.cell(row=rn, column=col).border = top
            ws.cell(row=rn, column=2).number_format = ws.cell(row=rn, column=4).number_format = money
        put([])
    for col, w in zip("ABCD", (44, 18, 44, 18) if view != "vertical" else (54, 20, 4, 4)):
        ws.column_dimensions[col].width = w
    out = io.BytesIO()
    ws.parent.save(out)
    return out.getvalue()


def to_pdf(report: Dict[str, Any], view: str = "t", show_zero: bool = False, detailed: bool = True) -> bytes:
    import io
    from itertools import zip_longest
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("pl_small", fontSize=8, leading=10)
    m = lambda x: f"{x:,.2f}"  # noqa: E731
    vertical = view == "vertical"
    page = A4 if vertical else landscape(A4)
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Profit & Loss A/c - {report['company']}")
    lines = _title(report)
    story = [Paragraph(f"<b>{escape(lines[0])}</b>", styles["Title"]), Paragraph(f"<b>{escape(lines[1])}</b>", styles["Heading3"]),
             Paragraph(escape(lines[2]), small)]
    for extra in lines[3:]:
        story.append(Paragraph(f"<font color='#92400E'>{escape(extra)}</font>", small))
    story.append(Spacer(1, 4 * mm))
    usable = page[0] - 28 * mm
    GOOD, BAD = colors.HexColor("#15803D"), colors.HexColor("#B91C1C")

    def cells(row, label_w):
        if row is None:
            return ["", ""]
        pad = "&nbsp;" * (6 if row["level"] else 0)
        bold = row["level"] == 0 or row.get("tone") in ("good", "bad")
        text = f"<b>{escape(row['label'])}</b>" if bold else escape(row["label"])
        if row.get("tone") in ("good", "bad"):                      # a Paragraph ignores the table's TEXTCOLOR
            text = f"<font color='{'#15803D' if row['tone'] == 'good' else '#B91C1C'}'>{text}</font>"
        lab = Paragraph(pad + text, small)
        return [lab, m(row["amount"])]

    for heading, left, right, lt, rt in _blocks(report, view, show_zero, detailed):
        story.append(Paragraph(f"<b>{heading}</b>", styles["Heading4"]))
        style = [("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#B8C2D0")),
                 ("VALIGN", (0, 0), (-1, -1), "TOP")]
        if right is None:
            data = [["Particulars", "Amount (Rs.)"]] + [cells(r, 0) for r in left]
            widths, money_cols, pairs = [usable * 0.72, usable * 0.28], (1,), [(left, 0)]
        else:
            data = [["Particulars (Dr)", "Amount (Rs.)", "Particulars (Cr)", "Amount (Rs.)"]]
            data += [cells(a, 0) + cells(b, 0) for a, b in zip_longest(left, right)]
            data.append(["Total", m(lt), "Total", m(rt)])
            style += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8), ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black)]
            widths, money_cols, pairs = [usable * 0.31, usable * 0.19, usable * 0.31, usable * 0.19], (1, 3), [(left, 0), (right, 2)]
        for rows_, col in pairs:
            for i, r in enumerate(rows_, start=1):
                if r.get("tone") in ("good", "bad"):
                    style += [("TEXTCOLOR", (col + 1, i), (col + 1, i), GOOD if r["tone"] == "good" else BAD), ("FONT", (col + 1, i), (col + 1, i), "Helvetica-Bold", 8)]
                elif r["level"] == 0:
                    style.append(("FONT", (col + 1, i), (col + 1, i), "Helvetica-Bold", 8))
                if r.get("tone") == "total":
                    style.append(("LINEABOVE", (col, i), (col + 1, i), 0.6, colors.black))
        style += [("ALIGN", (c, 0), (c, -1), "RIGHT") for c in money_cols]
        tb = Table(data, colWidths=widths, repeatRows=1)
        tb.setStyle(TableStyle(style))
        story += [tb, Spacer(1, 5 * mm)]
    doc.build(story)
    return out.getvalue()


def group_ledgers(group: str, ledger_parents: Dict[str, str], groups: List[Tuple[str, str]]) -> List[str]:
    """Every ledger in `group` or in a group inside it, at any depth."""
    tree = _group_tree(groups)
    target = group.strip().lower()
    out = []
    for ledger, parent in ledger_parents.items():
        g = (parent or "").strip().lower()
        for _ in range(30):
            if not g:
                break
            if g == target:
                out.append(ledger)
                break
            g = tree.get(g, "")
    return out


def ledger_vouchers(vouchers: List[Dict[str, Any]], names: List[str]) -> List[Dict[str, Any]]:
    """Vouchers touching any of `names`, with what they did to those ledgers (Tally's sign: credit +, debit -)."""
    wanted = {n.strip().lower() for n in names}
    rows = []
    for v in vouchers:
        amount = sum((Decimal(str(a)) for n, a in v["lines"] if n.strip().lower() in wanted), ZERO)
        if any(n.strip().lower() in wanted for n, _ in v["lines"]):
            rows.append({"date": v["date"], "type": v["type"], "number": v["number"], "party": v.get("party", ""),
                         "ref": v.get("ref", ""), "narration": v.get("narration", ""), "amount": amount.quantize(CENT)})
    rows.sort(key=lambda r: (r["date"], r["number"]))
    return rows
