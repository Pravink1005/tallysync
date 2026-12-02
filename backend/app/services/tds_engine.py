"""TDS calculation engine: one pure function that decides whether tax is deducted from a supplier bill, how much, and WHY.

No database, no Tally, no clock: everything it needs is passed in, so every rule can be unit-tested. The bill form, the
posting code and the reports only call `evaluate()`.

Money is `Decimal` throughout. Rates are percentages (2 means 2%).

How the numbers are built (B = base of this bill, P = base already paid to this PAN under this section in the tax year,
T = TDS already deducted for them, C = P + B):

  NIL                    always deducted;                    tax = rate x B
  PER_PAYMENT            deducted if B > limit;              tax = rate x B
  ANNUAL                 deducted once C > limit;            tax = rate x C - T      (catch-up)  or  rate x B  (no catch-up)
  PER_PAYMENT_OR_ANNUAL  deducted if B > single OR C > annual; as ANNUAL when the annual limit is what is crossed, else rate x B
  PER_MONTH              deducted if the month's base > limit; tax = rate x (month's base) or rate x B
  EXCESS_ONLY            deducted on the part of C above limit; tax = rate x (C - limit) - T

Open questions the CA must confirm (both are switches, not code): `catch_up` and the no-PAN rate stored in the master.
`ytd_base_before` must count only bills that were Deducted or Below threshold; exempt / not-applicable bills do not count.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

# outcomes
DEDUCTED, BELOW_THRESHOLD, EXEMPT, NOT_APPLICABLE = "DEDUCTED", "BELOW_THRESHOLD", "EXEMPT", "NOT_APPLICABLE"
# what the user chose on the bill form
MODE_DEDUCT, MODE_EXEMPT, MODE_NOT_APPLICABLE = "DEDUCT", "EXEMPT", "NOT_APPLICABLE"

# The PDF says "Rs. 50 lakh or more" for these: the limit itself is included.
INCLUSIVE_LIMITS = {("393(1)", "Sl. 3(i)")}

PAISE = Decimal("0.01")
RUPEE = Decimal("1")
MIN_REASON = 3


class TdsInputError(ValueError):
    """The facts given to the engine are unusable (bad amount, missing reason...). The message is for the user."""


# ----------------------------------------------------------------------------- helpers

def D(value: Any, what: str = "amount") -> Decimal:
    """Decimal from int / float / str without binary-float noise."""
    if value is None or value == "":
        return Decimal(0)
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise TdsInputError(f"{what} is not a number.") from None
    if not d.is_finite():
        raise TdsInputError(f"{what} is not a number.")
    return d


def tax_year(d: date) -> str:
    """Indian tax year of a date: 2026-04-01 .. 2027-03-31 is '2026-27'."""
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def money(v: Any) -> str:
    """'Rs. 1,00,000' (Indian digit grouping); paise only when there are some."""
    d = Decimal(v).quantize(PAISE)
    sign = "-" if d < 0 else ""
    d = abs(d)
    whole, frac = divmod(d, 1)
    s = str(int(whole))
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    paise = f".{int(frac * 100):02d}" if frac else ""
    return f"{sign}Rs. {s}{paise}"


def pct(rate: Decimal) -> str:
    """'2%', '0.1%', '12.5%' (no trailing zeros)."""
    return f"{rate.normalize():f}%"


def round_tds(amount: Decimal, mode: str) -> Decimal:
    return amount.quantize(RUPEE if mode == "rupee" else PAISE, rounding=ROUND_HALF_UP)


# ----------------------------------------------------------------------------- inputs

@dataclass(frozen=True)
class Rule:
    """A row of the TDS master, as the engine needs it."""
    schedule: str
    serial: str
    category: str
    rate_type: str = "FIXED"
    rate: Optional[Decimal] = None
    no_pan_rate: Optional[Decimal] = None
    threshold_type: str = "NIL"
    threshold_single: Optional[Decimal] = None
    threshold_annual: Optional[Decimal] = None
    section_id: Optional[int] = None
    company_switch: Optional[str] = None
    declaration_allowed: bool = False
    ca_verified: bool = False
    review_note: str = ""
    tally_ledger: str = ""

    @property
    def label(self) -> str:
        return f"{self.schedule} {self.serial}" if self.schedule != "EXEMPT" else self.serial

    @classmethod
    def from_row(cls, row: Dict[str, Any]) -> "Rule":
        """From `tds_master.to_dict(section)`."""
        def dec(k: str) -> Optional[Decimal]:
            return None if row.get(k) is None else D(row[k], k)
        notes = (row.get("notes") or "").lower()
        return cls(schedule=row["schedule"], serial=row["serial"], category=row["category"], rate_type=row.get("rate_type") or "FIXED",
                   rate=dec("rate"), no_pan_rate=dec("no_pan_rate"), threshold_type=row.get("threshold_type") or "NIL",
                   threshold_single=dec("threshold_single"), threshold_annual=dec("threshold_annual"), section_id=row.get("id"),
                   company_switch=row.get("company_switch"), declaration_allowed=("393(6)" in notes or "declaration" in notes),
                   ca_verified=bool(row.get("ca_verified")), review_note=row.get("review_note") or "", tally_ledger=row.get("tally_ledger") or "")


@dataclass(frozen=True)
class Certificate:
    """Lower-deduction certificate: the rate applies from valid_from to valid_to, both days included."""
    rate: Optional[Decimal]
    valid_from: Optional[date]
    valid_to: Optional[date]
    number: str = ""


@dataclass(frozen=True)
class Declaration:
    """Form 15G / 15H on file, valid up to and including valid_to."""
    form: str
    valid_to: Optional[date]


@dataclass
class TdsInput:
    bill_date: date
    gross_amount: Any                      # the whole bill, GST included
    gst_amount: Any = 0                    # GST shown separately on the invoice; TDS is on gross - GST
    mode: str = MODE_DEDUCT
    rule: Optional[Rule] = None            # required for DEDUCT
    reference: str = ""                    # EXEMPT: the exemption (e.g. '393(4) Sl. 9'); NOT_APPLICABLE: the reason
    pan_status: str = "valid"              # valid / missing / invalid
    certificate: Optional[Certificate] = None
    declaration: Optional[Declaration] = None
    ytd_base_before: Any = 0               # base paid to this PAN under this section earlier in the tax year
    ytd_tds_before: Any = 0                # TDS already deducted for it
    month_base_before: Any = 0             # base of this section in the same calendar month (rent)
    ytd_complete: bool = True              # False when the totals may be short (Tally not read, or bills entered outside TallyFlow)
    ytd_note: str = ""                     # what to tell the user when ytd_complete is False (default: Tally could not be read)
    ytd_warnings: List[str] = field(default_factory=list)   # always shown: how the totals were put together
    typed_rate: Any = None                 # for 'rates in force' sections
    rate_override: Any = None              # a different rate for this bill; needs override_reason
    override_reason: str = ""
    gross_up: bool = False                 # 393(10): the payer bears the tax
    rounding: str = "rupee"
    catch_up: bool = True
    goods_buyer: bool = False              # company switch for Sl. 8(ii)


# ----------------------------------------------------------------------------- output

@dataclass
class TdsDecision:
    outcome: str
    reason: str
    tax_year: str
    gross_amount: Decimal
    gst_amount: Decimal
    base_amount: Decimal                   # before GST (after gross-up when that is on)
    rate: Decimal                          # % actually applied (0 when no TDS)
    rate_source: str                       # master / typed / suggested / certificate / no_pan / override / none
    tds_amount: Decimal
    net_payable: Decimal                   # what the supplier is paid after TDS
    total_expense: Decimal                 # what the item ledger is debited with
    taxable_base: Decimal                  # the amount the rate was applied to
    ytd_before: Decimal
    ytd_after: Decimal
    tds_ytd_after: Decimal
    threshold_crossed: Optional[bool]
    catch_up_amount: Decimal = Decimal(0)  # part of the TDS that relates to earlier bills
    is_override: bool = False
    incomplete_check: bool = False
    warnings: List[str] = field(default_factory=list)
    snapshot: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        def f(x: Decimal) -> float:
            return float(x)
        return {
            "outcome": self.outcome, "reason": self.reason, "tax_year": self.tax_year,
            "gross_amount": f(self.gross_amount), "gst_amount": f(self.gst_amount), "base_amount": f(self.base_amount),
            "rate": f(self.rate), "rate_source": self.rate_source, "tds_amount": f(self.tds_amount),
            "net_payable": f(self.net_payable), "total_expense": f(self.total_expense), "taxable_base": f(self.taxable_base),
            "ytd_before": f(self.ytd_before), "ytd_after": f(self.ytd_after), "tds_ytd_after": f(self.tds_ytd_after),
            "threshold_crossed": self.threshold_crossed, "catch_up_amount": f(self.catch_up_amount),
            "is_override": self.is_override, "incomplete_check": self.incomplete_check,
            "warnings": list(self.warnings), "snapshot": self.snapshot,
        }


# ----------------------------------------------------------------------------- the engine

def _check_text(text: str, what: str) -> str:
    t = (text or "").strip()
    if len(t) < MIN_REASON:
        raise TdsInputError(f"Give {what}.")
    return t


def _in_window(c: Certificate, on: date) -> bool:
    return bool(c.rate is not None and c.valid_from and c.valid_to and c.valid_from <= on <= c.valid_to)


def evaluate(i: TdsInput) -> TdsDecision:
    gross, gst = D(i.gross_amount, "Bill amount").quantize(PAISE), D(i.gst_amount, "GST amount").quantize(PAISE)
    if gross <= 0:
        raise TdsInputError("The bill amount must be more than zero.")
    if gst < 0 or gst >= gross:
        raise TdsInputError("GST must be zero or more, and less than the bill amount.")
    if i.rounding not in ("rupee", "paise"):
        raise TdsInputError("Rounding must be 'rupee' or 'paise'.")
    if i.mode not in (MODE_DEDUCT, MODE_EXEMPT, MODE_NOT_APPLICABLE):
        raise TdsInputError("Choose: deduct TDS, exempt, or not applicable.")
    P, T, M = D(i.ytd_base_before, "Total paid so far"), D(i.ytd_tds_before, "TDS deducted so far"), D(i.month_base_before, "Month total")
    if P < 0 or T < 0 or M < 0:
        raise TdsInputError("Totals paid and deducted so far cannot be negative.")
    base = gross - gst
    ty = tax_year(i.bill_date)
    warnings: List[str] = []
    if not i.ytd_complete:
        warnings.append(i.ytd_note or "The totals for this PAN could not be read from Tally, so the threshold check may be incomplete. Check before relying on it.")
    if i.pan_status not in ("valid", "missing", "invalid"):
        raise TdsInputError("PAN status must be valid, missing or invalid.")
    warnings.extend(i.ytd_warnings)

    def result(outcome: str, reason: str, *, rate: Decimal = Decimal(0), source: str = "none", tds: Decimal = Decimal(0),
               taxable: Decimal = Decimal(0), crossed: Optional[bool] = None, b: Decimal = base, expense: Optional[Decimal] = None,
               net: Optional[Decimal] = None, catch: Decimal = Decimal(0), override: bool = False,
               counted: bool = True) -> TdsDecision:
        """`counted`: this bill adds to the PAN's running total (Deducted / Below threshold only)."""
        after = P + (b if counted else Decimal(0))
        return TdsDecision(
            outcome=outcome, reason=reason, tax_year=ty, gross_amount=gross, gst_amount=gst, base_amount=b, rate=rate, rate_source=source,
            tds_amount=tds, net_payable=gross - tds if net is None else net, total_expense=gross if expense is None else expense,
            taxable_base=taxable, ytd_before=P, ytd_after=after, tds_ytd_after=T + tds, threshold_crossed=crossed, catch_up_amount=catch,
            is_override=override, incomplete_check=not i.ytd_complete, warnings=warnings,
            snapshot=_snapshot(i, base, ty))

    # ---- the user says: no TDS
    if i.mode == MODE_EXEMPT:
        ref = _check_text(i.reference, "the exemption that applies (for example 393(4) Sl. 9)")
        return result(EXEMPT, f"Exempt from TDS: {ref}. No tax deducted on {money(base)}.", counted=False)
    if i.mode == MODE_NOT_APPLICABLE:
        why = _check_text(i.reference, "a reason why TDS does not apply")
        return result(NOT_APPLICABLE, f"TDS not applicable: {why}.", counted=False)

    # ---- deduct: a section is needed
    rule = i.rule
    if rule is None:
        raise TdsInputError("Choose the TDS section.")
    if rule.schedule == "EXEMPT":
        raise TdsInputError("An exemption is not a deduction section. Choose 'No TDS: exempt' instead.")
    if not rule.ca_verified:
        warnings.append("This section has not been confirmed by your CA yet.")
    if rule.review_note:
        warnings.append(f"Open question for your CA: {rule.review_note}")
    label = f"{rule.label} ({rule.category})"

    if rule.company_switch == "goods_buyer" and not i.goods_buyer:
        return result(NOT_APPLICABLE, f"{label}: this company is not marked as a buyer covered by the purchase-of-goods rule, so no TDS. "
                                      f"An administrator can change this in Settings.", counted=False)

    # ---- a valid Form 15G / 15H, where this section allows one
    decl = i.declaration
    decl_valid = bool(decl and decl.valid_to and i.bill_date <= decl.valid_to)
    if decl and decl_valid and rule.declaration_allowed:
        return result(EXEMPT, f"{label}: no TDS because Form {decl.form} is on file, valid to {decl.valid_to:%d-%m-%Y} "
                              f"(section 393(6)). No tax deducted on {money(base)}.", counted=False)
    if decl and decl_valid:
        warnings.append(f"Form {decl.form} is on file but this section does not allow a nil-TDS declaration, so TDS is deducted.")
    elif decl:
        until = f" on {decl.valid_to:%d-%m-%Y}" if decl.valid_to else ""
        warnings.append(f"The Form {decl.form} on file {'expired' + until if decl.valid_to else 'has no valid-to date'}; it was not used.")

    # ---- the rate
    rate, source, rate_note, is_override = _pick_rate(i, rule, warnings)

    # ---- gross-up (393(10)): the payer bears the tax, so the income is increased
    eff = base
    grossed = Decimal(0)
    if i.gross_up:
        if rate >= 100:
            raise TdsInputError("Gross-up is not possible at a rate of 100% or more.")
        eff = (base / (1 - rate / 100)).quantize(PAISE, rounding=ROUND_HALF_UP)
        grossed = eff - base

    # ---- thresholds
    crossed, taxable, cumulative, why_not = _threshold(rule, i, eff, P, M, ty)

    if not crossed:
        return result(BELOW_THRESHOLD, f"{label}: no TDS. {why_not}", b=eff, crossed=False)

    raw = rate / 100 * taxable - (T if cumulative else Decimal(0))
    tds = round_tds(max(raw, Decimal(0)), i.rounding)
    # Catch-up = the part of this TDS that belongs to EARLIER payments that had not been taxed yet:
    # what is deducted now, less what this bill alone would have attracted.
    catch = Decimal(0)
    if cumulative and rule.threshold_type != "EXCESS_ONLY":
        catch = max(tds - round_tds(rate / 100 * eff, i.rounding), Decimal(0))

    net = gross - tds if not i.gross_up else gross           # with gross-up the supplier gets the full amount
    expense = gross if not i.gross_up else gross + tds       # and the company bears the tax as extra cost
    parts = [f"{label}: TDS {pct(rate)} on {money(taxable)}" + (f", less TDS already deducted {money(T)}" if cumulative and T else "")
             + f" = {money(tds)}."]
    parts.append(_crossed_sentence(rule, eff, P, M, ty))
    if catch:
        _single, annual = _limits(rule)
        if annual is not None and P > annual:       # the limit was already crossed before this bill: that tax was missed, not crossed now
            parts.append(f"The {money(P)} paid earlier to this PAN was already above the yearly limit of {money(annual)}, but no TDS is "
                         f"recorded on it here (for example bills entered directly in Tally), so tax is deducted on it now "
                         f"({money(catch)} of this TDS).")
        else:
            parts.append(f"The yearly limit is crossed by this bill, so tax is also deducted on the {money(P)} paid earlier "
                         f"({money(catch)} of this TDS).")
    if i.gross_up:
        parts.append(f"Tax borne by the payer (393(10)): the base {money(base)} is grossed up to {money(eff)}; the supplier receives the full {money(gross)}.")
    if rate_note:
        parts.append(rate_note)
    if tds == 0:
        parts.append("The TDS works out to nil.")
    return result(DEDUCTED, " ".join(parts), rate=rate, source=source, tds=tds, taxable=taxable, crossed=True, b=eff, net=net,
                  expense=expense, catch=catch, override=is_override)


