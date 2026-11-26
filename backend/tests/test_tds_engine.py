"""TDS engine: every threshold type at its boundaries, catch-up, rates, certificates, declarations, exemptions,
gross-up, rounding, sequences of bills, every seeded master row, and the preview endpoint."""

from __future__ import annotations

import itertools
import json
from datetime import date
from decimal import Decimal as D

import pytest

from backend.app.models import AppSetting, TdsSection, VendorTaxProfile
from backend.app.services import tds_engine as E
from backend.app.services import tds_master, tds_seed

TODAY = date(2026, 11, 26)


# ----------------------------------------------------------------------------- builders

def rule(ttype="NIL", rate=2, single=None, annual=None, *, no_pan=20, rate_type="FIXED", schedule="393(1)", serial="Sl. X",
         verified=True, **kw) -> E.Rule:
    return E.Rule(schedule=schedule, serial=serial, category="Test section", rate_type=rate_type,
                  rate=None if rate is None else D(str(rate)), no_pan_rate=None if no_pan is None else D(str(no_pan)),
                  threshold_type=ttype, threshold_single=None if single is None else D(str(single)),
                  threshold_annual=None if annual is None else D(str(annual)), ca_verified=verified, **kw)


CONTRACTOR = rule("PER_PAYMENT_OR_ANNUAL", 2, 30000, 100000)
PROF = rule("ANNUAL", 10, annual=50000)
RENT = rule("PER_MONTH", 10, single=50000)
GOODS = rule("EXCESS_ONLY", "0.1", annual=5000000, company_switch="goods_buyer")
PROPERTY = rule("PER_PAYMENT", 1, single=5000000, schedule="393(1)", serial="Sl. 3(i)")     # the PDF says '>= Rs. 50 lakh'
PERPAY = rule("PER_PAYMENT", 1, single=5000000)                                              # an ordinary 'more than' limit
DIRECTOR = rule("NIL", 10)


def ev(rl=CONTRACTOR, gross=100000, gst=0, **kw) -> E.TdsDecision:
    kw.setdefault("bill_date", TODAY)
    return E.evaluate(E.TdsInput(gross_amount=gross, gst_amount=gst, rule=rl, **kw))


def cert(rate, a=date(2026, 4, 1), b=date(2027, 3, 31), no="LDC/1"):
    return E.Certificate(rate=D(str(rate)), valid_from=a, valid_to=b, number=no)


# ----------------------------------------------------------------------------- helpers

@pytest.mark.parametrize("d,ty", [
    (date(2026, 4, 1), "2026-27"), (date(2027, 3, 31), "2026-27"), (date(2027, 4, 1), "2027-28"),
    (date(2026, 3, 31), "2025-26"), (date(2026, 1, 1), "2025-26"), (date(2026, 12, 31), "2026-27"),
    (date(2099, 4, 1), "2099-00"),
])
def test_tax_year(d, ty):
    assert E.tax_year(d) == ty


@pytest.mark.parametrize("v,text", [
    (0, "Rs. 0"), (5, "Rs. 5"), (999, "Rs. 999"), (1000, "Rs. 1,000"), (99999, "Rs. 99,999"), (100000, "Rs. 1,00,000"),
    (1234567, "Rs. 12,34,567"), (10000000, "Rs. 1,00,00,000"), (1234.5, "Rs. 1,234.50"), (D("0.05"), "Rs. 0.05"),
    (-2500, "-Rs. 2,500"), (D("1000.00"), "Rs. 1,000"),
])
def test_money_uses_indian_grouping(v, text):
    assert E.money(v) == text


@pytest.mark.parametrize("r,text", [("2", "2%"), ("2.0", "2%"), ("0.10", "0.1%"), ("10", "10%"), ("12.5", "12.5%"), ("20.00", "20%"), ("0", "0%")])
def test_percent_text(r, text):
    assert E.pct(D(r)) == text


@pytest.mark.parametrize("amount,mode,out", [
    ("0.5", "rupee", "1"), ("0.49", "rupee", "0"), ("2.5", "rupee", "3"), ("1999.5", "rupee", "2000"), ("1999.49", "rupee", "1999"),
    ("0.005", "paise", "0.01"), ("0.004", "paise", "0.00"), ("12.345", "paise", "12.35"), ("12.344", "paise", "12.34"),
])
def test_rounding_is_half_up(amount, mode, out):
    assert E.round_tds(D(amount), mode) == D(out)


def test_decimal_conversion_avoids_float_noise():
    assert E.D(0.1) + E.D(0.2) == D("0.3")
    assert E.D(None) == 0 and E.D("") == 0
    for bad in ("abc", float("nan"), float("inf")):
        with pytest.raises(E.TdsInputError):
            E.D(bad)


# ----------------------------------------------------------------------------- input validation

@pytest.mark.parametrize("kw,msg", [
    ({"gross": 0}, "more than zero"), ({"gross": -5}, "more than zero"),
    ({"gross": 1000, "gst": 1000}, "GST"), ({"gross": 1000, "gst": 2000}, "GST"), ({"gst": -1}, "GST"),
    ({"ytd_base_before": -1}, "negative"), ({"ytd_tds_before": -1}, "negative"), ({"month_base_before": -1}, "negative"),
    ({"rounding": "crore"}, "Rounding"), ({"mode": "MAYBE"}, "Choose"), ({"pan_status": "weird"}, "PAN status"),
    ({"gross": "abc"}, "not a number"), ({"rate_override": 101, "override_reason": "x" * 5}, "0 to 100"),
    ({"rate_override": -1, "override_reason": "x" * 5}, "0 to 100"),
])
def test_bad_input_is_refused_with_a_message(kw, msg):
    with pytest.raises(E.TdsInputError, match=msg):
        ev(**kw)


def test_a_section_is_required_and_an_exemption_is_not_a_section():
    with pytest.raises(E.TdsInputError, match="Choose the TDS section"):
        E.evaluate(E.TdsInput(bill_date=TODAY, gross_amount=1000))
    ex = rule("NIL", 0, schedule="EXEMPT", serial="393(4) Sl. 9")
    with pytest.raises(E.TdsInputError, match="exemption is not a deduction"):
        ev(ex)


