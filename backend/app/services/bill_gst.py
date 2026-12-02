"""GST on a supplier bill: split into CGST + SGST (same state) or IGST (other state).

The bill amount already includes the GST. With GST lines the voucher reads:
    Dr item (amount before GST), Dr Input CGST + Input SGST (or Input IGST), Cr supplier (less TDS), Cr TDS Payable.
"""
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple


def split_paise(gst: float) -> Tuple[float, float]:
    """CGST and SGST of a GST amount, worked out in whole paise: an odd paisa goes to CGST (571.43 -> 285.72 + 285.71).
    The screens use the same rule (frontend utils/gst.ts splitGst), so a preview always shows what Tally gets."""
    p = int((Decimal(str(gst or 0)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    c = (p + 1) // 2
    return c / 100, (p - c) / 100


def lines(gst: float, kind: Optional[str]) -> List[Tuple[str, float]]:
    """[('CGST', x), ('SGST', y)] or [('IGST', gst)]; the two halves always add up to the GST exactly."""
    gst = round(float(gst or 0), 2)
    if gst <= 0:
        return []
    if kind == "inter":
        return [("IGST", gst)]
    c, s = split_paise(gst)
    return [("CGST", c), ("SGST", s)]


def kind_of(choice: Any, explicit: Optional[str] = None) -> Optional[str]:
    """The GST type: the one given with the bill, else the one saved inside the TDS choice."""
    if explicit in ("intra", "inter"):
        return explicit
    k = choice.get("gst_kind") if isinstance(choice, dict) else getattr(choice, "gst_kind", None)
    return k if k in ("intra", "inter") else None


def item_lines(lines: Any) -> Optional[List[Tuple[str, str, float]]]:
    """[(ledger, group, amount before GST), ...] for a bill of two or more lines; None for a one-line bill
    (its voucher is then exactly as before). `lines` are BillLine objects or the dicts saved with the bill."""
    if not lines or len(lines) < 2:
        return None
    get = lambda x, k, d=None: (x.get(k, d) if isinstance(x, dict) else getattr(x, k, d))  # noqa: E731
    return [(str(get(x, "item")).strip(), str(get(x, "group") or "Fixed Assets").strip(), round(float(get(x, "amount")), 2)) for x in lines]


def lines_for_record(lines: Any) -> Optional[List[Dict[str, Any]]]:
    """The lines as kept in the bill's record (so an edit can keep them)."""
    if not lines or len(lines) < 2:
        return None
    return [x if isinstance(x, dict) else x.model_dump() for x in lines]


def kwargs(gst: Optional[float], choice: Any, kind: Optional[str] = None) -> Dict[str, Any]:
    """Extra arguments for the Tally posting. Nothing when the bill has no GST, or when no GST kind was chosen
    (older entries and API callers): the voucher is then exactly as before, GST inside the item amount."""
    kind = kind_of(choice, kind)
    if kind is None:
        return {}
    ls = lines(gst or 0, kind)
    return {"gst_lines": ls} if ls else {}