def _pick_rate(i: TdsInput, rule: Rule, warnings: List[str]):
    """(rate %, source, sentence for the reason, is_override)."""
    if i.rate_override is not None and i.rate_override != "":
        r = D(i.rate_override, "Override rate")
        if r < 0 or r > 100:
            raise TdsInputError("The override rate must be from 0 to 100.")
        why = _check_text(i.override_reason, "a reason for changing the rate")
        if i.pan_status != "valid":
            warnings.append("The PAN is missing or invalid, but the rate was overridden.")
        return r, "override", f"Rate changed by the user to {pct(r)}: {why}.", True

    if rule.rate_type == "IN_FORCE":
        if i.typed_rate not in (None, ""):
            normal, src = D(i.typed_rate, "Rate"), "typed"
        elif rule.rate is not None:
            normal, src = rule.rate, "suggested"
            warnings.append(f"'Rates in force' section: {pct(rule.rate)} is only a suggestion. Type the rate that applies.")
        else:
            raise TdsInputError("This section uses 'rates in force'. Type the rate that applies.")
    else:
        if rule.rate is None:
            raise TdsInputError("This section has no rate in the master. Ask an administrator to set it.")
        normal, src = rule.rate, "master"
    if normal < 0 or normal > 100:
        raise TdsInputError("The rate must be from 0 to 100.")

    cert = i.certificate
    cert_ok = bool(cert and _in_window(cert, i.bill_date))
    if i.pan_status != "valid":
        higher = max(normal, rule.no_pan_rate if rule.no_pan_rate is not None else normal)
        state = "missing" if i.pan_status == "missing" else "invalid"
        if cert:
            warnings.append("A lower-deduction certificate is on file but the PAN is missing or invalid, so it was not used.")
        warnings.append(f"The supplier's PAN is {state}: TDS is deducted at the higher rate. Get a valid PAN.")
        return higher, "no_pan", f"The supplier's PAN is {state}, so the higher rate {pct(higher)} applies (normal rate {pct(normal)}).", False
    if cert and cert_ok:
        if cert.rate >= normal:
            warnings.append("The certificate's rate is not lower than the normal rate. Check the certificate.")
        no = f" no. {cert.number}" if cert.number else ""
        return cert.rate, "certificate", f"Lower-deduction certificate{no} applies: {pct(cert.rate)} instead of {pct(normal)}.", False
    if cert and cert.valid_from and cert.valid_to:
        when = "has not started" if i.bill_date < cert.valid_from else "has expired"
        warnings.append(f"The lower-deduction certificate {when} (valid {cert.valid_from:%d-%m-%Y} to {cert.valid_to:%d-%m-%Y}); the normal rate was used.")
    return normal, src, "", False