@pytest.mark.parametrize("rl,msg", [
    (rule("PER_PAYMENT", 2, single=None), "payment limit"), (rule("ANNUAL", 2, annual=None), "yearly limit"),
    (rule("PER_PAYMENT_OR_ANNUAL", 2, 30000, None), "both"), (rule("PER_MONTH", 2, single=None), "monthly limit"),
    (rule("EXCESS_ONLY", 2, annual=None), "limit in the master"), (rule("DAILY", 2), "Unknown threshold"),
    (rule("NIL", None), "no rate"),
])
def test_an_incomplete_master_row_is_reported_not_guessed(rl, msg):
    with pytest.raises(E.TdsInputError, match=msg):
        ev(rl)


# ----------------------------------------------------------------------------- PER_PAYMENT

@pytest.mark.parametrize("rl,base,outcome,tds", [
    (PERPAY, "5000000.00", E.BELOW_THRESHOLD, 0),                  # exactly at the limit: not MORE than it
    (PERPAY, "5000000.01", E.DEDUCTED, 50000),
    (PERPAY, "4999999.99", E.BELOW_THRESHOLD, 0),
    (PROPERTY, "5000000.00", E.DEDUCTED, 50000),                   # Sl. 3(i): the limit itself is included
    (PROPERTY, "4999999.99", E.BELOW_THRESHOLD, 0),
    (PROPERTY, "7500000", E.DEDUCTED, 75000),
])
def test_per_payment_boundaries(rl, base, outcome, tds):
    d = ev(rl, base)
    assert (d.outcome, d.tds_amount) == (outcome, tds)
    assert d.threshold_crossed is (outcome == E.DEDUCTED)


def test_per_payment_ignores_earlier_payments():
    assert ev(PERPAY, 1000, ytd_base_before=10_000_000).outcome == E.BELOW_THRESHOLD


# ----------------------------------------------------------------------------- ANNUAL (10% over Rs. 50,000)

@pytest.mark.parametrize("p,b,outcome,tds,tds_no_catch", [
    (0, "50000.00", E.BELOW_THRESHOLD, 0, 0),                      # C = limit: not more than it
    (0, "50000.01", E.DEDUCTED, 5000, 5000),                       # 5000.001 rounds to 5000
    (30000, "20000.00", E.BELOW_THRESHOLD, 0, 0),
    (30000, "20001", E.DEDUCTED, 5000, 2000),                      # catch-up: 10% of 50,001 = 5000.1; without: 10% of 20,001
    (45000, "10000", E.DEDUCTED, 5500, 1000),                      # earlier 45,000 now taxed too
    (0, "100000", E.DEDUCTED, 10000, 10000),
])
def test_annual_boundaries_with_and_without_catch_up(p, b, outcome, tds, tds_no_catch):
    d = ev(PROF, b, ytd_base_before=p)
    assert (d.outcome, d.tds_amount) == (outcome, tds)
    d2 = ev(PROF, b, ytd_base_before=p, catch_up=False)
    assert (d2.outcome, d2.tds_amount) == (outcome, tds_no_catch)


def test_annual_subtracts_tds_already_deducted():
    # 1,10,000 paid before and Rs. 11,000 already deducted: this bill of 10,000 adds exactly 1,000
    d = ev(PROF, 10000, ytd_base_before=110000, ytd_tds_before=11000)
    assert d.tds_amount == 1000 and d.taxable_base == 120000 and d.catch_up_amount == 0
    assert d.tds_ytd_after == 12000


def test_catch_up_never_goes_negative():
    d = ev(PROF, 10000, ytd_base_before=110000, ytd_tds_before=99999)
    assert d.outcome == E.DEDUCTED and d.tds_amount == 0 and "nil" in d.reason


# ----------------------------------------------------------------------------- PER_PAYMENT_OR_ANNUAL (the plan's examples A-E)

def test_example_a_first_bill_with_gst():
    d = ev(CONTRACTOR, 118000, 18000)
    assert d.outcome == E.DEDUCTED and d.base_amount == 100000 and d.tds_amount == 2000
    assert d.net_payable == D("116000") and d.total_expense == 118000 and d.ytd_after == 100000 and d.rate == 2


def test_example_b_small_bills_stay_below_both_limits():
    d = ev(CONTRACTOR, 20000, ytd_base_before=45000)
    assert d.outcome == E.BELOW_THRESHOLD and d.tds_amount == 0 and d.rate == 0
    assert d.ytd_before == 45000 and d.ytd_after == 65000                     # it still counts toward the year
    assert "Rs. 65,000" in d.reason and "Rs. 1,00,000" in d.reason and "Rs. 30,000" in d.reason


def test_example_c_annual_limit_crossed_with_catch_up():
    d = ev(CONTRACTOR, 50000, ytd_base_before=65000)
    assert d.tds_amount == 2300 and d.catch_up_amount == 1300 and d.taxable_base == 115000
    assert "also deducted on the Rs. 65,000 paid earlier" in d.reason and "Rs. 1,300" in d.reason
    quiet = ev(CONTRACTOR, 50000, ytd_base_before=100000, ytd_tds_before=2000)          # limit crossed earlier: nothing left to catch up
    assert quiet.catch_up_amount == 0 and "paid earlier" not in quiet.reason
    d2 = ev(CONTRACTOR, 50000, ytd_base_before=65000, catch_up=False)
    assert d2.tds_amount == 1000 and d2.catch_up_amount == 0


