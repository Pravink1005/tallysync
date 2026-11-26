"""PAN checks for the TDS module.

A PAN is 10 characters: 3 letters, one letter for the holder type, 1 letter (initial of the surname or
name), 4 digits, 1 letter. Only the format and the holder-type letter can be checked offline; whether the
PAN really exists needs the Income Tax portal, which TallyFlow does not call.
"""

from __future__ import annotations

import re
from typing import Any, Dict

PAN_RE = re.compile(r"^[A-Z]{3}[ABCFGHJLPT][A-Z][0-9]{4}[A-Z]$")

# 4th character of the PAN
HOLDER_TYPES = {
    "P": "Individual", "C": "Company", "H": "HUF", "F": "Firm / LLP", "A": "Association of Persons",
    "B": "Body of Individuals", "G": "Government", "J": "Artificial Juridical Person",
    "L": "Local Authority", "T": "Trust (AOP)",
}

INDIVIDUAL_HUF = "INDIVIDUAL_HUF"
COMPANY_FIRM_OTHER = "COMPANY_FIRM_OTHER"
DEDUCTEE_TYPES = (INDIVIDUAL_HUF, COMPANY_FIRM_OTHER)
DEDUCTEE_LABEL = {INDIVIDUAL_HUF: "Individual / HUF", COMPANY_FIRM_OTHER: "Company / Firm / LLP / Other"}


def normalize(pan: Any) -> str:
    """Upper case, no spaces or dashes."""
    return re.sub(r"[\s\-]", "", str(pan or "")).upper()


def check(pan: Any) -> Dict[str, Any]:
    """{'pan', 'status': 'missing' | 'invalid' | 'valid', 'holder', 'deductee_type', 'message'}."""
    p = normalize(pan)
    if not p:
        return {"pan": "", "status": "missing", "holder": "", "deductee_type": None,
                "message": "No PAN. TDS is deducted at the higher rate for a payee without a PAN."}
    if len(p) != 10:
        return {"pan": p, "status": "invalid", "holder": "", "deductee_type": None,
                "message": f"A PAN has 10 characters; this has {len(p)}."}
    if not PAN_RE.match(p):
        if not re.match(r"^[A-Z]{5}[0-9]{4}[A-Z]$", p):
            msg = "A PAN looks like AAAAA9999A: 5 letters, 4 digits, 1 letter."
        else:
            msg = f"The 4th character '{p[3]}' is not a valid PAN holder type (P, C, H, F, A, B, G, J, L or T)."
        return {"pan": p, "status": "invalid", "holder": "", "deductee_type": None, "message": msg}
    holder = HOLDER_TYPES[p[3]]
    return {"pan": p, "status": "valid", "holder": holder,
            "deductee_type": INDIVIDUAL_HUF if p[3] in ("P", "H") else COMPANY_FIRM_OTHER,
            "message": f"Format is valid. 4th letter '{p[3]}': {holder}."}
