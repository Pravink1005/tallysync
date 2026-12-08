"""Matching bank statement lines with the entries in Tally (plan section 4). Pure functions: no Tally, no database.

line  = {"id", "date", "out", "in", "ref", "narration"}                      (amounts in rupees)
entry = {"master_id", "date", "direction" ('in' | 'out'), "amount", "refs", "party", "type", "number"}

Rounds, strongest first; something matched is not used again. Only rounds 1-3 match by themselves ("auto"):
  1 same UTR / cheque / reference, same direction, same amount (one candidate)
  2 one bank line = several entries with that reference (one cheque that paid several bills), amounts add up exactly
  3 same amount and direction, dates within 3 days, the only possible pair, and no other entry of that amount within 30 days
Suggestions ("suggested"; the user accepts or changes them):
  4 same amount, within 7 days, the party's name is in the narration
  5 same amount, the entry up to 30 days before the bank date (a cheque) or 3 days after: the nearest
  6 several entries of one party within 5 days that add up to the bank line
  7 a reference that is cut short in the narration (last 8+ characters equal), same amount
Two entries of the same amount are never matched automatically.
"""

from __future__ import annotations

import difflib
import itertools
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

TOKEN = re.compile(r"[A-Za-z0-9]{6,}")
SKIP_WORDS = {"NEFT", "RTGS", "IMPS", "TRANSFER", "PAYMENT", "CHARGES", "INTEREST", "CREDIT", "DEBIT", "DEPOSIT"}


def paise(x: float) -> int:
    return int(round(float(x or 0) * 100))


def norm_ref(r: Any) -> str:
    """UTR / cheque / reference without spaces and signs, capitals; a number without its leading zeros."""
    t = re.sub(r"[^A-Za-z0-9]", "", str(r or "")).upper()
    return t.lstrip("0") or t if t.isdigit() else t


def line_refs(line: Dict[str, Any]) -> Set[str]:
    """References of a bank line: its reference column and the number-like words of its narration."""
    out = set()
    if norm_ref(line.get("ref")):
        out.add(norm_ref(line.get("ref")))
    for tok in TOKEN.findall(line.get("narration") or ""):
        t = norm_ref(tok)
        if any(c.isdigit() for c in t) and t not in SKIP_WORDS and len(t) >= 6:
            out.add(t)
    return out


def reference_of(line: Dict[str, Any]) -> str:
    """The UTR / cheque number of a bank line: its reference column, else the first long word with a digit in the narration
    (UPI/646923479007/NAME/... gives 646923479007; NEFT/NAME/TMBLH26096619095 gives TMBLH26096619095). A NEFT / UPI line whose
    reference column holds only a short number (TMB writes its cheque-style serial 2394459 there) gives the UTR in the narration."""
    ref = str(line.get("ref") or "").strip()
    nar = line.get("narration") or ""
    tok = next((t for t in re.findall(r"[A-Za-z0-9]{8,}", nar) if any(c.isdigit() for c in t)), "")
    electronic = bool(re.search(r"(^|[^A-Z])UPI([^A-Z]|$)|NEFT|RTGS|IMPS", nar.upper()))
    if ref and not (electronic and tok and ref.isdigit() and len(ref) < 8):
        return ref
    return tok


def mode_of(line: Dict[str, Any]) -> str:
    """How the money came / went, as the receipt and payment screens name it: UPI, Net Banking (NEFT) or Bank Cheque."""
    n = (line.get("narration") or "").upper()
    if re.search(r"(^|[^A-Z])UPI([^A-Z]|$)", n):
        return "UPI"
    if re.search(r"NEFT|RTGS|IMPS|MBANK|ECS|NACH", n):
        return "Net Banking (NEFT)"
    ref = str(line.get("ref") or "").strip()
    return "Bank Cheque" if ref.isdigit() and 4 <= len(ref) <= 8 else "Net Banking (NEFT)"


def entry_refs(e: Dict[str, Any]) -> Set[str]:
    return {norm_ref(r) for r in e.get("refs") or [] if len(norm_ref(r)) >= 4}


def direction(line: Dict[str, Any]) -> str:
    return "out" if float(line.get("out") or 0) > 0 else "in"


def amount(line: Dict[str, Any]) -> int:
    return paise(line.get("out") or line.get("in"))


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


GENERIC_WORDS = {"traders", "private", "limited", "enterprises", "stores", "company", "industries", "agencies", "agency", "sons", "and"}
WEAK_WORDS = {"kumar", "devi", "singh", "kaur", "raja", "begum", "mohammed", "mohamed", "muhammad", "mohd"}   # too common to name a person alone


def _party_words(party: str) -> List[str]:
    return [w.upper() for w in re.findall(r"[A-Za-z]{4,}", party or "") if w.lower() not in GENERIC_WORDS]


def _word_tokens(narration: str) -> Set[str]:
    return set(re.findall(r"[A-Za-z]{3,}", (narration or "").upper()))


