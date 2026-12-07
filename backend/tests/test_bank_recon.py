"""Bank reconciliation phase 1 through the API: upload a statement, match it with Tally (faked), decide, BRS figures, Excel."""

from __future__ import annotations

import io

import pytest
from openpyxl import Workbook, load_workbook

from backend.app.models import AppSetting, BankLine, BankMatch, BankRecon, BankStatement
from backend.app.services import tally_gateway
from src import tally_service
from src.audit_service import get_audit_logs

CO = "QA_Company_A"

# November at Canara Bank: bank 34,750 = books 30,600 + cheque issued 12,000 - deposit not credited 8,500 + interest 1,240 - charges 590
ROWS = [["CANARA BANK"], ["Statement of account"], [],
        ["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
        ["02/11/26", "NEFT CR-ICIC0000104-MEENA TRADERS", "ICIN426305123456", "02/11/26", None, 25100, 270100],
        ["05/11/26", "CHQ PAID-004512-RAVI BUILDERS", "000000004512", "05/11/26", 236000, None, 34100],
        ["15/11/26", "CHGS INCL GST - NEFT/SMS CHARGES", "", "15/11/26", 590, None, 33510],
        ["30/11/26", "INT.PD:01-11-2026 TO 30-11-2026", "", "30/11/26", None, 1240, 34750]]
ENTRIES = [
    {"date": "2026-11-01", "type": "Receipt", "number": "31", "master_id": "R31", "direction": "in", "amount": 25100.0, "refs": ["ICIN426305123456"], "party": "Meena Traders"},
    {"date": "2026-11-03", "type": "Payment", "number": "51", "master_id": "P51", "direction": "out", "amount": 100000.0, "refs": ["004512"], "party": "Ravi Builders"},
    {"date": "2026-11-03", "type": "Payment", "number": "52", "master_id": "P52", "direction": "out", "amount": 86000.0, "refs": ["004512"], "party": "Ravi Builders"},
    {"date": "2026-11-03", "type": "Payment", "number": "53", "master_id": "P53", "direction": "out", "amount": 50000.0, "refs": ["004512"], "party": "Ravi Builders"},
    {"date": "2026-11-28", "type": "Payment", "number": "58", "master_id": "P58", "direction": "out", "amount": 12000.0, "refs": ["004530"], "party": "Kumar & Co"},
    {"date": "2026-11-29", "type": "Receipt", "number": "40", "master_id": "R40", "direction": "in", "amount": 8500.0, "refs": ["118822"], "party": "Meena Traders"},
    {"date": "2026-09-15", "type": "Payment", "number": "12", "master_id": "P12", "direction": "out", "amount": 777.0, "refs": [], "party": "Old"},
]


def xlsx(rows):
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture
def bank(monkeypatch, TestingSessionLocal):
    with TestingSessionLocal() as db:
        for m in (BankRecon, BankStatement, BankLine, BankMatch):
            db.query(m).delete()
        db.query(AppSetting).filter(AppSetting.key.like("bank_cols|%")).delete(synchronize_session=False)
        db.commit()
    state = {"entries": [dict(e) for e in ENTRIES], "books": 30600.0, "asked": []}
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"bank_ledgers": ["Canara Bank", "Axis Bank"], "bank_balances": {"Canara Bank": 30600.0}})

    def get_entries(company, ledger, frm, to, host=None, port=None):
        state["asked"].append((company, ledger, frm, to))
        return [dict(e) for e in state["entries"]]
    monkeypatch.setattr(tally_service, "get_bank_entries", get_entries)
    monkeypatch.setattr(tally_service, "ledger_balance_on", lambda c, l, on, h=None, p=None: state["books"])
    tally_gateway.clear_read_cache()
    yield state
    tally_gateway.clear_read_cache()


def upload(client, headers, rows=ROWS, **form):
    data = {"company": CO, "bank_ledger": "Canara Bank", "period_from": "2026-11-01", "period_to": "2026-11-30", **form}
    return client.post("/api/banking/reconciliations", data=data, headers=headers, files={"file": ("canara_nov.xlsx", xlsx(rows), "application/octet-stream")})


def lines_by_date(rv):
    return {x["date"]: x for x in rv["lines"]}


