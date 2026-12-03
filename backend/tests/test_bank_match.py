"""Bank reconciliation, phase 1: reading bank statement files and the matching rules (plan section 4)."""

from __future__ import annotations

import io
from datetime import date

import pytest
from fastapi import HTTPException
from openpyxl import Workbook

from backend.app.services import bank_match as bm
from backend.app.services import bank_reader as br


# ----------------------------------------------------------------------------- reading files

def xlsx(rows):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


HDFC = [["HDFC BANK Ltd."], ["Statement of account"], ["Account No :", "50200012345678"], [],
        ["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
        ["01/11/26", "NEFT CR-ICIC0000104-MEENA TRADERS-ICIN426305123456", "ICIN426305123456", "01/11/26", None, 25100, 270100],
        ["05/11/26", "CHQ PAID-004512-RAVI BUILDERS", "000000004512", "05/11/26", 236000, None, 34100],
        ["15/11/26", "CHGS INCL GST - NEFT/SMS CHARGES", "", "15/11/26", 590, None, 33510],
        ["30/11/26", "INT.PD:01-11-2026 TO 30-11-2026", "", "30/11/26", None, 1240, 34750],
        [], ["STATEMENT SUMMARY :-"], ["Opening Balance", "Dr Count", "Cr Count", "Debits", "Credits", "Closing Bal"]]


def test_an_hdfc_style_statement_is_read_with_its_title_and_summary_rows_skipped():
    r = br.read(xlsx(HDFC), "HDFC.xlsx", period=("2026-11-01", "2026-11-30"))
    assert r["header_row"] == 5 and set(r["mapping"]) >= {"date", "narration", "ref", "out", "in", "balance", "value_date"}
    assert [(x["date"], x["out"], x["in"]) for x in r["lines"]] == [("2026-11-01", 0, 25100), ("2026-11-05", 236000, 0),
                                                                    ("2026-11-15", 590, 0), ("2026-11-30", 0, 1240)]
    assert r["lines"][1]["ref"] == "000000004512" and r["opening"] == 245000 and r["closing"] == 34750
    assert r["balance_ok"] is True and r["problems"] == [] and r["skipped"] >= 2


def test_a_csv_newest_first_with_dr_cr_balances_is_read_oldest_first():
    csv = ("Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance\n"
           "03 Nov 2026,03 Nov 2026,UPI/632514785412/PAYMENT FROM SAN,632514785412,,\"4,720.00\",\"12,220.00 Cr\"\n"
           "02 Nov 2026,02 Nov 2026,IMPS-632588-GLOBAL,X91,\"2,500.00\",,\"7,500.00 Cr\"\n").encode()
    r = br.read(csv, "sbi.csv")
    assert [x["date"] for x in r["lines"]] == ["2026-11-02", "2026-11-03"] and r["opening"] == 10000 and r["balance_ok"]


def test_one_amount_column_with_dr_cr_and_an_overdrawn_balance():
    rows = [["Tran Date", "PARTICULARS", "CHQNO", "Amount", "Dr/Cr", "BAL"],
            ["01-11-2026", "TRF TO OWN A/C", "", 1000, "DR", "500.00 Dr"], ["02-11-2026", "CASH DEP", "", 2000, "CR", "1500.00 Cr"]]
    r = br.read(xlsx(rows))
    assert [(x["out"], x["in"], x["balance"]) for x in r["lines"]] == [(1000, 0, -500), (0, 2000, 1500)] and r["balance_ok"]


def test_an_xls_that_is_really_a_web_page_is_read():
    html = ("<html><body><table><tr><td>Value Date</td><td>Transaction Date</td><td>Cheque Number</td><td>Transaction Remarks</td>"
            "<td>Withdrawal Amount (INR )</td><td>Deposit Amount (INR )</td><td>Balance (INR )</td></tr>"
            "<tr><td>01/11/2026</td><td>01/11/2026</td><td>-</td><td>NEFT-SBIN-ASHA</td><td>0.00</td><td>1,000.00</td><td>6,000.00</td></tr>"
            "</table></body></html>").encode()
    r = br.read(html, "icici.xls", mapping={"date": 1, "narration": 3, "ref": 2, "out": 4, "in": 5, "balance": 6})
    assert [(x["date"], x["in"], x["ref"]) for x in r["lines"]] == [("2026-11-01", 1000, "")]


def test_a_broken_running_balance_and_lines_outside_the_month_are_reported():
    rows = HDFC[:6] + [["05/11/26", "CHQ PAID-004512", "4512", "05/11/26", 236000, None, 99999]] + [["03/12/26", "X", "", "", 10, None, 99989]]
    r = br.read(xlsx(rows), period=("2026-11-01", "2026-11-30"))
    assert r["balance_ok"] is False and "row 7" in r["problems"][0] and r["outside"] == 1


def test_a_file_without_dates_and_amounts_or_an_old_xls_is_refused():
    with pytest.raises(HTTPException) as e:
        br.read(xlsx([["Name", "City"], ["A", "B"]]))
    assert "could not find the date and amount" in e.value.detail
    with pytest.raises(HTTPException) as e:
        br.read(b"\xd0\xcf\x11\xe0" + b"\0" * 100, "old.xls")
    assert "save it as .xlsx" in e.value.detail


def test_the_same_line_twice_in_a_day_gets_its_own_key_and_a_re_upload_the_same_keys():
    lines = [{"date": "2026-11-02", "out": 0, "in": 500, "narration": "UPI FROM ASHA"}] * 2
    k1, k2 = br.dup_keys("PK", "Canara Bank", lines)
    assert k1 != k2 and br.dup_keys("PK", "Canara Bank", lines) == [k1, k2]


# ----------------------------------------------------------------------------- matching

def L(i, d, out=0, inn=0, ref="", nar=""):
    return {"id": i, "date": d, "out": out, "in": inn, "ref": ref, "narration": nar}


def E(m, d, dirn, amt, refs=(), party=""):
    return {"master_id": m, "date": d, "direction": dirn, "amount": amt, "refs": list(refs), "party": party, "type": "Payment", "number": m}


def by_line(res):
    return {tuple(r["line_ids"]): (r["master_ids"], r["how"], r["state"]) for r in res}


def test_rule_1_the_same_utr_matches_by_itself():
    res = bm.match([L(1, "2026-11-02", inn=25100, ref="ICIN426305123456")], [E("31", "2026-11-01", "in", 25100, ["ICIN426305123456"], "Meena")])
    assert by_line(res) == {(1,): (["31"], "reference", "auto")}


def test_rule_2_one_cheque_that_paid_three_bills():
    res = bm.match([L(1, "2026-11-05", out=236000, ref="000000004512")],
                   [E("51", "2026-11-03", "out", 100000, ["004512"]), E("52", "2026-11-03", "out", 86000, ["004512"]),
                    E("53", "2026-11-03", "out", 50000, ["004512"]), E("58", "2026-11-28", "out", 12000, ["004530"])])
    assert by_line(res) == {(1,): (["51", "52", "53"], "reference, several entries", "auto")}


def test_rule_3_a_unique_amount_within_3_days_but_never_when_two_could_be_it():
    res = bm.match([L(1, "2026-11-07", out=2520)], [E("9", "2026-11-06", "out", 2520)])
    assert by_line(res) == {(1,): (["9"], "amount and date", "auto")}
    res = bm.match([L(1, "2026-11-07", out=5000)], [E("9", "2026-11-06", "out", 5000), E("10", "2026-11-05", "out", 5000)])
    assert by_line(res)[(1,)][2] == "suggested"                                          # two of the same amount: only suggested
    res = bm.match([L(1, "2026-11-07", out=5000), L(2, "2026-11-06", out=5000)], [E("9", "2026-11-06", "out", 5000)])
    assert all(r["state"] == "suggested" for r in res)                                   # two bank lines could be it


def test_rule_4_amount_and_the_party_name_in_the_narration():
    res = bm.match([L(1, "2026-11-09", inn=4720, nar="UPI/632514785412/PAYMENT FROM SANDHYA")],
                   [E("33", "2026-11-04", "in", 4720, party="Sandhya Stores"), E("34", "2026-11-08", "in", 4720, party="Other Co")])
    assert by_line(res) == {(1,): (["33"], "amount and name", "suggested")}


def test_rule_5_a_cheque_entered_weeks_before_it_cleared():
    res = bm.match([L(1, "2026-11-28", out=12000)], [E("58", "2026-11-02", "out", 12000)])
    assert by_line(res) == {(1,): (["58"], "amount", "suggested")}
    assert bm.match([L(1, "2026-11-28", out=12000)], [E("58", "2026-09-01", "out", 12000)]) == []   # too long before


def test_rule_6_several_entries_of_one_party_add_up_to_one_neft():
    res = bm.match([L(1, "2026-11-10", out=118000, nar="NEFT DR-RAVI BUILDERS")],
                   [E("1", "2026-11-09", "out", 100000, party="Ravi Builders"), E("2", "2026-11-09", "out", 18000, party="Ravi Builders"),
                    E("3", "2026-11-09", "out", 18000, party="Other")])
    assert by_line(res) == {(1,): (["1", "2"], "several entries add up", "suggested")}


def test_rule_7_a_utr_cut_short_in_the_narration_is_only_suggested():
    res = bm.match([L(1, "2026-11-02", inn=500, nar="NEFT CR-305123456-ASHA")],
                   [E("7", "2026-11-01", "in", 500, ["ICIN426305123456"]), E("8", "2026-11-20", "in", 500, ["OTHER0001"])])
    assert by_line(res) == {(1,): (["7"], "part of the reference", "suggested")}


def test_the_direction_must_agree_and_nothing_is_used_twice():
    res = bm.match([L(1, "2026-11-02", inn=500), L(2, "2026-11-02", out=500)], [E("7", "2026-11-02", "out", 500)])
    assert by_line(res) == {(2,): (["7"], "amount and date", "auto")}


def test_what_a_bank_only_line_probably_is():
    assert bm.kind_of_line(L(1, "2026-11-15", out=590, nar="CHGS INCL GST - NEFT/SMS CHARGES")) == "charges"
    assert bm.kind_of_line(L(1, "2026-11-30", inn=1240, nar="INT.PD:01-11-2026 TO 30-11-2026")) == "interest"
    assert bm.kind_of_line(L(1, "2026-11-20", out=3600, nar="GST PMT CPIN 26120001")) == "tax"
    assert bm.kind_of_line(L(1, "2026-11-20", inn=1500, nar="IMPS-GLOBAL TRADERS")) == "receipt"
    assert bm.norm_ref("000000004512") == "4512" and bm.norm_ref("icin 4263-05") == "ICIN426305"


def test_a_bounced_cheque_and_its_deposit_cancel_out():
    lines = [L(1, "2026-11-10", inn=8500, nar="CHQ DEP 118822"), L(2, "2026-11-14", out=8500, nar="CHQ RTN 118822 INSUFF FUNDS"),
             L(3, "2026-11-12", inn=8500, nar="NEFT CR OTHER"), L(4, "2026-12-20", out=300, nar="NEFT RETURN X")]
    assert bm.pair_reversals(lines) == [(3, 2)]                                       # the nearest deposit before the return
    assert bm.pair_reversals([L(1, "2026-11-10", out=500, nar="NEFT DR X"), L(2, "2026-11-30", inn=500, nar="NEFT REV X")]) == []  # 20 days: too far
    assert bm.is_reversal(L(1, "2026-11-14", out=1, nar="IMPS FAILED REF 1")) and not bm.is_reversal(L(1, "2026-11-14", out=1, nar="RETAIL SHOP"))
    assert bm.kind_of_line(L(2, "2026-11-14", out=8500, nar="CHQ RTN 118822")) == "reversal"


def test_several_entries_of_one_party_are_found_on_a_busy_day():
    # 15 other entries near the date used to push the right ones out before they were grouped by party
    ents = [{"master_id": f"X{i}", "date": "2026-11-10", "direction": "out", "amount": 100.0 + i, "refs": [], "party": f"Other {i}",
             "type": "Payment", "number": str(i)} for i in range(15)]
    ents += [{"master_id": "A1", "date": "2026-11-12", "direction": "out", "amount": 3000.0, "refs": [], "party": "Ravi", "type": "Payment", "number": "a"},
             {"master_id": "A2", "date": "2026-11-12", "direction": "out", "amount": 2000.0, "refs": [], "party": "Ravi", "type": "Payment", "number": "b"}]
    line = {"id": 1, "date": "2026-11-12", "out": 5000.0, "in": 0, "ref": "", "narration": "CLG 001"}
    found = bm.match([line], ents)
    assert [(sorted(r["master_ids"]), r["how"]) for r in found] == [(["A1", "A2"], "several entries add up")]