@pytest.mark.parametrize("p,b,outcome,tds", [
    (0, "30000", E.BELOW_THRESHOLD, 0),                            # exactly the single limit
    (0, "30000.01", E.DEDUCTED, 600),                              # only the single limit is crossed: tax on this bill alone
    (0, "30001", E.DEDUCTED, 600),
    (70000, "30000", E.BELOW_THRESHOLD, 0),                        # C = 1,00,000 exactly
    (70000, "30001", E.DEDUCTED, 2000),                            # annual crossed too: 2% of 1,00,001 = 2000.02
    (95000, "5001", E.DEDUCTED, 2000),                             # only the year limit is crossed
    (95000, "5000", E.BELOW_THRESHOLD, 0),
])
def test_contractor_single_or_annual_boundaries(p, b, outcome, tds):
    d = ev(CONTRACTOR, b, ytd_base_before=p)
    assert (d.outcome, d.tds_amount) == (outcome, tds)


def test_contractor_later_small_bill_after_a_single_limit_hit_is_judged_on_its_own():
    # 40,000 was taxed on its own (T = 800). A 20,000 bill afterwards: not > 30,000 and year total 60,000 is not > 1,00,000.
    d = ev(CONTRACTOR, 20000, ytd_base_before=40000, ytd_tds_before=800)
    assert d.outcome == E.BELOW_THRESHOLD


def test_contractor_year_limit_after_a_single_limit_hit_counts_the_tax_already_deducted():
    d = ev(CONTRACTOR, 20000, ytd_base_before=90000, ytd_tds_before=1800)          # C = 1,10,000
    assert d.outcome == E.DEDUCTED and d.tds_amount == 400                         # 2% of 1,10,000 = 2200 - 1800


# ----------------------------------------------------------------------------- PER_MONTH (rent 10% over Rs. 50,000 a month)

@pytest.mark.parametrize("m,b,outcome,tds", [
    (0, "50000", E.BELOW_THRESHOLD, 0),
    (0, "50001", E.DEDUCTED, 5000),
    (30000, "20000", E.BELOW_THRESHOLD, 0),
    (30000, "20001", E.DEDUCTED, 5000),                            # this bill takes the month over: tax on the month's 50,001
    (60000, "10000", E.DEDUCTED, 1000),                            # already over: tax on this bill only
    (50000, "1", E.DEDUCTED, 5000),                                # Re. 1 takes the month to 50,001: tax on the whole month
    (70000, "1", E.DEDUCTED, 0),                                   # month already over: 10% of Re. 1 = 0.10 -> nil after rounding
])
def test_rent_is_judged_month_by_month(m, b, outcome, tds):
    d = ev(RENT, b, month_base_before=m)
    assert (d.outcome, d.tds_amount) == (outcome, tds)


def test_rent_ignores_the_year_total():
    assert ev(RENT, 40000, ytd_base_before=900000, month_base_before=0).outcome == E.BELOW_THRESHOLD


# ----------------------------------------------------------------------------- EXCESS_ONLY (goods 0.1% above Rs. 50 lakh)

@pytest.mark.parametrize("p,b,outcome,tds,taxable", [
    (4800000, "600000", E.DEDUCTED, 400, 400000),                  # example D
    (0, "5000000", E.BELOW_THRESHOLD, 0, 0),
    (0, "5000001", E.DEDUCTED, 0, 1),                              # Re. 1 above the limit: 0.1% = 0.001 -> nil
    (0, "6000000", E.DEDUCTED, 1000, 1000000),
    (4000000, "1000000", E.BELOW_THRESHOLD, 0, 0),
])
def test_goods_tax_only_on_the_part_above_the_limit(p, b, outcome, tds, taxable):
    d = ev(GOODS, b, ytd_base_before=p, goods_buyer=True)
    assert (d.outcome, d.tds_amount, d.taxable_base) == (outcome, tds, taxable)


def test_goods_second_bill_deducts_only_the_new_excess():
    # 60,00,000 paid before with 1,000 deducted (excess 10,00,000); a further 10,00,000 makes the excess 20,00,000, so 1,000 more
    d = ev(GOODS, 1000000, ytd_base_before=6000000, ytd_tds_before=1000, goods_buyer=True)
    assert d.tds_amount == 1000 and d.taxable_base == 2000000 and d.tds_ytd_after == 2000


def test_goods_not_applicable_unless_the_company_is_a_covered_buyer():
    d = ev(GOODS, 9000000)
    assert d.outcome == E.NOT_APPLICABLE and d.tds_amount == 0 and "not marked as a buyer" in d.reason
    assert d.ytd_after == d.ytd_before                                              # not counted toward the total
    assert ev(GOODS, 9000000, goods_buyer=True).outcome == E.DEDUCTED


# ----------------------------------------------------------------------------- NIL (director fees)

@pytest.mark.parametrize("gross", [1, "0.01", 999, 100000])
def test_nil_threshold_always_deducts(gross):
    d = ev(DIRECTOR, gross, rounding="paise")
    assert d.outcome == E.DEDUCTED and d.threshold_crossed is True
    assert d.tds_amount == (D(str(gross)) / 10).quantize(D("0.01"), rounding="ROUND_HALF_UP")
    assert "no threshold" in d.reason


def test_nil_ignores_the_year_total_and_does_not_catch_up():
    assert ev(DIRECTOR, 10000, ytd_base_before=500000, ytd_tds_before=0).tds_amount == 1000


# ----------------------------------------------------------------------------- GST and net payable

def test_tds_is_on_the_value_before_gst():
    d = ev(PROF, 236000, 36000)
    assert d.base_amount == 200000 and d.tds_amount == 20000 and d.net_payable == 216000 and d.gst_amount == 36000


def test_net_payable_is_gross_minus_tds_and_expense_is_gross():
    d = ev(CONTRACTOR, 59000, 9000)
    assert (d.net_payable, d.total_expense) == (59000 - d.tds_amount, 59000)


def test_below_threshold_pays_everything():
    d = ev(PROF, 10000)
    assert d.net_payable == 10000 and d.total_expense == 10000


# ----------------------------------------------------------------------------- rates

def test_fixed_rate_comes_from_the_master():
    d = ev(rule("NIL", "0.1"), 100000)
    assert (d.rate, d.rate_source, d.tds_amount) == (D("0.1"), "master", 100)