def test_upload_matches_with_tally_and_the_difference_is_explained(client, superadmin_headers, bank):
    r = upload(client, superadmin_headers)
    assert r.status_code == 200, r.text
    rv = r.json()
    assert rv["added"]["lines"] == 4 and bank["asked"][0][2:] == ("2026-08-03", "2026-12-10")             # 90 days before the month, 10 after
    d = lines_by_date(rv)
    assert (d["2026-11-02"]["status"], d["2026-11-02"]["match"]["how"], [e["master_id"] for e in d["2026-11-02"]["match"]["entries"]]) == \
        ("matched", "reference", ["R31"])
    assert [e["master_id"] for e in d["2026-11-05"]["match"]["entries"]] == ["P51", "P52", "P53"]               # one cheque, three bills
    assert (d["2026-11-15"]["status"], d["2026-11-15"]["kind"]) == ("bank_only", "charges")
    assert (d["2026-11-30"]["status"], d["2026-11-30"]["kind"]) == ("bank_only", "interest")
    assert sorted(e["master_id"] for e in rv["books_only"]) == ["P58", "R40"]                                  # September's P12 is not "books only"
    b = rv["bridge"]
    assert (b["books"], b["issued_not_presented"], b["deposits_not_credited"], b["bank_only_in"], b["bank_only_out"], b["bank_closing"]) == \
        (30600.0, 12000.0, 8500.0, 1240.0, 590.0, 34750)
    assert b["unexplained"] == 0
    assert rv["counts"] == {"lines": 4, "matched": 2, "suggested": 0, "bank_only": 2, "explained": 0, "books_only": 2, "entries": 7, "stale": 0}
    assert any("4 lines" in x["diff_summary"] for x in get_audit_logs(company=CO, action="BANK_STATEMENT_UPLOADED", limit=10))   # other tests log here too, in the same second


def test_money_entered_in_tally_after_the_month_matches_and_stays_in_the_brs(client, superadmin_headers, bank):
    # the interest of 30 Nov is entered in Tally on 2 Dec: matched, but the books on 30 Nov do not have it
    bank["entries"].append({"date": "2026-12-02", "type": "Receipt", "number": "45", "master_id": "R45", "direction": "in",
                            "amount": 1240.0, "refs": [], "party": "Canara Bank"})
    rv = upload(client, superadmin_headers).json()
    d = lines_by_date(rv)
    assert (d["2026-11-30"]["status"], d["2026-11-30"]["late"], d["2026-11-30"]["late_date"]) == ("matched", 1240.0, "2026-12-02")
    b = rv["bridge"]
    assert (b["bank_only_in"], b["unexplained"]) == (1240.0, 0)
    assert "R45" not in [e["master_id"] for e in rv["books_only"]]
    brs = client.get(f"/api/banking/reconciliations/{rv['id']}/brs", headers=superadmin_headers).json()
    assert [(x["amount"], x["why"]) for x in brs["bank_only_in"]] == [(1240.0, "entered in Tally on 2026-12-02, after the period")]


def test_the_same_statement_again_adds_nothing(client, superadmin_headers, bank):
    upload(client, superadmin_headers)
    rv = upload(client, superadmin_headers).json()
    assert rv["added"]["lines"] == 0 and rv["added"]["duplicates"] == 4 and rv["counts"]["lines"] == 4 and len(rv["statements"]) == 2


def test_preview_reads_without_saving_and_says_what_is_already_uploaded(client, superadmin_headers, bank, TestingSessionLocal):
    form = {"company": CO, "bank_ledger": "Canara Bank", "period_from": "2026-11-01", "period_to": "2026-11-30"}
    p = client.post("/api/banking/preview", data=form, headers=superadmin_headers, files={"file": ("x.xlsx", xlsx(ROWS), "application/octet-stream")}).json()
    assert p["count"] == 4 and p["repeats"] == 0 and p["columns"]["out"] == "Withdrawal Amt." and p["balance_ok"] and p["closing"] == 34750
    with TestingSessionLocal() as db:
        assert db.query(BankLine).count() == 0
    upload(client, superadmin_headers)
    p = client.post("/api/banking/preview", data=form, headers=superadmin_headers, files={"file": ("x.xlsx", xlsx(ROWS), "application/octet-stream")}).json()
    assert p["repeats"] == 4


def test_a_column_choice_by_hand_is_used_and_remembered_for_the_bank(client, superadmin_headers, bank):
    rows = [["When", "What", "Ref", "Paid", "Got", "Left"], ["02/11/26", "NEFT CR MEENA", "ICIN426305123456", None, 25100, 270100]]
    assert upload(client, superadmin_headers, rows).status_code == 422                                          # names not known
    m = {"date": 0, "narration": 1, "ref": 2, "out": 3, "in": 4, "balance": 5}
    import json
    rv = upload(client, superadmin_headers, rows, mapping=json.dumps(m)).json()
    assert rv["added"]["lines"] == 1 and lines_by_date(rv)["2026-11-02"]["status"] == "matched"
    rows2 = rows[:1] + [["05/11/26", "CHQ PAID-004512", "4512", 236000, None, 34100]]
    assert upload(client, superadmin_headers, rows2).json()["added"]["lines"] == 1                               # remembered: no choice needed


