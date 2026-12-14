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