def _limits(rule: Rule):
    return rule.threshold_single, rule.threshold_annual


def _over(value: Decimal, limit: Decimal, inclusive: bool) -> bool:
    return value >= limit if inclusive else value > limit


def _threshold(rule: Rule, i: TdsInput, B: Decimal, P: Decimal, M: Decimal, ty: str):
    """(crossed, taxable base, cumulative?, sentence used when not crossed)."""
    t = rule.threshold_type
    single, annual = _limits(rule)
    inc = (rule.schedule, rule.serial) in INCLUSIVE_LIMITS
    C = P + B
    if t == "NIL":
        return True, B, False, ""
    if t == "PER_PAYMENT":
        if single is None:
            raise TdsInputError("This section has no payment limit in the master.")
        ok = _over(B, single, inc)
        return ok, B, False, (f"This bill's base {money(B)} is below the limit of {money(single)} for one payment." if inc
                              else f"This bill's base {money(B)} is not more than the limit of {money(single)} for one payment.")
    if t == "ANNUAL":
        if annual is None:
            raise TdsInputError("This section has no yearly limit in the master.")
        ok = _over(C, annual, inc)
        cum = ok and i.catch_up
        return ok, (C if cum else B), cum, (
            f"Paid to this PAN in {ty}: {money(P)} before this bill + {money(B)} = {money(C)}, which is not more than the yearly limit of {money(annual)}.")
    if t == "PER_PAYMENT_OR_ANNUAL":
        if single is None or annual is None:
            raise TdsInputError("This section needs both a payment limit and a yearly limit in the master.")
        one, year = _over(B, single, inc), _over(C, annual, inc)
        cum = year and i.catch_up
        return (one or year), (C if cum else B), cum, (
            f"This bill's base {money(B)} is not more than {money(single)}, and the total paid to this PAN in {ty} "
            f"({money(P)} + {money(B)} = {money(C)}) is not more than {money(annual)}.")
    if t == "PER_MONTH":
        if single is None:
            raise TdsInputError("This section has no monthly limit in the master.")
        month = M + B
        ok = _over(month, single, inc)
        within = ok and M > 0 and M <= single     # this bill is the one that takes the month over the limit
        return ok, (month if within else B), False, f"The rent for the month ({money(M)} + {money(B)} = {money(month)}) is not more than {money(single)}."
    if t == "EXCESS_ONLY":
        if annual is None:
            raise TdsInputError("This section has no limit in the master.")
        ok = _over(C, annual, inc)
        return ok, (C - annual if ok else Decimal(0)), True, (
            f"Paid to this PAN in {ty}: {money(P)} + {money(B)} = {money(C)}, which has not gone above {money(annual)}; tax applies only to the part above it.")
    raise TdsInputError(f"Unknown threshold type {t}.")


