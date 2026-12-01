"""GST on a supplier bill: split into CGST + SGST (same state) or IGST (other state).

The bill amount already includes the GST. With GST lines the voucher reads:
    Dr item (amount before GST), Dr Input CGST + Input SGST (or Input IGST), Cr supplier (less TDS), Cr TDS Payable.
"""
from typing import Any, Dict, List, Optional, Tuple


def lines(gst: float, kind: Optional[str]) -> List[Tuple[str, float]]:
    """[('CGST', x), ('SGST', y)] or [('IGST', gst)]; the two halves always add up to the GST exactly."""
    gst = round(float(gst or 0), 2)
    if gst <= 0:
        return []
    if kind == "inter":
        return [("IGST", gst)]
    half = round(gst / 2, 2)
    return [("CGST", half), ("SGST", round(gst - half, 2))]


def kwargs(gst: Optional[float], choice: Any) -> Dict[str, Any]:
    """Extra arguments for the Tally posting. Nothing when the bill has no GST, or when no GST kind was chosen
    (older entries and API callers): the voucher is then exactly as before, GST inside the item amount."""
    kind = choice.get("gst_kind") if isinstance(choice, dict) else getattr(choice, "gst_kind", None)
    if kind not in ("intra", "inter"):
        return {}
    ls = lines(gst or 0, kind)
    return {"gst_lines": ls} if ls else {}