def test_rates_in_force_use_the_typed_rate():
    rl = rule("NIL", 10, rate_type="IN_FORCE")
    d = ev(rl, 100000, typed_rate=7.5)
    assert d.rate == D("7.5") and d.rate_source == "typed" and d.tds_amount == 7500
    assert not [w for w in d.warnings if "suggestion" in w]


def test_rates_in_force_fall_back_to_the_suggestion_with_a_warning():
    d = ev(rule("NIL", 10, rate_type="IN_FORCE"), 100000)
    assert d.rate == 10 and d.rate_source == "suggested" and any("only a suggestion" in w for w in d.warnings)


def test_rates_in_force_with_no_rate_at_all_must_be_typed():
    with pytest.raises(E.TdsInputError, match="Type the rate"):
        ev(rule("NIL", None, rate_type="IN_FORCE"), 1000)
    assert ev(rule("NIL", None, rate_type="IN_FORCE"), 1000, typed_rate=5).tds_amount == 50
    with pytest.raises(E.TdsInputError, match="0 to 100"):
        ev(rule("NIL", None, rate_type="IN_FORCE"), 1000, typed_rate=150)


def test_override_needs_a_reason_and_is_flagged():
    with pytest.raises(E.TdsInputError, match="reason for changing the rate"):
        ev(CONTRACTOR, rate_override=5)
    with pytest.raises(E.TdsInputError, match="reason"):
        ev(CONTRACTOR, rate_override=5, override_reason="  ")
    d = ev(CONTRACTOR, rate_override=5, override_reason="agreed with CA")
    assert d.is_override and d.rate == 5 and d.rate_source == "override" and d.tds_amount == 5000
    assert "agreed with CA" in d.reason


def test_an_override_of_zero_is_allowed_and_wins_over_certificate_and_missing_pan():
    d = ev(CONTRACTOR, rate_override=0, override_reason="court order", pan_status="missing", certificate=cert(1))
    assert d.rate == 0 and d.outcome == E.DEDUCTED and d.tds_amount == 0 and d.is_override
    assert any("overridden" in w for w in d.warnings)


@pytest.mark.parametrize("status", ["missing", "invalid"])
def test_no_pan_uses_the_higher_rate(status):
    d = ev(PROF, 80000, pan_status=status)
    assert d.rate == 20 and d.rate_source == "no_pan" and d.tds_amount == 16000        # example E
    assert status in d.reason and "higher rate" in d.reason and any("PAN" in w for w in d.warnings)


def test_no_pan_rate_is_never_lower_than_the_normal_rate():
    assert ev(rule("NIL", 25, no_pan=20), 1000, pan_status="missing").rate == 25
    assert ev(rule("NIL", 25, no_pan=None), 1000, pan_status="missing").rate == 25
    assert ev(rule("NIL", 5, no_pan=30), 1000, pan_status="missing").rate == 30


def test_no_pan_with_a_typed_rate_in_force_uses_the_higher_of_the_two():
    assert ev(rule("NIL", 10, no_pan=20, rate_type="IN_FORCE"), 1000, pan_status="missing", typed_rate=30).rate == 30


@pytest.mark.parametrize("on,used", [
    (date(2026, 4, 1), True), (date(2027, 3, 31), True), (date(2026, 11, 26), True),        # both ends are included
    (date(2026, 3, 31), False), (date(2027, 4, 1), False),
])
def test_certificate_window_is_inclusive(on, used):
    d = ev(PROF, 100000, certificate=cert(1), bill_date=on)
    assert (d.rate_source == "certificate") is used
    assert d.rate == (1 if used else 10)
    if used:
        assert "LDC/1" in d.reason and "1%" in d.reason and "10%" in d.reason
    else:
        assert any("certificate" in w for w in d.warnings)


def test_certificate_is_ignored_without_a_valid_pan_and_a_warning_says_so():
    d = ev(PROF, 100000, certificate=cert(1), pan_status="missing")
    assert d.rate == 20 and any("lower-deduction certificate" in w for w in d.warnings)


def test_certificate_rate_not_lower_than_normal_is_flagged():
    d = ev(PROF, 100000, certificate=cert(12))
    assert d.rate == 12 and any("not lower" in w for w in d.warnings)


def test_a_certificate_with_no_dates_is_not_used():
    d = ev(PROF, 100000, certificate=E.Certificate(rate=D(1), valid_from=None, valid_to=None))
    assert d.rate == 10 and d.rate_source == "master"


def test_zero_percent_certificate_gives_a_deduction_of_nil_and_says_so():
    d = ev(PROF, 100000, certificate=cert(0))
    assert d.outcome == E.DEDUCTED and d.tds_amount == 0 and d.rate == 0 and "nil" in d.reason


# ----------------------------------------------------------------------------- declarations (Form 15G / 15H)

DECL_OK = rule("ANNUAL", 10, annual=50000, declaration_allowed=True)


def test_valid_declaration_makes_the_bill_exempt_and_it_is_not_counted():
    d = ev(DECL_OK, 90000, declaration=E.Declaration("15G", date(2027, 3, 31)), ytd_base_before=10000)
    assert d.outcome == E.EXEMPT and d.tds_amount == 0 and d.net_payable == 90000
    assert d.ytd_before == d.ytd_after == 10000 and "15G" in d.reason and "393(6)" in d.reason


def test_declaration_is_valid_on_its_last_day_only():
    on = date(2027, 3, 31)
    assert ev(DECL_OK, 90000, declaration=E.Declaration("15H", on), bill_date=on).outcome == E.EXEMPT
    d = ev(DECL_OK, 90000, declaration=E.Declaration("15H", date(2027, 3, 30)), bill_date=on)
    assert d.outcome == E.DEDUCTED and any("expired on 30-03-2027" in w for w in d.warnings)


def test_declaration_without_a_valid_to_date_is_not_used():
    d = ev(DECL_OK, 90000, declaration=E.Declaration("15G", None))
    assert d.outcome == E.DEDUCTED and any("no valid-to date" in w for w in d.warnings)