def _whole_word(w: str, toks: Set[str]) -> bool:
    """The word is a whole word of the narration (or glued to a business word: SELVAMSTORES), never a piece of a longer name."""
    gens = [g.upper() for g in GENERIC_WORDS]
    return w in toks or any(t == w + g or t == g + w for t in toks for g in gens)


def _enough(words: List[str], hits: List[str], min_len: int) -> bool:
    """Every word of a one-word name; for a longer name two of its words, or one distinctive word (not Kumar / Devi...)."""
    if not hits:
        return False
    if len(words) == 1:
        return True
    return len(hits) >= 2 or any(h.lower() not in WEAK_WORDS and len(h) >= min_len for h in hits)


def _name_in(party: str, narration: str) -> bool:
    """The party's name is in the narration: whole words, not pieces of other words (PRIYA is not in PRIYADHARSHINI, KUMAR is not in
    SIVAKUMAR). A name of several words needs two of them, or one long distinctive word (Kumar / Devi / Singh alone never count)."""
    words = _party_words(party)
    toks = _word_tokens(narration)
    return _enough(words, [w for w in words if _whole_word(w, toks)], 7)


def name_like(party: str, narration: str) -> bool:
    """The name is nearly in the narration (a spelling slip: JOYPHINE in Tally, 'Ms JOPHINE' in the bank line). Only a suggestion.
    A one-word name must be very close (0.9); a longer one needs two near words, or one long distinctive word."""
    words = _party_words(party)
    toks = _word_tokens(narration)
    cut = 0.9 if len(words) == 1 else 0.82
    hits = []
    for w in words:
        if _whole_word(w, toks):
            hits.append(w)
        elif any(t[0] == w[0] and abs(len(t) - len(w)) <= 1 and difflib.SequenceMatcher(None, w, t).ratio() >= cut for t in toks if len(t) >= 4):
            hits.append(w)
    return _enough(words, hits, 8)