def _crossed_sentence(rule: Rule, B: Decimal, P: Decimal, M: Decimal, ty: str) -> str:
    t = rule.threshold_type
    single, annual = _limits(rule)
    C = P + B
    if t == "NIL":
        return "This section has no threshold, so tax is deducted on every payment."
    if t == "PER_PAYMENT":
        return f"This bill's base {money(B)} is more than the limit of {money(single)} for one payment."
    if t == "ANNUAL":
        return f"Paid to this PAN in {ty}: {money(P)} before this bill, {money(C)} after it, which is more than the yearly limit of {money(annual)}."
    if t == "PER_PAYMENT_OR_ANNUAL":
        bits = []
        if B > single:
            bits.append(f"this bill's base {money(B)} is more than {money(single)} for one payment")
        if C > annual:
            bits.append(f"the total paid to this PAN in {ty} is now {money(C)}, more than {money(annual)}")
        return f"Threshold crossed: {' and '.join(bits)}. Paid to this PAN before this bill: {money(P)}."
    if t == "PER_MONTH":
        return f"The rent for the month ({money(M)} before + {money(B)} = {money(M + B)}) is more than {money(single)}."
    if t == "EXCESS_ONLY":
        return (f"Paid to this PAN in {ty}: {money(P)} before this bill, {money(C)} after it. Tax applies only to the part above "
                f"{money(annual)}, which is {money(C - annual)} so far.")
    return ""


def _snapshot(i: TdsInput, base: Decimal, ty: str) -> Dict[str, Any]:
    r = i.rule
    return {
        "tax_year": ty, "mode": i.mode, "bill_date": i.bill_date.isoformat(), "base_amount": str(base),
        "section": None if r is None else {
            "id": r.section_id, "schedule": r.schedule, "serial": r.serial, "category": r.category, "rate_type": r.rate_type,
            "rate": None if r.rate is None else str(r.rate), "no_pan_rate": None if r.no_pan_rate is None else str(r.no_pan_rate),
            "threshold_type": r.threshold_type, "threshold_single": None if r.threshold_single is None else str(r.threshold_single),
            "threshold_annual": None if r.threshold_annual is None else str(r.threshold_annual), "ca_verified": r.ca_verified,
            "tally_ledger": r.tally_ledger},
        "settings": {"rounding": i.rounding, "catch_up": i.catch_up, "goods_buyer": i.goods_buyer, "gross_up": i.gross_up},
        "pan_status": i.pan_status,
        "ytd": {"base_before": str(D(i.ytd_base_before)), "tds_before": str(D(i.ytd_tds_before)), "month_base_before": str(D(i.month_base_before)),
                "complete": i.ytd_complete},
    }