def test_declaration_on_a_section_that_does_not_allow_one_is_ignored_with_a_warning():
    d = ev(PROF, 90000, declaration=E.Declaration("15G", date(2027, 3, 31)))
    assert d.outcome == E.DEDUCTED and any("does not allow" in w for w in d.warnings)


# ----------------------------------------------------------------------------- the user says: exempt / not applicable

def test_exempt_needs_the_exemption_named():
    for ref in ("", "  ", "ab"):
        with pytest.raises(E.TdsInputError, match="exemption"):
            ev(None, mode=E.MODE_EXEMPT, reference=ref)
    d = ev(None, 75000, mode=E.MODE_EXEMPT, reference="393(4) Sl. 9: personal purposes", ytd_base_before=1000)
    assert d.outcome == E.EXEMPT and d.tds_amount == 0 and d.rate == 0 and d.net_payable == 75000
    assert "393(4) Sl. 9" in d.reason and d.ytd_after == 1000 and d.threshold_crossed is None


def test_not_applicable_needs_a_reason():
    with pytest.raises(E.TdsInputError, match="reason why TDS does not apply"):
        ev(None, mode=E.MODE_NOT_APPLICABLE, reference="")
    d = ev(None, 5000, mode=E.MODE_NOT_APPLICABLE, reference="reimbursement of actual expenses")
    assert d.outcome == E.NOT_APPLICABLE and "reimbursement" in d.reason and d.tds_amount == 0


def test_exempt_and_not_applicable_do_not_need_a_section_but_still_know_the_base():
    d = ev(None, 11800, 1800, mode=E.MODE_EXEMPT, reference="393(5): Government")
    assert d.base_amount == 10000 and d.gst_amount == 1800


# ----------------------------------------------------------------------------- gross-up (393(10))

def test_gross_up_when_the_payer_bears_the_tax():
    d = ev(rule("NIL", 10), 90000, gross_up=True)
    assert d.base_amount == 100000 and d.tds_amount == 10000
    assert d.net_payable == 90000 and d.total_expense == 100000                    # supplier gets the agreed amount; the company pays the tax
    assert "393(10)" in d.reason and "Rs. 1,00,000" in d.reason


def test_gross_up_with_gst_grosses_up_only_the_base():
    d = ev(rule("NIL", 2), 118000, 18000, gross_up=True)
    assert d.base_amount == (D(100000) / D("0.98")).quantize(D("0.01"), rounding="ROUND_HALF_UP")
    assert d.net_payable == 118000 and d.total_expense == 118000 + d.tds_amount


def test_gross_up_is_judged_against_the_threshold_on_the_grossed_up_amount():
    # 49,500 grossed up at 10% is 55,000: over the 50,000 year limit although 49,500 is not
    assert ev(PROF, 49500, gross_up=True).outcome == E.DEDUCTED
    assert ev(PROF, 49500).outcome == E.BELOW_THRESHOLD


def test_gross_up_at_a_hundred_percent_is_refused():
    with pytest.raises(E.TdsInputError, match="Gross-up"):
        ev(rule("NIL", 100), 1000, gross_up=True)


# ----------------------------------------------------------------------------- rounding setting

def test_rounding_setting_changes_only_the_tds():
    r, p = ev(rule("NIL", "2.5"), 1001, rounding="rupee"), ev(rule("NIL", "2.5"), 1001, rounding="paise")
    assert r.tds_amount == 25 and p.tds_amount == D("25.03") and r.net_payable == 1001 - 25 and p.net_payable == D("1001") - D("25.03")


# ----------------------------------------------------------------------------- warnings for the CA and the user

def test_unconfirmed_sections_and_open_questions_are_warned_about():
    d = ev(rule("NIL", 10, verified=False, review_note="PDF says OR and AND"), 1000)
    assert any("not been confirmed" in w for w in d.warnings) and any("PDF says OR and AND" in w for w in d.warnings)
    assert not ev(rule("NIL", 10, verified=True), 1000).warnings


def test_incomplete_totals_are_flagged():
    d = ev(CONTRACTOR, 50000, ytd_complete=False)
    assert d.incomplete_check and any("could not be read from Tally" in w for w in d.warnings)
    assert not ev(CONTRACTOR, 50000).incomplete_check


# ----------------------------------------------------------------------------- reasons read well

def test_reason_for_a_deduction_names_the_section_rate_base_and_totals():
    d = ev(PROF, 80000, ytd_base_before=30000)
    for piece in ("Test section", "393(1) Sl. X", "10%", "Rs. 1,10,000", "Rs. 30,000", "2026-27", "Rs. 50,000"):
        assert piece in d.reason, piece


def test_reason_for_below_threshold_shows_the_sum():
    d = ev(PROF, 20000, ytd_base_before=25000)
    assert d.outcome == E.BELOW_THRESHOLD and "Rs. 25,000 before this bill + Rs. 20,000 = Rs. 45,000" in d.reason and "not more than" in d.reason


# ----------------------------------------------------------------------------- snapshot and JSON

def test_snapshot_records_the_rule_and_settings_used():
    d = ev(CONTRACTOR, 118000, 18000, ytd_base_before=500, rounding="paise", catch_up=False)
    s = d.snapshot
    assert s["tax_year"] == "2026-27" and s["base_amount"] == "100000.00" and s["mode"] == "DEDUCT"
    assert s["section"]["rate"] == "2" and s["section"]["threshold_type"] == "PER_PAYMENT_OR_ANNUAL" and s["section"]["threshold_annual"] == "100000"
    assert s["settings"] == {"rounding": "paise", "catch_up": False, "goods_buyer": False, "gross_up": False}
    assert s["ytd"]["base_before"] == "500" and s["ytd"]["complete"] is True
    json.dumps(s)                                                                    # storable as JSON


def test_decision_to_dict_is_plain_json():
    out = ev(CONTRACTOR, 118000, 18000).to_dict()
    assert json.loads(json.dumps(out)) == out
    assert out["tds_amount"] == 2000.0 and out["net_payable"] == 116000.0 and out["outcome"] == "DEDUCTED"
    assert isinstance(out["warnings"], list) and "snapshot" in out