def match(lines: List[Dict[str, Any]], entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{"line_ids": [...], "master_ids": [...], "how": ..., "state": "auto" | "suggested", "others": n}] for the given
    (still unmatched) lines and entries."""
    out: List[Dict[str, Any]] = []
    free_l = {ln["id"]: ln for ln in lines}
    free_e = {e["master_id"]: e for e in entries}
    lrefs = {i: line_refs(ln) for i, ln in free_l.items()}
    erefs = {m: entry_refs(e) for m, e in free_e.items()}

    def take(lids: Iterable, mids: Iterable, how: str, state: str, others: int = 0) -> None:
        lids, mids = list(lids), list(mids)
        out.append({"line_ids": lids, "master_ids": mids, "how": how, "state": state, "others": others})
        for i in lids:
            free_l.pop(i, None)
        for m in mids:
            free_e.pop(m, None)

    def candidates(ln: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [e for e in free_e.values() if e["direction"] == direction(ln)]

    # 1. same reference and amount
    for i, ln in sorted(free_l.items(), key=lambda kv: kv[1]["date"]):
        if i not in free_l or not lrefs[i]:
            continue
        cs = [e for e in candidates(ln) if erefs[e["master_id"]] & lrefs[i] and paise(e["amount"]) == amount(ln)]
        if len(cs) == 1:
            take([i], [cs[0]["master_id"]], "reference", "auto")
        elif len(cs) > 1:
            best = min(cs, key=lambda e: abs(_days(ln["date"], e["date"])))
            take([i], [best["master_id"]], "reference", "suggested", len(cs) - 1)
    # 2. one bank line, several entries with the same reference (one cheque, several bills)
    for i, ln in sorted(free_l.items(), key=lambda kv: kv[1]["date"]):
        if i not in free_l or not lrefs[i]:
            continue
        cs = [e for e in candidates(ln) if erefs[e["master_id"]] & lrefs[i]]
        if len(cs) >= 2 and sum(paise(e["amount"]) for e in cs) == amount(ln):
            take([i], [e["master_id"] for e in cs], "reference, several entries", "auto")
    # 3. same amount, within 3 days, the only possible pair
    for i, ln in sorted(free_l.items(), key=lambda kv: kv[1]["date"]):
        if i not in free_l:
            continue
        cs = [e for e in candidates(ln) if paise(e["amount"]) == amount(ln) and abs(_days(ln["date"], e["date"])) <= 3]
        wider = [e for e in candidates(ln) if paise(e["amount"]) == amount(ln) and abs(_days(ln["date"], e["date"])) <= 30]
        if len(cs) != 1 or len(wider) != 1:
            continue
        e = cs[0]
        rivals = [x for x in free_l.values() if x["id"] != i and direction(x) == e["direction"] and amount(x) == paise(e["amount"])
                  and abs(_days(x["date"], e["date"])) <= 3]
        if not rivals:
            take([i], [e["master_id"]], "amount and date", "auto")
    # 7. a reference cut short in the narration (checked before the plain amount rule, it is stronger)
    for i, ln in sorted(free_l.items(), key=lambda kv: kv[1]["date"]):
        if i not in free_l or not lrefs[i]:
            continue
        cs = [e for e in candidates(ln) if paise(e["amount"]) == amount(ln) and any(
              len(a) >= 8 and len(b) >= 8 and (a.endswith(b[-8:]) or b.endswith(a[-8:])) for a in lrefs[i] for b in erefs[e["master_id"]])]
        if cs:
            best = min(cs, key=lambda e: abs(_days(ln["date"], e["date"])))
            take([i], [best["master_id"]], "part of the reference", "suggested", len(cs) - 1)
    # 4. same amount within 7 days and the party's name in the narration
    for i, ln in sorted(free_l.items(), key=lambda kv: kv[1]["date"]):
        if i not in free_l:
            continue
        cs = [e for e in candidates(ln) if paise(e["amount"]) == amount(ln) and abs(_days(ln["date"], e["date"])) <= 7
              and _name_in(e.get("party") or "", ln.get("narration") or "")]
        if cs:
            best = min(cs, key=lambda e: abs(_days(ln["date"], e["date"])))
            take([i], [best["master_id"]], "amount and name", "suggested", len(cs) - 1)
    # 5. same amount: entry up to 30 days before the bank date (cheque) or 3 days after
    for i, ln in sorted(free_l.items(), key=lambda kv: kv[1]["date"]):
        if i not in free_l:
            continue
        cs = [e for e in candidates(ln) if paise(e["amount"]) == amount(ln) and -3 <= _days(ln["date"], e["date"]) <= 30]
        if cs:
            best = min(cs, key=lambda e: abs(_days(ln["date"], e["date"])))
            take([i], [best["master_id"]], "amount", "suggested", len(cs) - 1)
    # 6. several entries of one party within 5 days that add up to the bank line
    for i, ln in sorted(free_l.items(), key=lambda kv: kv[1]["date"]):
        if i not in free_l:
            continue
        near = [e for e in candidates(ln) if abs(_days(ln["date"], e["date"])) <= 5 and paise(e["amount"]) < amount(ln)]
        by_party: Dict[str, List[Dict[str, Any]]] = {}
        for e in sorted(near, key=lambda e: abs(_days(ln["date"], e["date"]))):   # nearest first; at most 12 per party
            g = by_party.setdefault((e.get("party") or "").lower(), [])
            if len(g) < 12:
                g.append(e)
        found: Optional[Tuple[Dict[str, Any], ...]] = None
        for group in by_party.values():
            for k in (2, 3):
                for combo in itertools.combinations(group, k):
                    if sum(paise(e["amount"]) for e in combo) == amount(ln):
                        found = combo
                        break
                if found:
                    break
            if found:
                break
        if found:
            take([i], [e["master_id"] for e in found], "several entries add up", "suggested")
    return out


def kind_of_line(line: Dict[str, Any]) -> str:
    """What a bank line without an entry probably is (for the posting step): charges / interest / receipt / payment / tax."""
    n = (line.get("narration") or "").upper()
    if any(w in n for w in ("CHGS", "CHRGS", "CHARGE", "FEE", " GST ON", "SMS ALERT", "AMC", "MIN BAL")):   # "Chrgs for NEFT Payment" (TMB)
        return "charges"
    if any(w in n for w in ("INT.PD", "INT PD", "INTEREST", "INT CREDIT", "INT.CR")):
        return "interest"
    if any(w in n for w in ("GST PMT", "GSTN", "CBDT", "ITNS", "TDS/TCS", "OLTAS", "CPIN")):
        return "tax"
    if is_reversal(line):
        return "reversal"
    return "payment" if direction(line) == "out" else "receipt"


REVERSAL = re.compile(r"\b(REV|REVERSAL|REVERSED|RETURN|RETURNED|RTN|RET|BOUNCE|BOUNCED|DISHONOU?RED|UNPAID|INSUFF\w*|REJECT\w*|FAILED)\b")
PAIR_DAYS = 15


def is_reversal(line: Dict[str, Any]) -> bool:
    """A bank line that undoes another one: a bounced / returned cheque, a failed or reversed NEFT, a refund by the bank."""
    return bool(REVERSAL.search((line.get("narration") or "").upper()))


def pair_reversals(lines: List[Dict[str, Any]]) -> List[Tuple[Any, Any]]:
    """(original id, reversal id) for bank lines that cancel out: the opposite direction, the same amount, the reversal
    up to PAIR_DAYS after the original and saying so in its narration (RETURN, REV, BOUNCE, ...). Nearest first; each once."""
    used: Set[Any] = set()
    out = []
    for rv in sorted((x for x in lines if is_reversal(x)), key=lambda x: x["date"]):
        if rv["id"] in used:
            continue
        cs = [x for x in lines if x["id"] not in used and x["id"] != rv["id"] and direction(x) != direction(rv)
              and amount(x) == amount(rv) and 0 <= _days(rv["date"], x["date"]) <= PAIR_DAYS and not is_reversal(x)]
        if cs:
            orig = min(cs, key=lambda x: _days(rv["date"], x["date"]))
            used |= {orig["id"], rv["id"]}
            out.append((orig["id"], rv["id"]))
    return out
