"""The built-in TDS master must say what the official Section 393 text says (rates, thresholds, which rows exist).

The figures below were typed from the official PDF "Section 393, Income-tax Act 2025" (incometaxindia.gov.in, as amended by
Act 4 of 2026, w.e.f. 1-4-2026), not copied from the seed, so a wrong or drifting seed row fails here.
IN_FORCE = the PDF says "Rates in force" (the user types the rate).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from backend.app.services import tds_engine, tds_seed

M, A, PP, PPA, EXC, NIL = "PER_MONTH", "ANNUAL", "PER_PAYMENT", "PER_PAYMENT_OR_ANNUAL", "EXCESS_ONLY", "NIL"
F = "FIXED"
IF = "IN_FORCE"

# (schedule, serial): (rate type, rate %, threshold type, single limit, yearly limit)
OFFICIAL = {
    # ---- 393(1) payments to residents
    ("393(1)", "Sl. 1(i)"): (IF, None, A, None, 20000),            # insurance commission: rates in force, Rs. 20,000
    ("393(1)", "Sl. 1(ii)"): (F, 2, A, None, 20000),               # commission / brokerage: 2%, Rs. 20,000
    ("393(1)", "Sl. 2(i)"): (F, 2, M, 50000, None),                # rent, not a specified person: 2%, Rs. 50,000 a month
    ("393(1)", "Sl. 2(ii)(a)"): (F, 2, M, 50000, None),            # rent, specified person: 2% machinery / plant / equipment
    ("393(1)", "Sl. 2(ii)(b)"): (F, 10, M, 50000, None),           #                        10% land / building / furniture / fittings
    ("393(1)", "Sl. 3(i)"): (F, 1, PP, 5000000, None),             # immovable property: 1%, fifty lakh (equal or more, Note 3)
    ("393(1)", "Sl. 3(ii)"): (F, 10, NIL, None, None),             # joint development agreement: 10%, nil
    ("393(1)", "Sl. 3(iii)"): (F, 10, A, None, 500000),            # compulsory acquisition: 10%, Rs. 5,00,000
    ("393(1)", "Sl. 4(i)"): (F, 10, A, None, 10000),               # units: 10%, Rs. 10,000
    ("393(1)", "Sl. 4(ii)"): (F, 10, NIL, None, None),
    ("393(1)", "Sl. 4(iii)"): (F, 10, NIL, None, None),
    ("393(1)", "Sl. 4(iv)"): (F, 10, NIL, None, None),
    ("393(1)", "Sl. 5(i)"): (IF, None, A, None, 10000),            # interest on securities: rates in force, Rs. 10,000
    ("393(1)", "Sl. 5(ii)"): (IF, None, A, None, 50000),           # bank interest: rates in force, Rs. 50,000 (Rs. 1,00,000 senior citizen)
    ("393(1)", "Sl. 5(iii)"): (IF, None, A, None, 10000),          # other interest: rates in force, Rs. 10,000
    ("393(1)", "Sl. 6(i)(a)"): (F, 1, PPA, 30000, 100000),         # contractor, individual / HUF: 1%; Rs. 30,000 a sum, Rs. 1,00,000 in all
    ("393(1)", "Sl. 6(i)(b)"): (F, 2, PPA, 30000, 100000),         # contractor, other: 2%
    ("393(1)", "Sl. 6(ii)"): (F, 2, A, None, 5000000),             # individual / HUF paying work / professional / commission: 2%, fifty lakh
    ("393(1)", "Sl. 6(iii)(a)"): (F, 2, A, None, 50000),           # technical services, film royalty, call centre: 2%, Rs. 50,000
    ("393(1)", "Sl. 6(iii)(b)"): (F, 10, A, None, 50000),          # professional fees, other royalty, 26(2)(h): 10%, Rs. 50,000
    ("393(1)", "Sl. 6(iii)(b)/(c)"): (F, 10, NIL, None, None),     # director's remuneration: 10%, nil
    ("393(1)", "Sl. 7"): (F, 10, NIL, None, None),                 # dividend: 10%, nil
    ("393(1)", "Sl. 8(i)"): (F, 2, A, None, 100000),               # life insurance: 2% of the income, Rs. 1,00,000
    ("393(1)", "Sl. 8(ii)"): (F, 0.1, EXC, None, 5000000),         # purchase of goods: 0.1% on the part above fifty lakh
    ("393(1)", "Sl. 8(iii)"): (IF, None, NIL, None, None),         # senior citizen (bank): rates in force
    ("393(1)", "Sl. 8(iv)"): (F, 10, A, None, 20000),              # benefit / perquisite: 10%, Rs. 20,000
    ("393(1)", "Sl. 8(v)"): (F, 0.1, NIL, None, None),             # e-commerce: 0.1%, nil
    ("393(1)", "Sl. 8(vi)"): (F, 1, NIL, None, None),              # virtual digital asset: 1%, nil
    # ---- 393(2) payments to non-residents
    ("393(2)", "Sl. 1"): (F, 20, NIL, None, None),
    ("393(2)", "Sl. 2"): (F, 5, NIL, None, None),
    ("393(2)", "Sl. 3"): (F, 5, NIL, None, None),
    ("393(2)", "Sl. 4"): (IF, None, NIL, None, None),              # 4% / 9% by the date of issue of the bond
    ("393(2)", "Sl. 5"): (F, 5, NIL, None, None),
    ("393(2)", "Sl. 6"): (IF, None, NIL, None, None),              # 5% / 10% by the kind of income
    ("393(2)", "Sl. 7"): (IF, None, NIL, None, None),
    ("393(2)", "Sl. 8"): (IF, None, NIL, None, None),
    ("393(2)", "Sl. 9"): (IF, None, NIL, None, None),
    ("393(2)", "Sl. 10"): (F, 20, NIL, None, None),                # Note 2: 20% or the lower DTAA rate
    ("393(2)", "Sl. 11"): (F, 10, NIL, None, None),
    ("393(2)", "Sl. 12"): (F, 12.5, NIL, None, None),
    ("393(2)", "Sl. 13"): (F, 10, NIL, None, None),
    ("393(2)", "Sl. 14"): (F, 12.5, NIL, None, None),
    ("393(2)", "Sl. 15"): (F, 20, NIL, None, None),                # Note 2: 20% or the lower DTAA rate
    ("393(2)", "Sl. 16"): (F, 10, NIL, None, None),
    ("393(2)", "Sl. 17"): (IF, None, NIL, None, None),
    # ---- 393(3) payments to any person
    ("393(3)", "Sl. 1"): (IF, None, PP, 10000, None),              # winnings: rates in force, Rs. 10,000 a transaction
    ("393(3)", "Sl. 2"): (IF, None, NIL, None, None),              # online games: rates in force, on net winnings
    ("393(3)", "Sl. 3"): (IF, None, PP, 10000, None),              # horse race
    ("393(3)", "Sl. 4"): (F, 2, A, None, 20000),                   # lottery ticket commission: 2%, Rs. 20,000
    ("393(3)", "Sl. 5"): (F, 2, A, None, 10000000),                # cash withdrawal: 2%, Rs. 1 crore (Rs. 3 crore for a co-operative society)
    ("393(3)", "Sl. 6"): (F, 10, A, None, 2500),                   # section 80CCA: 10%, Rs. 2,500
    ("393(3)", "Sl. 7"): (F, 10, A, None, 20000),                  # partner's pay: 10%, Rs. 20,000
}
EXEMPT_ROWS = [f"393(4) Sl. {i}" for i in range(1, 20)] + ["393(5)", "393(6)-(7)", "393(8)-(9)"]       # 393(4) has 19 rows, then (5) to (9)


@pytest.fixture(scope="module")
def seed():
    return {(r["schedule"], r["serial"]): r for r in tds_seed.rows()}


def test_every_official_row_is_in_the_master_and_nothing_else_is_invented(seed):
    wanted = set(OFFICIAL) | {("EXEMPT", s) for s in EXEMPT_ROWS}
    assert set(seed) == wanted, (sorted(wanted - set(seed)), sorted(set(seed) - wanted))


@pytest.mark.parametrize("key", sorted(OFFICIAL))
def test_rate_and_threshold_match_the_official_text(seed, key):
    rate_type, rate, ttype, single, annual = OFFICIAL[key]
    r = seed[key]
    assert r["rate_type"] == rate_type, f"{key}: rate type"
    if rate_type == F:
        assert r["rate"] == pytest.approx(rate), f"{key}: rate {r['rate']} instead of {rate}"
    assert r["threshold_type"] == ttype, f"{key}: threshold type {r['threshold_type']} instead of {ttype}"
    assert (r["threshold_single"] or None) == (single or None), f"{key}: single limit"
    assert (r["threshold_annual"] or None) == (annual or None), f"{key}: yearly limit"


def test_the_exemption_rows_carry_no_rate(seed):
    for s in EXEMPT_ROWS:
        assert seed[("EXEMPT", s)]["rate"] == 0 and seed[("EXEMPT", s)]["threshold_type"] == NIL


def _rule(key, seed):
    return tds_engine.Rule.from_row({**seed[key], "id": 1})


def _tds(key, seed, amount, **kw):
    from datetime import date
    return tds_engine.evaluate(tds_engine.TdsInput(bill_date=date(2026, 12, 1), gross_amount=amount, rule=_rule(key, seed), **kw))


def test_the_limits_work_the_way_the_text_says(seed):
    # 393(1)(a): tax on the ENTIRE amount once the limit is crossed, not only on the part above it
    assert float(_tds(("393(1)", "Sl. 1(ii)"), seed, 30000).tds_amount) == 600                    # 2% of all 30,000 (limit Rs. 20,000)
    assert float(_tds(("393(1)", "Sl. 1(ii)"), seed, 20000).tds_amount) == 0                      # "exceeds": exactly the limit is not enough
    # rent: Rs. 50,000 for a month or part of a month
    assert float(_tds(("393(1)", "Sl. 2(ii)(b)"), seed, 60000).tds_amount) == 6000                # 10% land / building
    assert float(_tds(("393(1)", "Sl. 2(ii)(a)"), seed, 60000).tds_amount) == 1200                # 2% machinery
    assert float(_tds(("393(1)", "Sl. 2(ii)(a)"), seed, 50000).tds_amount) == 0
    # immovable property: Note 3, "equal to or greater than fifty lakh" deducts; Rs. 1 less does not
    assert float(_tds(("393(1)", "Sl. 3(i)"), seed, 5000000).tds_amount) == 50000
    assert float(_tds(("393(1)", "Sl. 3(i)"), seed, 4999999).tds_amount) == 0
    # purchase of goods, Note 1(b): tax only on the sum exceeding fifty lakh
    r = _tds(("393(1)", "Sl. 8(ii)"), seed, 6000000, goods_buyer=True)
    assert float(r.tds_amount) == 1000                                                             # 0.1% of the 10,00,000 above fifty lakh
    # contractors: Rs. 30,000 for a sum OR Rs. 1,00,000 in all, 1% individual, 2% others
    assert float(_tds(("393(1)", "Sl. 6(i)(a)"), seed, 40000).tds_amount) == 400
    assert float(_tds(("393(1)", "Sl. 6(i)(b)"), seed, 40000).tds_amount) == 800
    assert float(_tds(("393(1)", "Sl. 6(i)(b)"), seed, 25000).tds_amount) == 0
    assert float(_tds(("393(1)", "Sl. 6(i)(b)"), seed, 25000, ytd_base_before=80000).tds_amount) > 0   # the year's total went over Rs. 1,00,000
    # no threshold: deduct on every rupee
    assert float(_tds(("393(1)", "Sl. 7"), seed, 1000).tds_amount) == 100                          # dividend 10%
    assert float(_tds(("393(1)", "Sl. 8(vi)"), seed, 1000).tds_amount) == 10                       # virtual digital asset 1%