# ----------------------------------------------------------------------------- sequences of bills (the running totals the register will keep)

def run(rl, bills, **kw):
    """Feed bills one after another like the register will; returns (total tds, total counted base, decisions)."""
    p = t = D(0)
    out = []
    for b in bills:
        d = ev(rl, b, ytd_base_before=p, ytd_tds_before=t, rounding="paise", **kw)
        out.append(d)
        if d.outcome in (E.DEDUCTED, E.BELOW_THRESHOLD):
            p += d.base_amount
        t += d.tds_amount
    return t, p, out


def test_sequence_with_catch_up_ends_at_exactly_rate_times_total():
    t, p, ds = run(CONTRACTOR, [20000, 25000, 20000, 50000, 10000])
    assert [d.outcome for d in ds] == [E.BELOW_THRESHOLD] * 3 + [E.DEDUCTED] * 2
    assert [d.tds_amount for d in ds] == [0, 0, 0, 2300, 200]
    assert t == D("0.02") * p == 2500


def test_sequence_without_catch_up_taxes_only_each_deducted_bill():
    t, _, ds = run(CONTRACTOR, [20000, 25000, 20000, 50000, 10000], catch_up=False)
    assert [d.tds_amount for d in ds] == [0, 0, 0, 1000, 200] and t == 1200


def test_sequence_of_goods_purchases_ends_at_rate_times_the_excess():
    t, p, _ = run(GOODS, [2000000, 2500000, 1000000, 1500000, 3000000], goods_buyer=True)       # total 1,00,00,000
    assert p == 10000000 and t == D("0.001") * (p - 5000000) == 5000


def test_sequence_of_monthly_rent_taxes_every_month_on_its_own():
    t, _, ds = run(RENT, [60000, 60000, 60000], month_base_before=0)
    assert [d.tds_amount for d in ds] == [6000] * 3 and t == 18000


def test_sequence_of_professional_fees_ends_at_rate_times_total():
    t, p, _ = run(PROF, [20000, 20000, 20000, 5000, 5000])
    assert t == D("0.1") * p == 7000


# ----------------------------------------------------------------------------- invariants over a grid of cases

GRID = list(itertools.product(
    [CONTRACTOR, PROF, RENT, GOODS, PERPAY, PROPERTY, DIRECTOR],
    [0, 1000, 49999, 50000, 99999, 100000, 4999999, 5000000, 7000000],            # earlier payments
    [1, 29999, 30000, 30001, 50000, 50001, 100000, 5000000, 5000001],             # this bill's base
    [True, False], ["rupee", "paise"], ["valid", "missing"],
))


@pytest.mark.parametrize("rl", [CONTRACTOR, PROF, RENT, GOODS, PERPAY, PROPERTY, DIRECTOR], ids=lambda r: r.threshold_type + ":" + r.serial)
def test_invariants_hold_for_every_combination(rl):
    n = 0
    for _, p, b, catch, rounding, pan in (g for g in GRID if g[0] is rl):
        d = ev(rl, b, ytd_base_before=p, ytd_tds_before=0, month_base_before=p % 60000, catch_up=catch, rounding=rounding,
               pan_status=pan, goods_buyer=True)
        n += 1
        assert d.tds_amount >= 0
        assert d.tds_amount == E.round_tds(d.tds_amount, rounding)                  # already rounded, never over-precise
        assert d.net_payable == d.gross_amount - d.tds_amount and d.total_expense == d.gross_amount
        assert d.tds_ytd_after == d.tds_amount and d.ytd_before == p and d.ytd_after == p + d.base_amount
        if d.outcome == E.BELOW_THRESHOLD:
            assert d.tds_amount == 0 and d.rate == 0 and d.threshold_crossed is False and d.taxable_base == 0
        else:
            assert d.outcome == E.DEDUCTED and d.threshold_crossed is True and d.rate > 0
            maxrate = d.rate / 100
            cap = maxrate * (D(p) + d.base_amount)
            assert d.tds_amount <= E.round_tds(cap, rounding) + (D("0.01") if rounding == "paise" else 1)   # never more than rate x everything
            assert d.catch_up_amount <= d.tds_amount
        assert d.reason and d.snapshot["tax_year"] == "2026-27"
        if pan == "missing":
            assert d.rate_source in ("no_pan", "none")
    assert n == len(GRID) // 7


def test_a_missing_pan_never_lowers_the_tax():
    for b in (50001, 120000, 800000):
        good, bad = ev(PROF, b), ev(PROF, b, pan_status="missing")
        assert bad.tds_amount >= good.tds_amount


def test_more_paid_earlier_never_lowers_the_tax_on_the_same_bill_with_catch_up():
    last = -1
    for p in (0, 10000, 40000, 49999, 50000, 60000, 200000):
        d = ev(PROF, 20000, ytd_base_before=p, ytd_tds_before=0)
        assert d.tds_amount >= last
        last = d.tds_amount


def test_a_bigger_bill_never_pays_less_tax():
    for rl in (CONTRACTOR, PROF, RENT, PERPAY, DIRECTOR):
        last = D(-1)
        for b in (1000, 20000, 29999, 30001, 50001, 99999, 100001, 3000000, 6000000):
            t = ev(rl, b, ytd_base_before=10000).tds_amount
            assert t >= last, (rl.threshold_type, b)
            last = t


# ----------------------------------------------------------------------------- every row of the seeded master

def _rows():
    return [r for r in tds_seed.rows() if r["schedule"] != "EXEMPT"]


