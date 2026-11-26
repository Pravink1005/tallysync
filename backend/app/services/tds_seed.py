"""Built-in TDS master: every row of the reference PDF "Section 393, Income-tax Act 2025 (w.e.f. 01-Apr-2026)".

This is a COMPILED SUMMARY, not the Act. Every row starts as `ca_verified = 0`; a Chartered Accountant must
confirm rates, thresholds and notes before TallyFlow's TDS feature is used on real books. Administrators can edit
every value in Settings; the seeding code never overwrites an edited row.

threshold types: PER_PAYMENT, ANNUAL, PER_PAYMENT_OR_ANNUAL, PER_MONTH, EXCESS_ONLY, NIL
rate types:      FIXED, IN_FORCE (the user types the rate; `rate` is only a suggestion)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

NO_PAN_RATE_DEFAULT = 20.0   # not stated in the PDF: a placeholder the CA must confirm (see review notes)

THRESHOLD_TYPES = ("PER_PAYMENT", "ANNUAL", "PER_PAYMENT_OR_ANNUAL", "PER_MONTH", "EXCESS_ONLY", "NIL")
RATE_TYPES = ("FIXED", "IN_FORCE", "CUSTOM")
SCHEDULES = ("393(1)", "393(2)", "393(3)", "EXEMPT")

R1, R2, R3, EX = "393(1)", "393(2)", "393(3)", "EXEMPT"
ASSUMED_ANNUAL = "The PDF gives only an amount. Treated as a limit on the payee's total for the tax year; the CA should confirm whether it is per payment or per year."


def _money(v: float) -> str:
    n = int(round(v))
    s = str(n)
    if len(s) <= 3:
        return f"Rs. {s}"
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return "Rs. " + ",".join(parts + [tail])


def describe_threshold(ttype: str, single: Optional[float], annual: Optional[float]) -> str:
    """Plain-language explanation of a threshold, shown to the user and saved with each decision."""
    if ttype == "NIL":
        return "No threshold: tax is deducted on every payment."
    if ttype == "PER_PAYMENT" and single:
        return f"Tax is deducted only if one payment is more than {_money(single)}."
    if ttype == "ANNUAL" and annual:
        return f"Tax is deducted once the total paid to this PAN in the tax year is more than {_money(annual)}."
    if ttype == "PER_PAYMENT_OR_ANNUAL" and single and annual:
        return (f"Tax is deducted if one payment is more than {_money(single)} OR the total paid to this PAN "
                f"in the tax year is more than {_money(annual)}.")
    if ttype == "PER_MONTH" and single:
        return f"Tax is deducted only if the rent for a month (or part of a month) is more than {_money(single)}."
    if ttype == "EXCESS_ONLY" and annual:
        return f"Tax is deducted only on the part of the year's total that is above {_money(annual)}."
    return "Threshold to be set by the administrator."


def _row(schedule: str, serial: str, category: str, nature: str, payer: str, rate: Optional[float],
         ttype: str = "NIL", single: Optional[float] = None, annual: Optional[float] = None, *,
         rate_type: str = "FIXED", notes: str = "", review: str = "", common: bool = False,
         hidden: bool = False, switch: Optional[str] = None, no_pan: Optional[float] = NO_PAN_RATE_DEFAULT) -> Dict[str, Any]:
    return {
        "seed_key": f"{schedule}|{serial}|{category}",
        "schedule": schedule, "serial": serial, "category": category, "nature": nature, "payer_payee": payer,
        "rate_type": rate_type, "rate": rate, "no_pan_rate": no_pan,
        "threshold_type": ttype, "threshold_single": single, "threshold_annual": annual,
        "notes": notes, "review_note": review, "company_switch": switch,
        "show_common": 1 if common else 0, "hidden_default": 1 if hidden else 0,
    }


def _exempt(serial: str, category: str, condition: str) -> Dict[str, Any]:
    return _row(EX, serial, category, condition, "", 0.0, "NIL", rate_type="FIXED", no_pan=None)


def rows() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = [
        # ---------------------------------------------------------------- 393(1): payments to residents
        _row(R1, "Sl. 1(i)", "Insurance commission", "Remuneration or reward (commission or otherwise) for soliciting or procuring insurance business, including continuance, renewal or revival of policies.",
             "Any person", None, "ANNUAL", annual=20000, rate_type="IN_FORCE",
             notes="Written declaration (Form 15G/15H) allowed for a resident individual u/s 393(6) Sl. 1(b).", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 1(ii)", "Commission or brokerage (not insurance)", "Commission (other than insurance commission) or brokerage: sales commission, agent brokerage.",
             "Specified person", 2.0, "ANNUAL", annual=20000, common=True,
             notes="No deduction on BSNL/MTNL commission to PCO franchisees [393(4) Sl. 1].", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 2(i)", "Rent (payer is not a specified person)", "Any income by way of rent.",
             "Person other than a specified person", 2.0, "PER_MONTH", single=50000,
             notes="Deduct at credit or payment, whichever is earlier, for the last month of the tax year or of the tenancy."),
        _row(R1, "Sl. 2(ii)(a)", "Rent: machinery / plant / equipment", "Hire or rent of machinery, plant, crane, generator, vehicles or equipment.",
             "Specified person", 2.0, "PER_MONTH", single=50000, common=True,
             notes="Limit is combined for (a) and (b). No deduction on rent to a REIT for a directly owned real estate asset [393(4) Sl. 2]."),
        _row(R1, "Sl. 2(ii)(b)", "Rent: land / building / furniture / fittings", "Office rent, factory building rent, godown or shop rent, furniture and fittings.",
             "Specified person", 10.0, "PER_MONTH", single=50000, common=True,
             notes="Limit is combined for (a) and (b). Declaration u/s 393(6) Sl. 1(c) allowed for a resident individual."),
        _row(R1, "Sl. 3(i)", "Purchase of immovable property", "Consideration for transfer of immovable property (other than agricultural land): land, office, flat, building.",
             "Any buyer (other than compulsory acquisition under 3(iii))", 1.0, "PER_PAYMENT", single=5000000, common=True,
             notes="1% of the consideration or the stamp duty value, whichever is higher. Applies when consideration or stamp duty value is Rs. 50 lakh or more. Aggregate across all transferees to the transferor(s). If 3(ii) also applies, deduct under 3(ii) only."),
        _row(R1, "Sl. 3(ii)", "Joint development agreement", "Consideration (not in kind) under an agreement referred to in section 67(14).",
             "Any person", 10.0, "NIL", notes="Where both 3(i) and 3(ii) apply, deduct tax under 3(ii) only."),
        _row(R1, "Sl. 3(iii)", "Compulsory acquisition of immovable property", "Compensation or enhanced compensation on compulsory acquisition under law of immovable property (other than agricultural land).",
             "Any person", 10.0, "ANNUAL", annual=500000,
             notes="Amended w.e.f. 1-4-2026 [Act 4 of 2026]. Exempt if the award is exempted u/s 96 of the RFCTLARR Act, 2013 [393(4) Sl. 3].", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 4(i)", "Mutual fund / specified undertaking units", "Income on units of a Mutual Fund (Schedule VII Sl. 20 or 21), administrator of a specified undertaking, or specified company.",
             "Any person", 10.0, "ANNUAL", annual=10000,
             notes="No deduction if the income is a capital gain [393(4) Sl. 4]. Declaration u/s 393(6) allowed.", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 4(ii)", "Business trust distributed income", "Distributed income under section 223 (Schedule V Sl. 3 and 4) payable to a unitholder of a business trust.",
             "Any business trust", 10.0, "NIL", hidden=True,
             notes="No deduction for Schedule V Sl. 3.B(b) income if the SPV has not exercised the option u/s 200 [393(4) Sl. 5]. Payer is a business trust."),
        _row(R1, "Sl. 4(iii)", "Investment fund units", "Income (other than the exempt proportion under Schedule V Sl. 2) in respect of units of an investment fund u/s 224 payable to a unitholder.",
             "Any investment fund u/s 224", 10.0, "NIL", hidden=True, notes="Payer is an investment fund."),
        _row(R1, "Sl. 4(iv)", "Securitisation trust income", "Income in respect of an investment in a securitisation trust (section 221) paid to an investor.",
             "Any securitisation trust u/s 221", 10.0, "NIL", hidden=True, notes="Payer is a securitisation trust."),
        _row(R1, "Sl. 5(i)", "Interest on securities", "Any income by way of interest on securities.",
             "Any person", None, "ANNUAL", annual=10000, rate_type="IN_FORCE",
             notes="Exemptions: National Development Bonds, specified Government bonds, LIC/GIC/insurer, REIT SPV [393(4) Sl. 6]. Declaration u/s 393(6) allowed.", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 5(ii)", "Interest paid by a bank / co-operative bank / post office", "Interest other than interest on securities (time deposits and so on).",
             "Banking company, co-operative bank or post office", None, "ANNUAL", annual=50000, rate_type="IN_FORCE", hidden=True,
             notes="Limit Rs. 1,00,000 for a senior citizen, Rs. 50,000 for others. Payer is a bank, so hidden by default.", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 5(iii)", "Interest (other than bank / securities)", "Interest on unsecured business loans, inter-corporate deposits, and late-payment interest to vendors.",
             "Specified person (other than a bank, co-operative bank or post office)", 10.0, "ANNUAL", annual=10000, rate_type="IN_FORCE", common=True,
             notes="The PDF says 'rates in force (10%)'. No deduction on interest to banks, LIC/UTI, firm-to-partner interest or certain MACT compensation [393(4) Sl. 7].", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 6(i)(a)", "Contractor (Individual / HUF)", "Any sum for carrying out any work (including supply of labour) under a contract: contractors, sub-contractors, labour supply, job work, AMC.",
             "Any designated person", 1.0, "PER_PAYMENT_OR_ANNUAL", single=30000, annual=100000, common=True,
             notes="Payee is a resident Individual or HUF. If material is shown separately on the invoice it is excluded from 'work', otherwise the whole value counts. Goods-carriage contractor with up to 10 carriages and a PAN, and personal use by an Individual/HUF, are exempt [393(4) Sl. 8].",
             review="The PDF's quick table says 'single OR aggregate'; its full schedule says 'single AND aggregate'. Seeded as OR (deduct if either limit is crossed)."),
        _row(R1, "Sl. 6(i)(b)", "Contractor (Company / Firm / LLP)", "Any sum for carrying out any work (including supply of labour) under a contract: security, housekeeping, catering, contractors.",
             "Any designated person", 2.0, "PER_PAYMENT_OR_ANNUAL", single=30000, annual=100000, common=True,
             notes="Payee is a resident person other than an Individual or HUF. Same material note and exemptions as Sl. 6(i)(a).",
             review="The PDF's quick table says 'single OR aggregate'; its full schedule says 'single AND aggregate'. Seeded as OR (deduct if either limit is crossed)."),
        _row(R1, "Sl. 6(ii)", "Non-audit Individual / HUF: high-value contract, professional or commission", "Work contract (including labour), professional services, or non-insurance commission/brokerage paid by a non-audit Individual or HUF.",
             "Individual or HUF (other than 6(i), 6(iii), 1(ii))", 2.0, "ANNUAL", annual=5000000, common=True,
             notes="Covers high-value personal, non-business or non-audit payments by an Individual or HUF.", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 6(iii)(a)", "Technical services / call centre / film royalty", "Fees for technical services (not professional services), royalty for sale, distribution or exhibition of films, payee engaged only in call-centre operation.",
             "Specified person", 2.0, "ANNUAL", annual=50000, common=True,
             notes="Exempt if paid by an Individual/HUF exclusively for personal purposes [393(4) Sl. 9].", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 6(iii)(b)", "Professional fees / royalty / non-compete", "Legal, CA, doctor, architect, consultant, engineer, interior decorator; other royalty; sum under section 26(2)(h).",
             "Specified person", 10.0, "ANNUAL", annual=50000, common=True,
             notes="Exempt if paid by an Individual/HUF exclusively for personal purposes [393(4) Sl. 9].", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 6(iii)(b)/(c)", "Director sitting fees / remuneration (non-salary)", "Remuneration, sitting fees or commission to a director of a company (other than salary under section 392).",
             "Specified person (company)", 10.0, "NIL", common=True, notes="Director remuneration has no threshold exemption."),
        _row(R1, "Sl. 7", "Dividend", "Any dividend (including on preference shares) declared.",
             "Any domestic company", 10.0, "NIL",
             notes="Deduct before distribution or payment. Exempt for LIC, GIC and others, and for a resident individual paid non-cash up to Rs. 10,000 [393(4) Sl. 10]."),
        _row(R1, "Sl. 8(i)", "Life insurance policy sum", "Any sum under a life insurance policy, including bonus, other than an amount not includible under Schedule II Sl. 2.",
             "Any person", 2.0, "ANNUAL", annual=100000,
             notes="Rate applies to the income comprised in the sum, not the whole sum. Declaration u/s 393(6) Sl. 1(f) allowed.", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 8(ii)", "Purchase of goods above Rs. 50 lakh", "Any sum exceeding Rs. 50 lakh for the purchase of goods: trading goods, raw material, capital goods from a resident seller.",
             "Any person, being a buyer", 0.1, "EXCESS_ONLY", annual=5000000, common=True, switch="goods_buyer",
             notes="Tax only on the amount ABOVE Rs. 50 lakh. Not applicable if TDS/TCS applies under another provision.",
             review="The PDF does not say which buyers are covered (the old law limited it to buyers with a turnover above Rs. 10 crore). Needs a per-company 'applicable' switch; confirm with the CA."),
        _row(R1, "Sl. 8(iii)", "Specified senior citizen: total income", "Total income of a specified senior citizen after Chapter VIII deduction and section 156 rebate.",
             "Specified bank", None, "NIL", rate_type="IN_FORCE", hidden=True, notes="Takes precedence over all other provisions of the Chapter. Payer is a bank."),
        _row(R1, "Sl. 8(iv)", "Business benefit or perquisite", "Dealer incentives, gifts, foreign trips, free goods from a business or profession.",
             "Specified person", 10.0, "ANNUAL", annual=20000, common=True,
             notes="10% of the value or aggregate value. Cash or kind; the payer must ensure tax is paid before releasing a benefit in kind.", review=ASSUMED_ANNUAL),
        _row(R1, "Sl. 8(v)", "E-commerce sale of goods / services", "Any sum on account of sale of goods or provision of services by an e-commerce participant through a digital platform.",
             "Any e-commerce operator", 0.1, "NIL", hidden=True,
             notes="0.1% of the gross amount. Individual/HUF up to Rs. 5 lakh with PAN are exempt [393(4) Sl. 11]. Payer is the e-commerce operator."),
        _row(R1, "Sl. 8(vi)", "Transfer of a virtual digital asset", "Any consideration for the transfer of a virtual digital asset.",
             "Any person", 1.0, "NIL",
             notes="Exempt up to Rs. 50,000 for certain Individual/HUF payers, or Rs. 10,000 for others [393(4) Sl. 12]."),
        # ---------------------------------------------------------------- 393(2): payments to non-residents (hidden in v1)
        _row(R2, "Sl. 1", "Non-resident sportsman / entertainer / sports body", "Any income referred to in section 211.", "Any person", 20.0, hidden=True),
        _row(R2, "Sl. 2", "Interest: foreign currency loans and infra / long-term bonds", "Interest on foreign currency borrowing under a loan or infrastructure bond (1-Jul-2012 to before 1-Jul-2023) or long-term bond (1-Oct-2014 to before 1-Jul-2023).",
             "Any Indian company or business trust", 5.0, hidden=True, notes="Up to the Central Government approved interest rate."),
        _row(R2, "Sl. 3", "Interest: rupee-denominated bond (before 1-Jul-2023)", "Interest on moneys borrowed outside India by a rupee-denominated bond before 1-Jul-2023.",
             "Any Indian company or business trust", 5.0, hidden=True, notes="Up to the Central Government approved interest rate."),
        _row(R2, "Sl. 4", "Interest: bonds listed in an IFSC", "Interest on a foreign long-term or rupee-denominated bond listed only on a recognised stock exchange in an IFSC.",
             "Any Indian company or business trust", None, rate_type="IN_FORCE", hidden=True,
             notes="4% for bonds issued 1-Apr-2020 to before 1-Jul-2023; 9% on or after 1-Jul-2023. Up to the Central Government approved interest rate."),
        _row(R2, "Sl. 5", "Interest: infrastructure debt fund", "Any income by way of interest.", "Infrastructure debt fund [Sch VII Sl. 46]", 5.0, hidden=True),
        _row(R2, "Sl. 6", "Distributed income: business trust (Sch V Sl. 3)", "Distributed income under section 223 of the nature in Schedule V Sl. 3.",
             "Any business trust", None, rate_type="IN_FORCE", hidden=True, notes="5% for Sch V Sl. 3.B(a); 10% for Sl. 3.B(b). Exemptions per 393(4) Sl. 13."),
        _row(R2, "Sl. 7", "Distributed income: business trust (Sch V Sl. 4)", "Distributed income under section 223 of the nature in Schedule V Sl. 4.",
             "Any business trust", None, rate_type="IN_FORCE", hidden=True),
        _row(R2, "Sl. 8", "Investment fund units income (section 224)", "Income (other than exempt Schedule V Sl. 2) on units of an investment fund.",
             "Investment fund u/s 224", None, rate_type="IN_FORCE", hidden=True, notes="Exempt if not chargeable to tax [393(4) Sl. 14]."),
        _row(R2, "Sl. 9", "Securitisation trust investment income (section 221)", "Income in respect of an investment in a securitisation trust.",
             "Securitisation trust u/s 221", None, rate_type="IN_FORCE", hidden=True),
        _row(R2, "Sl. 10", "Mutual fund / specified undertaking units income", "Income on Mutual Fund units (Sch VII Sl. 20/21) or units from a specified company.",
             "Any person", 20.0, hidden=True, notes="20% or the lower DTAA rate. NRI/NR-HUF UTI exemption u/s 393(4) Sl. 15."),
        _row(R2, "Sl. 11", "Offshore fund units income (section 208)", "Any income in respect of units referred to in section 208.", "Any person", 10.0, hidden=True),
        _row(R2, "Sl. 12", "Offshore fund long-term capital gains (section 208)", "Long-term capital gains arising from transfer of units under section 208.", "Any person", 12.5, hidden=True),
        _row(R2, "Sl. 13", "Interest or dividends on bonds / GDRs (section 209)", "Interest or dividends in respect of bonds or Global Depository Receipts under section 209.", "Any person", 10.0, hidden=True),
        _row(R2, "Sl. 14", "Long-term capital gains on bonds / GDRs (section 209)", "Long-term capital gains from transfer of bonds or GDRs under section 209.", "Any person", 12.5, hidden=True),
        _row(R2, "Sl. 15", "Foreign Institutional Investor securities", "Any income in respect of securities referred to in section 210(1) (Table Sl. 1).",
             "Any person", 20.0, hidden=True, notes="20% or the lower DTAA rate. Capital gains under section 210 are exempt [393(4) Sl. 16]."),
        _row(R2, "Sl. 16", "Specified fund securities (section 210(1))", "Any income in respect of securities referred to in section 210(1) (Table Sl. 1).",
             "Any person", 10.0, hidden=True, notes="Schedule VI Sl. 1 to 4 income is exempt [393(4) Sl. 17]."),
        _row(R2, "Sl. 17", "Other non-resident interest / chargeable sum (non-salary)", "Any other interest (excluding Sl. 2, 3, 4, 5) or any other sum chargeable under the Act (not salaries).",
             "Any person", None, rate_type="IN_FORCE", hidden=True,
             notes="Interest paid to the Government, PSB or PFI is deducted at payment. Applies to all resident or non-resident payers whether or not they are present in India."),
        # ---------------------------------------------------------------- 393(3): payments to any person
        _row(R3, "Sl. 1", "Winnings: lottery / crossword / cards / gambling / betting", "Winnings (other than online games) from lottery, crossword puzzle, card or other game, gambling or betting.",
             "Any person", None, "PER_PAYMENT", single=10000, rate_type="IN_FORCE",
             notes="Ensure tax is paid before releasing winnings wholly or partly in kind."),
        _row(R3, "Sl. 2", "Winnings: online games", "Any income by way of winnings from an online game.", "Any person", None, "NIL", rate_type="IN_FORCE",
             notes="Deduct on net winnings at withdrawal or at the end of the tax year."),
        _row(R3, "Sl. 3", "Winnings: horse race", "Any income by way of winnings from any horse race.", "Bookmaker or licensed horse-race / wagering person",
             None, "PER_PAYMENT", single=10000, rate_type="IN_FORCE"),
        _row(R3, "Sl. 4", "Lottery ticket commission / prize", "Income for stocking, distributing, purchasing or selling lottery tickets (commission, remuneration, prize).",
             "Any person", 2.0, "ANNUAL", annual=20000, notes="Deduct at credit or payment, whichever is earlier.", review=ASSUMED_ANNUAL),
        _row(R3, "Sl. 5", "Cash withdrawal above the threshold", "Any sum paid in cash from one or more accounts maintained by the recipient.",
             "Banking company, co-operative banking society or post office", 2.0, "ANNUAL", annual=10000000, hidden=True,
             notes="Rs. 1 crore for others, Rs. 3 crore for a co-operative society. Payer is a bank, so hidden by default [393(4) Sl. 18].", review=ASSUMED_ANNUAL),
        _row(R3, "Sl. 6", "NSS deposit withdrawal (section 80CCA)", "Any amount referred to in section 80CCA(2)(a) of the Income-tax Act, 1961.",
             "Any person", 10.0, "ANNUAL", annual=2500, notes="No deduction on payment to the heirs of the assessee [393(4) Sl. 19].", review=ASSUMED_ANNUAL),
        _row(R3, "Sl. 7", "Partner salary / remuneration / interest", "Salary, remuneration, commission, bonus or interest paid to a partner of a firm, or credited to the account (including the capital account).",
             "Any person, being a firm (partnership or LLP)", 10.0, "ANNUAL", annual=20000, common=True,
             notes="Applies on payment or credit to the partner's current or capital account.", review=ASSUMED_ANNUAL),
        # ---------------------------------------------------------------- 393(4)-(11): no deduction, declarations (reasons for 'No TDS: exempt')
        _exempt("393(4) Sl. 1", "BSNL / MTNL PCO franchisee commission", "Sec 393(1) Sl. 1(ii): commission or brokerage payable by BSNL or MTNL to their public call office (PCO) franchisees."),
        _exempt("393(4) Sl. 2", "Rent paid to a REIT (directly owned asset)", "Sec 393(1) Sl. 2(ii): rent credited or paid to a business trust (REIT) for a real estate asset [Sch V Sl. 4] owned directly by it."),
        _exempt("393(4) Sl. 3", "Compulsory acquisition award exempt under RFCTLARR Act", "Sec 393(1) Sl. 3(iii): compensation award or agreement exempted from income-tax under section 96 of the RFCTLARR Act, 2013."),
        _exempt("393(4) Sl. 4", "Mutual fund units: income is capital gain", "Sec 393(1) Sl. 4(i): if the income is of the nature of capital gain."),
        _exempt("393(4) Sl. 5", "Business trust: SPV has not exercised option u/s 200", "Sec 393(1) Sl. 4(ii): income under Schedule V Sl. 3.B(b) if the special purpose vehicle has not exercised the option under section 200."),
        _exempt("393(4) Sl. 6", "Interest on exempt securities", "Sec 393(1) Sl. 5(i): National Development Bonds; CG-notified debentures; CG/SG securities (except 8% 2003, 7.75% 2018, Floating Rate 2020 bonds); interest to LIC, GIC and 4 companies, other insurers, or business trust by SPV."),
        _exempt("393(4) Sl. 7", "Interest paid to banks, insurers and other exempt payees", "Sec 393(1) Sl. 5(ii) and 5(iii): (a) to banks, co-op banks, financial corporations, LIC, UTI, insurers; (b) co-op society interest to members/co-ops/PACS/non-time deposits (except co-op bank turnover above Rs. 50 crore and above the threshold); (c) interest by CG, notified deposit schemes, non-time bank deposits, MACT compensation (individual / up to Rs. 50,000 non-individual w.e.f. 1-4-2026), zero-coupon bonds by infra/PSB/bank, business trust Sch V Sl. 3, firm-to-partner interest."),
        _exempt("393(4) Sl. 8", "Contractor: small goods-carriage operator or personal use", "Sec 393(1) Sl. 6(i): (a) goods-carriage contractor owning up to 10 carriages during the tax year who furnishes a declaration and PAN, and the payer files the prescribed particulars; (b) sum paid or credited by an Individual/HUF exclusively for personal purposes."),
        _exempt("393(4) Sl. 9", "Professional / technical fees paid by an Individual or HUF for personal purposes", "Sec 393(1) Sl. 6(iii): sum credited or paid by an Individual or HUF exclusively for the personal purposes of that individual or HUF member."),
        _exempt("393(4) Sl. 10", "Dividend to exempt shareholders or small non-cash dividend", "Sec 393(1) Sl. 7: dividend credited or paid to LIC, GIC and 4 subsidiaries, other insurer, business trust by SPV, a CG-notified person, OR to an individual shareholder if paid non-cash and the aggregate is up to Rs. 10,000."),
        _exempt("393(4) Sl. 11", "E-commerce participant: small Individual / HUF with PAN or Aadhaar", "Sec 393(1) Sl. 8(v): participant is an Individual or HUF, gross sales/services during the tax year up to Rs. 5,00,000, and PAN or Aadhaar is furnished to the e-commerce operator."),
        _exempt("393(4) Sl. 12", "Virtual digital asset: small consideration", "Sec 393(1) Sl. 8(vi): aggregate consideration up to Rs. 50,000 when paid by an Individual/HUF (business turnover up to Rs. 1 crore or profession up to Rs. 50 lakh in the preceding year, or no PGBP income); OR up to Rs. 10,000 for any other payer."),
        _exempt("393(4) Sl. 13", "Non-resident business trust income: SPV option not exercised", "Sec 393(2) Sl. 6: income under Schedule V Sl. 3.B(b) if the SPV has not exercised the option under section 200."),
        _exempt("393(4) Sl. 14", "Non-resident investment fund income not chargeable to tax", "Sec 393(2) Sl. 8: income that is not chargeable to tax under the Act."),
        _exempt("393(4) Sl. 15", "NRI / NR-HUF UTI units", "Sec 393(2) Sl. 10: income payable on units of the Unit Trust of India to an NRI or NR-HUF, subject to prescribed conditions."),
        _exempt("393(4) Sl. 16", "FII capital gains on securities", "Sec 393(2) Sl. 15: income by way of capital gains from transfer of securities referred to in section 210 payable to an FII."),
        _exempt("393(4) Sl. 17", "Specified fund: income exempt under Schedule VI", "Sec 393(2) Sl. 16: income exempt as per Schedule VI (Table Sl. Nos. 1 to 4)."),
        _exempt("393(4) Sl. 18", "Cash withdrawal by Government, banks or business correspondents", "Sec 393(3) Sl. 5: cash paid to (a) the Government, (b) a bank, co-op banking society or post office, (c) a business correspondent per RBI, (d) a white-label ATM operator."),
        _exempt("393(4) Sl. 19", "NSS deposit paid to heirs", "Sec 393(3) Sl. 6: payment made to the heirs of an assessee."),
        _exempt("393(5)", "Payee is the Government, RBI or an exempt statutory body", "Overriding institutional exemption: no tax is deducted on an amount payable to (a) the Government; (b) the RBI; (c) a corporation established by a Central Act that is exempt from income-tax; (d) a Mutual Fund [Sch VII Sl. 20/21] on interest, dividend or other income."),
        _exempt("393(6)-(7)", "Nil-TDS declaration (Form 15G / 15H)", "A resident individual (for the listed payments) and non-company/non-firm payees (excluding dividend) can give a written nil-tax declaration if the total income is within the maximum exempt amount (relaxed for seniors aged 60 or more). Electronic declaration through a depository from 1-4-2027 [FA 2026]. The payer must deliver declarations to the prescribed authority by the 7th day after the end of the quarter."),
        _exempt("393(8)-(9)", "Offshore Banking Unit interest, NPS Trust", "(8) Interest paid by an Offshore Banking Unit on borrowings/deposits on or after 1-4-2005 to a non-resident/RNOR is exempt. (9) Any payment to the New Pension System Trust [Sch VII Sl. 41] is exempt."),
    ]
    for i, r in enumerate(out, 1):
        r["sort_order"] = i * 10
        r["threshold_text"] = describe_threshold(r["threshold_type"], r["threshold_single"], r["threshold_annual"]) if r["schedule"] != "EXEMPT" else ""
        r["tally_ledger"] = "" if r["schedule"] == "EXEMPT" else f"TDS Payable - {r['schedule']} {r['serial']}"
    return out
