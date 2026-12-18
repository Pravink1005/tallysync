"""Balance Sheet for the CA screen, built from Tally's own 'Balance Sheet' report.

TallyFlow never works out a group total itself: every figure comes from Tally. What is done here is
  * reading the flat reply into groups and their lines,
  * placing each group on the Liabilities or the Assets side, and
  * three checks that prove the picture is right (sides equal, nett profit agrees, groups add up).
All money is in exact paise (Decimal).

Tally's signs in the reply: a credit is +, a debit is -. Liabilities are therefore + and assets are -;
on screen an asset is shown as a positive amount on its own side.
The XML is flat: a BSNAME row followed by its BSAMT row. A group has BSMAINAMT (its total); a line below it
has BSSUBAMT (a ledger, or a sub-group Tally shows collapsed). A nil amount is blank.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from backend.app.services import profit_loss as pl

ZERO = pl.ZERO
CENT = pl.CENT

# Tally's reserved top-level groups of the Balance Sheet, and the side each one sits on.
LIABILITY_GROUPS = {"capital account", "loans (liability)", "current liabilities", "branch / divisions", "suspense a/c"}
ASSET_GROUPS = {"fixed assets", "investments", "current assets", "misc. expenses (asset)"}
PL_NAME = "profit & loss a/c"
DIFF_NAME = "difference in opening balances"
CURRENT_ASSETS, CURRENT_LIABILITIES = "current assets", "current liabilities"


def fy_start(as_on: str) -> str:
    """First day (YYYY-MM-DD) of the Indian financial year (April to March) that contains `as_on`."""
    d = date.fromisoformat(as_on)
    return f"{d.year if d.month >= 4 else d.year - 1}-04-01"


def parse(xml_text: str) -> List[Dict[str, Any]]:
    """Tally's Balance Sheet reply -> [{'name', 'amount' (Tally sign), 'lines': [{'name','amount'}], 'known'}], in Tally's order.
    A row is a group when it is one of Tally's reserved groups, or has a group total (BSMAINAMT); otherwise it is a line of the
    group above it. A line that comes before any group is kept as a group of its own."""
    root = ET.fromstring(xml_text)
    out: List[Dict[str, Any]] = []
    name: Optional[str] = None
    for el in list(root):
        if el.tag == "BSNAME":
            name = pl._name(el)
        elif el.tag == "BSAMT" and name:
            main, sub = pl._amt(el.findtext("BSMAINAMT")), pl._amt(el.findtext("BSSUBAMT"))
            low = name.strip().lower()
            known = low in LIABILITY_GROUPS or low in ASSET_GROUPS or low in (PL_NAME, DIFF_NAME)
            if known or main != ZERO or not out:
                out.append({"name": name, "amount": main if main != ZERO else sub, "lines": [], "known": known})
            else:
                out[-1]["lines"].append({"name": name, "amount": sub if sub != ZERO else main})
            name = None
    return out


def _side(g: Dict[str, Any]) -> str:
    """'L' or 'A': the side a group is shown on. Profit goes with the liabilities and a loss with the assets
    (as Tally prints them); a difference in opening balances goes to the side that is short."""
    low = g["name"].strip().lower()
    if low in LIABILITY_GROUPS:
        return "L"
    if low in ASSET_GROUPS:
        return "A"
    return "L" if g["amount"] > ZERO else "A"


def _row(key: str, label: str, amount: Decimal, level: int, zero: bool, tone: Optional[str] = None) -> Dict[str, Any]:
    r: Dict[str, Any] = {"key": key, "label": label, "amount": amount, "level": level, "drill": None, "zero": zero}
    if tone:
        r["tone"] = tone
    return r


def build(company: str, as_on: str, fy_from: str, bs_xml: str, pl_xml: str = "", groups: Optional[List[Tuple[str, str]]] = None,
          books_from: str = "", pending: int = 0) -> Dict[str, Any]:
    warnings: List[str] = []
    parsed = parse(bs_xml)
    blocks: Dict[str, List[List[Dict[str, Any]]]] = {"L": [], "A": []}    # per side: one block of rows per group, in Tally's order
    pl_blocks: Dict[str, List[Dict[str, Any]]] = {}                       # the Profit & Loss A/c block, printed last on its side
    liab_total = asset_total = ZERO
    current_assets = current_liabilities = ZERO
    bs_profit: Optional[Decimal] = None                           # the 'Profit & Loss A/c' line, profit +, loss -
    bad_groups: List[str] = []
    group_list: List[Dict[str, Any]] = []
    tree = {n.strip().lower() for n, _p in (groups or []) if n}

    for i, g in enumerate(parsed):
        low = g["name"].strip().lower()
        side = _side(g)
        sign = Decimal(1) if side == "L" else Decimal(-1)
        disp = g["amount"] * sign                                 # the amount as printed on its own side
        tone: Optional[str] = None
        label = g["name"]
        if low == PL_NAME:
            bs_profit = g["amount"]
            disp = abs(g["amount"])                               # profit on the left, a loss on the right: printed positive
            tone = "good" if g["amount"] >= ZERO else "bad"
        elif low == DIFF_NAME:
            disp, label, tone = abs(g["amount"]), "Difference in Opening Balances", "bad"
            warnings.append("Tally shows a 'Difference in opening balances': the opening balances of the ledgers do not agree. Correct it in Tally.")
        elif not g["known"]:
            warnings.append(f"'{g['name']}' is not one of Tally's standard Balance Sheet groups; it is shown on the {'Liabilities' if side == 'L' else 'Assets'} side.")
        lines = [{"name": ln["name"], "amount": ln["amount"] * sign, "is_group": ln["name"].strip().lower() in tree} for ln in g["lines"]]
        lines_sum = sum((ln["amount"] for ln in lines), ZERO)
        if lines and abs(lines_sum - disp) > CENT:
            bad_groups.append(f"{g['name']}: Tally's total {disp} but its lines add up to {lines_sum}")
        is_zero = disp == ZERO and not any(ln["amount"] != ZERO for ln in lines)
        block = [_row(f"{side}{i}", label, disp, 0, is_zero, tone)]
        for j, ln in enumerate(lines):
            block.append({**_row(f"{side}{i}-{j}", ln["name"], ln["amount"], 1, ln["amount"] == ZERO), "is_group": ln["is_group"]})
        if low == PL_NAME:
            pl_blocks[side] = block
        else:
            blocks[side].append(block)
        if side == "A":
            asset_total += disp
        else:
            liab_total += disp
        if low == CURRENT_ASSETS:
            current_assets = disp
        elif low == CURRENT_LIABILITIES:
            current_liabilities = disp
        group_list.append({"name": g["name"], "side": side, "amount": disp, "lines": lines})

    for side, block in pl_blocks.items():
        blocks[side].append(block)
    liab_rows = [r for b in blocks["L"] for r in b]
    asset_rows = [r for b in blocks["A"] for r in b]

    # ---- the three checks ----------------------------------------------------------------------------------
    checks: List[Dict[str, Any]] = []
    diff = liab_total - asset_total
    sides_ok = abs(diff) <= CENT
    checks.append({"key": "sides", "label": "Both sides equal", "ok": sides_ok,
                   "detail": f"Liabilities {liab_total} = Assets {asset_total}" if sides_ok else f"Liabilities {liab_total} vs Assets {asset_total}: difference {abs(diff)}"})
    if not sides_ok:
        warnings.append(f"Liabilities and Assets differ by {abs(diff)}. Compare with Tally's Balance Sheet before relying on this.")

    profit_ok: Optional[bool] = None
    profit_detail = "Not checked: Tally's Balance Sheet gave no Profit & Loss A/c line."
    if bs_profit is not None:
        if books_from and books_from < fy_from:
            profit_detail = "Not checked: the books began in an earlier year, so the line also holds earlier years' profit."
        elif pl_xml:
            try:
                rep = pl.build(company, max(fy_from, books_from or fy_from), as_on, pl_xml, groups or [], "", books_from or "")
                our_net = rep["profit_loss"]["net"]
                profit_ok = abs(our_net - bs_profit) <= CENT
                profit_detail = (f"Balance Sheet line {bs_profit} = Profit & Loss screen {our_net}" if profit_ok
                                 else f"Balance Sheet line {bs_profit} vs Profit & Loss screen {our_net}")
                if not profit_ok:
                    warnings.append(f"The nett profit in the Balance Sheet ({bs_profit}) differs from the Profit & Loss ({our_net}). Compare with Tally.")
            except Exception:  # noqa: BLE001 - a P&L reply that cannot be read leaves the check open, never guessed
                profit_detail = "Not checked: the Profit & Loss reply could not be read."
        else:
            profit_detail = "Not checked: no Profit & Loss reply to compare with."
    checks.append({"key": "profit", "label": "Nett profit agrees with Profit & Loss", "ok": profit_ok, "detail": profit_detail})
    checks.append({"key": "groups", "label": "Every group = its lines added up", "ok": not bad_groups,
                   "detail": "All group totals equal the sum of their lines" if not bad_groups else "; ".join(bad_groups)})
    warnings += [f"{b}." for b in bad_groups]

    return {
        "company": company, "as_on": as_on, "fy_from": fy_from,
        "groups": group_list,
        "totals": {"liabilities": liab_total, "assets": asset_total, "difference": diff},
        "cards": {"assets": asset_total, "liabilities": liab_total, "working_capital": current_assets - current_liabilities,
                  "net_profit": bs_profit if bs_profit is not None else ZERO, "has_profit": bs_profit is not None},
        "checks": checks, "warnings": warnings, "pending_count": pending,
        "layout": {"liabilities": liab_rows, "assets": asset_rows},
    }


def pick(rows: List[Dict[str, Any]], show_zero: bool = False, detailed: bool = True) -> List[Dict[str, Any]]:
    """Rows to show: nil ones only when asked for, ledger lines only in the detailed view."""
    return [r for r in rows if (detailed or r["level"] == 0) and (show_zero or not r["zero"])]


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