@pytest.mark.parametrize("row", _rows(), ids=lambda r: f"{r['schedule']} {r['serial']}")
def test_every_seeded_section_can_be_evaluated(row):
    rl = E.Rule.from_row(row)
    big = ev(rl, 300_000_000, ytd_base_before=0, typed_rate=5, goods_buyer=True, pan_status="valid", month_base_before=0)
    assert big.outcome in (E.DEDUCTED, E.NOT_APPLICABLE)
    if big.outcome == E.DEDUCTED:
        assert big.tds_amount > 0 and big.reason
    tiny = ev(rl, 1, typed_rate=5, goods_buyer=True)
    if row["threshold_type"] != "NIL":
        assert tiny.outcome == E.BELOW_THRESHOLD
    # unconfirmed by the CA until someone ticks it
    assert any("not been confirmed" in w for w in tiny.warnings)
    # the master and the engine agree on the threshold sentence being derivable
    assert tds_seed.describe_threshold(row["threshold_type"], row["threshold_single"], row["threshold_annual"])


def test_declarations_are_allowed_exactly_where_the_pdf_mentions_them():
    allowed = {r["serial"] for r in _rows() if E.Rule.from_row(r).declaration_allowed}
    assert allowed == {"Sl. 1(i)", "Sl. 2(ii)(b)", "Sl. 4(i)", "Sl. 5(i)", "Sl. 8(i)"}


def test_the_pdfs_property_limit_is_inclusive_and_its_rate_matches():
    row = next(r for r in _rows() if r["schedule"] == "393(1)" and r["serial"] == "Sl. 3(i)")
    rl = E.Rule.from_row(row)
    assert ev(rl, 5000000).tds_amount == 50000 and ev(rl, 4999999).outcome == E.BELOW_THRESHOLD


def test_seeded_contractor_rows_follow_the_plans_examples():
    by = {r["serial"]: E.Rule.from_row(r) for r in _rows() if r["serial"] in ("Sl. 6(i)(a)", "Sl. 6(i)(b)")}
    assert ev(by["Sl. 6(i)(b)"], 118000, 18000).tds_amount == 2000           # 2% of 1,00,000
    assert ev(by["Sl. 6(i)(a)"], 118000, 18000).tds_amount == 1000           # 1% for Individual / HUF
    d = ev(by["Sl. 6(i)(b)"], 50000, ytd_base_before=65000)
    assert d.tds_amount == 2300 and any("OR and AND" in w or "single" in w for w in d.warnings)


def test_from_row_reads_the_masters_api_shape():
    row = {"id": 9, "schedule": "393(1)", "serial": "Sl. 6(iii)(b)", "category": "Professional", "rate_type": "FIXED", "rate": 10.0, "no_pan_rate": 20.0,
           "threshold_type": "ANNUAL", "threshold_single": None, "threshold_annual": 50000.0, "notes": "", "review_note": "", "ca_verified": True,
           "tally_ledger": "TDS Payable - 393(1) Sl. 6(iii)(b)", "company_switch": None}
    rl = E.Rule.from_row(row)
    assert rl.section_id == 9 and rl.rate == 10 and rl.threshold_annual == 50000 and rl.ca_verified and rl.label == "393(1) Sl. 6(iii)(b)"
    assert ev(rl, 60000).tds_amount == 6000


# ----------------------------------------------------------------------------- the preview endpoint

CO = "QA_Company_A"


@pytest.fixture
def tds_on(TestingSessionLocal):
    from backend.app.models import User
    with TestingSessionLocal() as db:
        tds_master.seed_missing(db)
        db.query(VendorTaxProfile).delete()
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.query(TdsSection).filter((TdsSection.is_custom == 1) | TdsSection.updated_by.isnot(None)).delete(synchronize_session=False)
        db.commit()
        tds_master.seed_missing(db)
        tds_master.save_settings(db, CO, {"enabled": True}, db.query(User).filter(User.username == "superadmin").first())
    yield
    with TestingSessionLocal() as db:
        db.query(VendorTaxProfile).delete()
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.query(TdsSection).filter((TdsSection.is_custom == 1) | TdsSection.updated_by.isnot(None)).delete(synchronize_session=False)
        db.commit()


def section_id(client, headers, serial, schedule="393(1)"):
    secs = client.get("/api/tds/sections?include_hidden=true", headers=headers).json()["sections"]
    return next(s["id"] for s in secs if s["serial"] == serial and s["schedule"] == schedule)


def preview(client, headers, **kw):
    body = {"company": CO, "supplier": "Blue Star", "bill_date": "2026-11-26", "gross_amount": 118000, "gst_amount": 18000,
            "ytd_base_before": 0, "ytd_tds_before": 0, **kw}
    return client.post("/api/tds/preview", json=body, headers=headers)


def test_preview_deducts_using_the_suppliers_pan_and_the_master(client, tds_on, superadmin_headers):
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "pan": "AAACB1234C"}, headers=superadmin_headers)
    sid = section_id(client, superadmin_headers, "Sl. 6(i)(b)")
    r = preview(client, superadmin_headers, section_id=sid)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["outcome"] == "DEDUCTED" and d["tds_amount"] == 2000 and d["net_payable"] == 116000 and d["base_amount"] == 100000
    assert d["pan"] == "AAACB1234C" and d["pan_status"] == "valid" and d["rate_source"] == "master" and "Contractor (Company" in d["section"]
    assert d["incomplete_check"] is False and d["snapshot"]["section"]["serial"] == "Sl. 6(i)(b)"
    assert any("not been confirmed" in w for w in d["warnings"])                           # nothing is CA verified yet


def test_preview_without_a_pan_uses_the_higher_rate(client, tds_on, superadmin_headers):
    sid = section_id(client, superadmin_headers, "Sl. 6(iii)(b)")
    d = preview(client, superadmin_headers, section_id=sid, gross_amount=80000, gst_amount=0).json()
    assert d["pan_status"] == "missing" and d["rate"] == 20 and d["tds_amount"] == 16000 and d["rate_source"] == "no_pan"