def test_link_by_hand_accept_unlink_explain_and_match_again(client, superadmin_headers, bank):
    rv = upload(client, superadmin_headers).json()
    rid = rv["id"]
    d = lines_by_date(rv)
    cheque = d["2026-11-05"]
    r = client.delete(f"/api/banking/reconciliations/{rid}/matches/{cheque['match']['id']}", headers=superadmin_headers).json()
    assert lines_by_date(r)["2026-11-05"]["status"] == "bank_only"
    bad = client.post(f"/api/banking/reconciliations/{rid}/link", json={"line_ids": [cheque["id"]], "master_ids": ["P51", "P52"]}, headers=superadmin_headers)
    assert bad.status_code == 422 and "do not agree" in bad.json()["detail"]
    wrong_way = client.post(f"/api/banking/reconciliations/{rid}/link", json={"line_ids": [cheque["id"]], "master_ids": ["R31"]}, headers=superadmin_headers)
    assert wrong_way.status_code == 422 and "Money in and money out" in wrong_way.json()["detail"]
    ok = client.post(f"/api/banking/reconciliations/{rid}/link", json={"line_ids": [cheque["id"]], "master_ids": ["P51", "P52", "P53"]}, headers=superadmin_headers).json()
    assert lines_by_date(ok)["2026-11-05"]["match"]["state"] == "manual"
    charges = d["2026-11-15"]
    ex = client.put(f"/api/banking/reconciliations/{rid}/lines/{charges['id']}/explain", json={"reason": "booked in December"}, headers=superadmin_headers).json()
    assert lines_by_date(ex)["2026-11-15"]["status"] == "explained" and ex["bridge"]["unexplained"] == 0     # still counted as bank only
    again = client.post(f"/api/banking/reconciliations/{rid}/rematch", headers=superadmin_headers).json()
    assert lines_by_date(again)["2026-11-05"]["match"]["state"] == "manual" and lines_by_date(again)["2026-11-15"]["status"] == "explained"
    cands = client.get(f"/api/banking/reconciliations/{rid}/lines/{charges['id']}/candidates", headers=superadmin_headers).json()["entries"]
    assert {e["master_id"] for e in cands} == {"P12"}     # money out, not matched by hand, not dated well after the bank line (P58 is 13 days later)


def test_a_suggestion_is_accepted_with_one_click(client, superadmin_headers, bank):
    bank["entries"] = [e for e in ENTRIES if e["master_id"] != "P58"] + [
        {"date": "2026-11-02", "type": "Payment", "number": "60", "master_id": "P60", "direction": "out", "amount": 590.0, "refs": [], "party": "Bank"},
        {"date": "2026-11-10", "type": "Payment", "number": "61", "master_id": "P61", "direction": "out", "amount": 590.0, "refs": [], "party": "Bank"}]
    rv = upload(client, superadmin_headers).json()
    line = lines_by_date(rv)["2026-11-15"]
    assert line["status"] == "suggested" and line["match"]["others"] == 1                      # two entries of 590: never automatic
    r = client.post(f"/api/banking/reconciliations/{rv['id']}/accept", json={"match_ids": [line["match"]["id"]]}, headers=superadmin_headers).json()
    assert lines_by_date(r)["2026-11-15"]["status"] == "matched" and lines_by_date(r)["2026-11-15"]["match"]["state"] == "accepted"


def test_an_overlapping_open_period_is_refused_and_the_excel_has_the_brs(client, superadmin_headers, bank):
    rv = upload(client, superadmin_headers).json()
    r = upload(client, superadmin_headers, period_from="2026-11-15", period_to="2026-12-15")
    assert r.status_code == 409 and "already has an open reconciliation" in r.json()["detail"]
    wb = load_workbook(io.BytesIO(client.get(f"/api/banking/reconciliations/{rv['id']}/excel", headers=superadmin_headers).content))
    assert wb.sheetnames == ["BRS", "Bank lines", "Books only"]
    brs = {row[0]: row[1] for row in wb["BRS"].iter_rows(values_only=True) if row and row[0]}
    assert brs["Balance as per books (Tally)"] == 30600 and brs["Difference not explained"] == 0


def test_a_statement_can_be_removed_and_its_matches_go_with_it(client, superadmin_headers, bank):
    rv = upload(client, superadmin_headers).json()
    r = client.delete(f"/api/banking/reconciliations/{rv['id']}/statements/{rv['statements'][0]['id']}", headers=superadmin_headers).json()
    assert r["counts"]["lines"] == 0 and r["statements"] == [] and len(r["books_only"]) == 6


def test_needs_the_bank_reconcile_permission_and_a_real_bank_ledger(client, superadmin_headers, customer_a_headers, bank):
    assert upload(client, customer_a_headers).status_code == 403
    assert client.get(f"/api/banking/accounts?company={CO}", headers=customer_a_headers).status_code == 403
    r = upload(client, superadmin_headers, bank_ledger="HDFC Bank")
    assert r.status_code == 422 and "not a bank ledger" in r.json()["detail"]
    acc = client.get(f"/api/banking/accounts?company={CO}", headers=superadmin_headers).json()["accounts"]
    assert [a["bank_ledger"] for a in acc] == ["Canara Bank", "Axis Bank"] and acc[0]["balance"] == 30600.0