def test_preview_uses_the_suppliers_certificate_and_declaration(client, tds_on, superadmin_headers):
    sid = section_id(client, superadmin_headers, "Sl. 6(iii)(b)")
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "pan": "AAACB1234C", "cert_rate": 1, "cert_no": "LDC/9",
                                          "cert_from": "2026-04-01", "cert_to": "2027-03-31"}, headers=superadmin_headers)
    d = preview(client, superadmin_headers, section_id=sid, gross_amount=100000, gst_amount=0).json()
    assert d["rate_source"] == "certificate" and d["tds_amount"] == 1000 and "LDC/9" in d["reason"]
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Rent Landlord", "pan": "ABCPE1234F", "declaration_type": "15G",
                                          "declaration_valid_to": "2027-03-31"}, headers=superadmin_headers)
    rent = section_id(client, superadmin_headers, "Sl. 2(ii)(b)")
    d = preview(client, superadmin_headers, supplier="Rent Landlord", section_id=rent, gross_amount=80000, gst_amount=0).json()
    assert d["outcome"] == "EXEMPT" and "15G" in d["reason"]


def test_preview_exempt_and_not_applicable_modes(client, tds_on, superadmin_headers):
    ex = section_id(client, superadmin_headers, "393(4) Sl. 9", "EXEMPT")
    d = preview(client, superadmin_headers, mode="EXEMPT", section_id=ex).json()
    assert d["outcome"] == "EXEMPT" and "393(4) Sl. 9" in d["reason"] and d["tds_amount"] == 0
    d = preview(client, superadmin_headers, mode="NOT_APPLICABLE", reference="refund of a deposit").json()
    assert d["outcome"] == "NOT_APPLICABLE" and "refund of a deposit" in d["reason"]
    assert preview(client, superadmin_headers, mode="NOT_APPLICABLE", reference="").status_code == 422
    assert preview(client, superadmin_headers, mode="EXEMPT").status_code == 422                         # which exemption?
    ded = section_id(client, superadmin_headers, "Sl. 6(i)(b)")
    assert preview(client, superadmin_headers, mode="EXEMPT", section_id=ded).status_code == 422          # not an exemption row
    assert preview(client, superadmin_headers, mode="DEDUCT", section_id=ex).status_code == 422           # an exemption is not a section


def test_preview_refuses_bad_requests_with_a_clear_message(client, tds_on, superadmin_headers):
    assert preview(client, superadmin_headers).json()["detail"] == "Choose the TDS section."
    assert preview(client, superadmin_headers, section_id=999999).status_code == 404
    sid = section_id(client, superadmin_headers, "Sl. 6(i)(b)")
    assert preview(client, superadmin_headers, section_id=sid, gross_amount=0).status_code == 422
    assert preview(client, superadmin_headers, section_id=sid, gross_amount=1000, gst_amount=1000).status_code == 422
    assert preview(client, superadmin_headers, section_id=sid, rate_override=5).status_code == 422           # reason missing
    assert preview(client, superadmin_headers, section_id=sid, rate_override=5, override_reason="agreed").json()["is_override"] is True
    client.put(f"/api/tds/sections/{sid}", json={"active": False}, headers=superadmin_headers)
    assert preview(client, superadmin_headers, section_id=sid).status_code == 422
    client.put(f"/api/tds/sections/{sid}", json={"active": True}, headers=superadmin_headers)


def test_preview_is_refused_while_tds_is_off(client, tds_on, superadmin_headers):
    client.put("/api/tds/settings", json={"company": CO, "enabled": False}, headers=superadmin_headers)
    sid = section_id(client, superadmin_headers, "Sl. 6(i)(b)")
    r = preview(client, superadmin_headers, section_id=sid)
    assert r.status_code == 409 and "switched off" in r.json()["detail"]


def test_preview_flags_unknown_year_totals(client, tds_on, superadmin_headers):
    sid = section_id(client, superadmin_headers, "Sl. 6(i)(b)")
    body = {"company": CO, "supplier": "Blue Star", "bill_date": "2026-11-26", "gross_amount": 50000, "section_id": sid}
    d = client.post("/api/tds/preview", json=body, headers=superadmin_headers).json()
    assert d["incomplete_check"] is True and any("only bills entered through TallyFlow" in w for w in d["warnings"])


def test_preview_honours_the_company_settings(client, tds_on, superadmin_headers):
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "pan": "AAACB1234C"}, headers=superadmin_headers)
    sid = section_id(client, superadmin_headers, "Sl. 6(i)(b)")
    kw = dict(section_id=sid, gross_amount=50000, gst_amount=0, ytd_base_before=65000)
    assert preview(client, superadmin_headers, **kw).json()["tds_amount"] == 2300                       # catch-up is the default
    client.put("/api/tds/settings", json={"company": CO, "catch_up": False}, headers=superadmin_headers)
    assert preview(client, superadmin_headers, **kw).json()["tds_amount"] == 1000
    client.put("/api/tds/settings", json={"company": CO, "rounding": "paise"}, headers=superadmin_headers)
    r = preview(client, superadmin_headers, section_id=sid, gross_amount=50000.55, gst_amount=0, ytd_base_before=0).json()
    assert r["tds_amount"] == 1000.01 and r["snapshot"]["settings"]["rounding"] == "paise"
    goods = section_id(client, superadmin_headers, "Sl. 8(ii)")
    assert preview(client, superadmin_headers, section_id=goods, gross_amount=9000000, gst_amount=0).json()["outcome"] == "NOT_APPLICABLE"
    client.put("/api/tds/settings", json={"company": CO, "goods_buyer": True}, headers=superadmin_headers)
    assert preview(client, superadmin_headers, section_id=goods, gross_amount=9000000, gst_amount=0).json()["outcome"] == "DEDUCTED"


def test_preview_permissions_and_company_scope(client, tds_on, superadmin_headers, customer_a_headers, customer_b_headers, customer_demo_headers):
    sid = section_id(client, superadmin_headers, "Sl. 6(i)(b)")
    assert preview(client, customer_a_headers, section_id=sid).status_code == 200            # add_bill, own company
    assert preview(client, customer_demo_headers, section_id=sid).status_code == 403          # another company
    assert preview(client, customer_b_headers, section_id=sid).status_code == 403             # pay_bill, but another company
    assert client.post("/api/tds/preview", json={"company": CO}).status_code == 401
