"""Balance Sheet: reading Tally's own report, placing groups on a side, the three checks, and the API with its guards.

The four fixtures in fixtures/pnl are real replies from a live Tally Prime (each holds the P&L, the Balance Sheet and the group
tree for 2026-04-01 to 2026-12-31). Demo and PK balance exactly as read. Pratice and TF QA Co do NOT add up as read (they are short
by 49,882.41 and 9,000.00); the screen must say so rather than hide it. Whether Tally's reply leaves a line out for those two
(for example a difference in opening balances) is still to be checked against Tally itself.
"""

from __future__ import annotations

import json
from decimal import Decimal as D
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.app.models import PendingEntry, User
from backend.app.security import create_access_token
from backend.app.services import balance_sheet as bs, tally_gateway

FIX = Path(__file__).parent / "fixtures" / "pnl"
AS_ON, FY = "2026-12-31", "2026-04-01"


def load(name):
    d = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    d["groups"] = [tuple(g) for g in d["groups"]]
    return d


def build(name, **kw):
    d = load(name)
    return bs.build(d["company"], AS_ON, FY, d["bs_xml"], d["pl_xml"], d["groups"], d["books_from"], **kw)


def wrap(*rows):
    """A minimal Tally Balance Sheet reply from (name, main, sub) rows."""
    out = ["<ENVELOPE>"]
    for name, main, sub in rows:
        out.append(f"<BSNAME><DSPACCNAME><DSPDISPNAME>{name}</DSPDISPNAME></DSPACCNAME></BSNAME><BSAMT><BSSUBAMT>{sub}</BSSUBAMT><BSMAINAMT>{main}</BSMAINAMT></BSAMT>")
    out.append("</ENVELOPE>")
    return "".join(out)


def check(r, key):
    return next(c for c in r["checks"] if c["key"] == key)


def labels(rows, level=None):
    return [r["label"] for r in rows if level is None or r["level"] == level]


# ---- real Tally replies ----
@pytest.mark.parametrize("name,total", [("demo_nested", "279534.56"), ("pk_cost_of_sales", "462272.21")])
def test_real_replies_balance_and_pass_all_three_checks(name, total):
    r = build(name)
    assert r["totals"]["liabilities"] == r["totals"]["assets"] == D(total)
    assert [c["ok"] for c in r["checks"]] == [True, True, True], r["checks"]
    assert r["warnings"] == []


@pytest.mark.parametrize("name,short", [("pratice_profit", "49882.41"), ("qa_sales_returns", "9000.00")])
def test_a_reply_that_does_not_add_up_is_flagged_never_hidden(name, short):
    r = build(name)
    assert check(r, "sides")["ok"] is False
    assert abs(r["totals"]["difference"]) == D(short)
    assert any("differ by" in w and "Compare with Tally" in w for w in r["warnings"])
    assert check(r, "profit")["ok"] is True and check(r, "groups")["ok"] is True      # the rest still agrees


def test_a_loss_is_printed_on_the_assets_side_as_tally_does():
    r = build("demo_nested")                                   # Tally: Profit & Loss A/c -60,734.56
    row = next(x for x in r["layout"]["assets"] if x["label"] == "Profit & Loss A/c")
    assert row["amount"] == D("60734.56") and row["tone"] == "bad"
    assert "Profit & Loss A/c" not in labels(r["layout"]["liabilities"])
    assert r["cards"]["net_profit"] == D("-60734.56")


def test_a_profit_is_printed_on_the_liabilities_side():
    r = build("qa_sales_returns")                              # Tally: Profit & Loss A/c +394,020.00
    row = next(x for x in r["layout"]["liabilities"] if x["label"] == "Profit & Loss A/c")
    assert row["amount"] == D("394020.00") and row["tone"] == "good"
    assert r["cards"]["net_profit"] == D("394020.00")


def test_groups_keep_tallys_order_and_lines_sit_under_their_group():
    r = build("pk_cost_of_sales")
    assert labels(r["layout"]["liabilities"], 0) == ["Capital Account", "Loans (Liability)", "Current Liabilities"]
    assert labels(r["layout"]["assets"], 0) == ["Fixed Assets", "Current Assets", "Profit & Loss A/c"]      # PK made a loss: it sits with the assets
    a = r["layout"]["assets"]
    fa = next(i for i, x in enumerate(a) if x["label"] == "Fixed Assets")
    assert [x["label"] for x in a[fa + 1:fa + 4]] == ["Dell PowerEdge Server", "Goods/Services", "LAPTOP"]
    assert a[fa]["amount"] == D("376786.21") and a[fa + 1]["amount"] == D("142500.50")     # an asset is printed positive


def test_sub_groups_are_marked_as_groups_and_ledgers_are_not():
    r = build("pk_cost_of_sales")
    lines = {x["label"]: x for x in r["layout"]["assets"]}
    assert lines["Bank Accounts"]["is_group"] and lines["Sundry Debtors"]["is_group"]
    assert not lines["LAPTOP"]["is_group"]


def test_a_debit_balance_inside_a_liability_group_stays_negative():
    r = build("pk_cost_of_sales")                              # Duties & Taxes is -42,398.39 (a debit) inside Current Liabilities
    lines = {x["label"]: x["amount"] for x in r["layout"]["liabilities"]}
    assert lines["Duties & Taxes"] == D("-42398.39") and lines["Sundry Creditors"] == D("504670.60")
    assert lines["Current Liabilities"] == D("462272.21")


def test_blank_amounts_are_nil_not_errors_and_nil_rows_are_hidden_by_default():
    r = build("demo_nested")
    zero = [x for x in r["layout"]["assets"] if x["zero"]]
    assert zero and all(x["amount"] == 0 for x in zero)
    shown = bs.pick(r["layout"]["assets"])
    assert not any(x["zero"] for x in shown) and len(bs.pick(r["layout"]["assets"], show_zero=True)) == len(r["layout"]["assets"])


def test_condensed_keeps_group_rows_only():
    r = build("pk_cost_of_sales")
    assert {x["level"] for x in bs.pick(r["layout"]["assets"], detailed=False)} == {0}


def test_cards():
    c = build("pk_cost_of_sales")["cards"]
    assert c["assets"] == c["liabilities"] == D("462272.21") and c["has_profit"] is True
    assert c["working_capital"] == D("-227014.00") - D("462272.21")        # current assets (as printed) minus current liabilities


# ---- accounting cases, made up ----
def balanced_xml():
    return wrap(("Capital Account", "10000.00", ""), ("Capital Account Funds", "", "10000.00"), ("Current Liabilities", "2000.00", ""), ("Sundry Creditors", "", "2000.00"),
                ("Profit &amp; Loss A/c", "500.00", ""), ("Fixed Assets", "-8000.00", ""), ("Furniture", "", "-8000.00"),
                ("Current Assets", "-4500.00", ""), ("Sundry Debtors", "", "-1500.00"), ("Bank Accounts", "", "-3000.00"))


def test_made_up_sheet_balances():
    r = bs.build("X", AS_ON, FY, balanced_xml())
    assert r["totals"]["liabilities"] == r["totals"]["assets"] == D("12500.00")
    assert check(r, "sides")["ok"] is True and check(r, "groups")["ok"] is True
    assert check(r, "profit")["ok"] is None                    # no P&L reply to compare with: left open, not guessed


def test_difference_in_opening_balances_gets_its_own_flagged_row():
    xml = balanced_xml().replace("</ENVELOPE>", "") + wrap(("Difference in Opening Balances", "-100.00", "")).replace("<ENVELOPE>", "")
    r = bs.build("X", AS_ON, FY, xml)
    row = next(x for x in r["layout"]["assets"] if x["label"] == "Difference in Opening Balances")
    assert row["amount"] == D("100.00") and row["tone"] == "bad"
    assert any("opening balances" in w for w in r["warnings"])
    assert not any("is not one of Tally's standard" in w for w in r["warnings"])


def test_an_unknown_group_is_shown_and_warned_about():
    xml = balanced_xml().replace("<BSNAME><DSPACCNAME><DSPDISPNAME>Profit", "<BSNAME><DSPACCNAME><DSPDISPNAME>Odd Group</DSPDISPNAME></DSPACCNAME></BSNAME><BSAMT><BSSUBAMT></BSSUBAMT><BSMAINAMT>50.00</BSMAINAMT></BSAMT><BSNAME><DSPACCNAME><DSPDISPNAME>Profit")
    r = bs.build("X", AS_ON, FY, xml)
    assert "Odd Group" in labels(r["layout"]["liabilities"], 0)
    assert any("'Odd Group' is not one of Tally's standard" in w for w in r["warnings"])


def test_a_group_total_that_differs_from_its_lines_is_flagged():
    xml = balanced_xml().replace("<BSSUBAMT>-1500.00</BSSUBAMT>", "<BSSUBAMT>-1400.00</BSSUBAMT>")
    r = bs.build("X", AS_ON, FY, xml)
    assert check(r, "groups")["ok"] is False and "Current Assets" in check(r, "groups")["detail"]


def test_sides_that_differ_are_flagged_with_the_amount():
    xml = balanced_xml().replace("<BSMAINAMT>2000.00</BSMAINAMT>", "<BSMAINAMT>2050.00</BSMAINAMT>").replace("<BSSUBAMT>2000.00</BSSUBAMT>", "<BSSUBAMT>2050.00</BSSUBAMT>")
    r = bs.build("X", AS_ON, FY, xml)
    c = check(r, "sides")
    assert c["ok"] is False and "difference 50.00" in c["detail"]


def test_profit_is_not_checked_when_the_books_began_in_an_earlier_year():
    d = load("demo_nested")
    r = bs.build(d["company"], "2027-03-31", "2026-04-01", d["bs_xml"], d["pl_xml"], d["groups"], "2025-04-01")
    assert check(r, "profit")["ok"] is None and "earlier year" in check(r, "profit")["detail"]


def test_a_profit_that_differs_from_the_profit_and_loss_is_flagged():
    d = load("pk_cost_of_sales")
    r = bs.build(d["company"], AS_ON, FY, d["bs_xml"].replace("-312500.00", "-300000.00"), d["pl_xml"], d["groups"], d["books_from"])
    assert check(r, "profit")["ok"] is False and any("differs from the Profit & Loss" in w for w in r["warnings"])


def test_an_unreadable_profit_and_loss_reply_leaves_the_check_open():
    d = load("pk_cost_of_sales")
    r = bs.build(d["company"], AS_ON, FY, d["bs_xml"], "<html>", d["groups"], d["books_from"])
    assert check(r, "profit")["ok"] is None


def test_financial_year_start():
    assert bs.fy_start("2026-12-31") == "2026-04-01"
    assert bs.fy_start("2027-03-31") == "2026-04-01"
    assert bs.fy_start("2027-04-01") == "2027-04-01"


def test_to_json_turns_money_into_numbers():
    j = bs.to_json(build("pk_cost_of_sales"))
    assert j["totals"]["assets"] == 462272.21 and isinstance(j["layout"]["assets"][0]["amount"], float)


# ---- API ----
@pytest.fixture
def api(client, monkeypatch, TestingSessionLocal):
    d = load("demo_nested")
    calls = []
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)

    def fake(company, f, t):
        calls.append((company, f, t))
        return {"pl_xml": d["pl_xml"], "bs_xml": d["bs_xml"], "groups": d["groups"], "books_from": "2026-04-01"}
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data", fake)
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        if not db.query(User).filter(User.username == "qa_bs_user").first():
            db.add(User(username="qa_bs_user", password_hash="x", role="customer", full_name="R", assigned_companies="QA_Company_A",
                        permissions="reports", is_active=1, created_by="t"))
        db.commit()
    client.calls = calls
    return client


Q = "company=Demo&as_on=2026-12-31"


def test_api_returns_the_balance_sheet(api, superadmin_headers):
    r = api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["totals"]["liabilities"] == j["totals"]["assets"] == 279534.56
    assert [c["ok"] for c in j["checks"]] == [True, True, True] and j["pending_count"] == 0
    assert j["as_on"] == "2026-12-31" and j["fy_from"] == "2026-04-01"
    assert api.calls[-1] == ("Demo", "2026-04-01", "2026-12-31")


def test_api_needs_the_reports_permission(api, customer_a_headers):
    assert api.get(f"/api/reports/balance-sheet?{Q}", headers=customer_a_headers).status_code == 403
    assert api.get(f"/api/reports/balance-sheet?{Q}").status_code in (401, 403)


def test_api_keeps_to_the_users_companies(api):
    h = {"Authorization": "Bearer " + create_access_token({"sub": "qa_bs_user", "role": "customer", "permissions": ["reports"],
                                                          "assigned_companies": ["QA_Company_A"], "must_change_password": False, "full_name": "R"})}
    assert api.get(f"/api/reports/balance-sheet?{Q}", headers=h).status_code == 403
    assert api.get("/api/reports/balance-sheet?company=QA_Company_A&as_on=2026-12-31", headers=h).status_code == 200


def test_api_rejects_a_bad_date(api, superadmin_headers):
    r = api.get("/api/reports/balance-sheet?company=Demo&as_on=notadate", headers=superadmin_headers)
    assert r.status_code == 422 and "valid date" in r.json()["detail"]


def test_api_refuses_a_date_before_the_books_begin(api, superadmin_headers):
    r = api.get("/api/reports/balance-sheet?company=Demo&as_on=2026-01-31", headers=superadmin_headers)
    assert r.status_code == 422 and "begin on 2026-04-01" in r.json()["detail"]


def test_api_starts_a_part_year_company_from_its_books(api, superadmin_headers, monkeypatch):
    d = load("demo_nested")
    calls = []

    def fake(company, f, t):
        calls.append(f)
        return {"pl_xml": d["pl_xml"], "bs_xml": d["bs_xml"], "groups": d["groups"], "books_from": "2026-07-01"}
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data", fake)
    r = api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers)
    assert r.status_code == 200 and calls == ["2026-04-01", "2026-07-01"] and r.json()["fy_from"] == "2026-07-01"


def test_api_counts_unposted_entries(api, superadmin_headers, TestingSessionLocal):
    with TestingSessionLocal() as db:
        for i, (kind, status) in enumerate([("bill", "waiting"), ("invoice", "failed"), ("payment", "waiting"), ("bill", "posted")]):
            db.add(PendingEntry(id=f"B{i}", kind=kind, company="Demo", payload="{}", status=status, tally_host="h", tally_port=9000,
                                created_by="x", created_role="admin"))
        db.commit()
    assert api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers).json()["pending_count"] == 2


def test_api_tally_offline_is_503(api, superadmin_headers, monkeypatch):
    def off():
        raise HTTPException(503, "Tally Prime is offline")
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", off)
    assert api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers).status_code == 503


def test_api_unreadable_reply_is_502(api, superadmin_headers, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data", lambda c, f, t: {"pl_xml": "", "bs_xml": "<html>", "groups": [], "books_from": ""})
    assert api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers).status_code == 502


# ---- against the real Tally (opt-in: --live-tally, company from TALLYFLOW_TEST_COMPANY) ----
@pytest.mark.live_tally
def test_live_balance_sheet_balances(client, superadmin_headers):
    import os
    company = os.environ.get("TALLYFLOW_TEST_COMPANY", "Demo")
    r = client.get(f"/api/reports/balance-sheet?company={company}&as_on=2026-12-31", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["checks"][0]["ok"], j["checks"][0]
    assert j["checks"][2]["ok"], j["checks"][2]


# ---- Tally's 'Difference in opening balances' (its export leaves the line out) ----
TB = Path(__file__).parent / "fixtures" / "tb"


def build_tb(opening_diff=None):
    d = json.loads((TB / "Pratice_pl.json").read_text(encoding="utf-8"))
    return bs.build("Pratice", AS_ON, FY, d["bs_xml"], d["pl_xml"], [tuple(g) for g in d["groups"]], d["books_from"], 0, opening_diff)


def test_the_opening_difference_is_added_on_its_own_when_it_explains_the_gap():
    r = build_tb(D("49882.41"))                                   # Debits more than Credits before the books begin
    assert r["totals"]["liabilities"] == r["totals"]["assets"] == D("568713.14") and r["totals"]["difference"] == 0
    row = next(x for x in r["layout"]["liabilities"] if x["label"] == "Difference in Opening Balances")
    assert row["amount"] == D("49882.41") and row["tone"] == "warn"
    assert check(r, "sides")["ok"] is True and "opening balances" in check(r, "sides")["detail"]
    assert r["opening_difference"] == {"amount": D("49882.41"), "explained": True}
    assert [c["ok"] for c in r["checks"]] == [True, True, True]
    assert any("difference in opening balances" in w for w in r["warnings"])


def test_a_gap_that_the_opening_difference_does_not_explain_stays_red():
    for od in (None, D("-49882.41"), D("1000.00"), D("0")):
        r = build_tb(od)
        assert check(r, "sides")["ok"] is False and r["opening_difference"] is None, od
        assert any("differ by" in w for w in r["warnings"])


def test_a_balanced_sheet_ignores_the_opening_difference():
    d = load("demo_nested")
    r = bs.build(d["company"], AS_ON, FY, d["bs_xml"], d["pl_xml"], d["groups"], d["books_from"], 0, D("49882.41"))
    assert r["opening_difference"] is None and check(r, "sides")["ok"] is True
    assert "Difference in Opening Balances" not in labels(r["layout"]["liabilities"]) + labels(r["layout"]["assets"])


def test_api_explains_the_opening_difference_from_the_trial_balance_before_the_books(api, superadmin_headers, monkeypatch):
    d = json.loads((TB / "Pratice_pl.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data",
                        lambda c, f, t: {"pl_xml": d["pl_xml"], "bs_xml": d["bs_xml"], "groups": [tuple(g) for g in d["groups"]], "books_from": "2026-04-01"})
    calls = []

    def pre(company, f, t):
        calls.append((f, t))
        return (TB / "Pratice_pre.xml").read_text(encoding="utf-8")
    monkeypatch.setattr(tally_gateway, "fetch_trial_balance_xml", pre)
    j = api.get("/api/reports/balance-sheet?company=Pratice&as_on=2026-12-31", headers=superadmin_headers).json()
    assert j["totals"]["liabilities"] == j["totals"]["assets"] and j["opening_difference"]["amount"] == 49882.41
    assert calls == [("2025-03-31", "2026-03-31")]


def test_api_does_not_ask_for_the_reading_before_the_books_when_the_sheet_balances(api, superadmin_headers, monkeypatch):
    calls = []
    monkeypatch.setattr(tally_gateway, "fetch_trial_balance_xml", lambda c, f, t: calls.append((f, t)) or "")
    assert api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers).status_code == 200
    assert calls == []


# ---- Excel and PDF downloads ----
def _xl(b):
    import io
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(b))


def test_excel_has_both_sides_with_real_numbers_and_the_checks(api, superadmin_headers):
    r = api.get(f"/api/reports/balance-sheet?{Q}&format=xlsx", headers=superadmin_headers)
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    assert "Balance_Sheet_Demo_2026-12-31.xlsx" in r.headers["content-disposition"]
    wb = _xl(r.content)
    assert wb.sheetnames == ["Balance Sheet", "Checks"]
    rows = [[c.value for c in row] for row in wb["Balance Sheet"].iter_rows()]
    total = next(x for x in rows if x[0] == "Total")
    assert isinstance(total[1], float) and total[1] == total[3]                       # both sides equal, numbers not text
    j = api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers).json()
    assert total[1] == j["totals"]["liabilities"] and total[3] == j["totals"]["assets"]
    ck = [[c.value for c in row] for row in wb["Checks"].iter_rows(min_row=2)]
    assert [x[1] for x in ck] == ["OK", "OK", "OK"]


def test_excel_condensed_drops_the_ledger_lines_and_zero_switch_adds_nil_ones(api, superadmin_headers):
    def lines(extra):
        wb = _xl(api.get(f"/api/reports/balance-sheet?{Q}&format=xlsx{extra}", headers=superadmin_headers).content)
        return wb["Balance Sheet"].max_row
    assert lines("&detail=condensed") < lines("") <= lines("&show_zero=true")


def test_excel_shows_the_explained_opening_difference(client, superadmin_headers, monkeypatch):
    d = json.loads((TB / "Pratice_pl.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data",
                        lambda c, f, t: {"pl_xml": d["pl_xml"], "bs_xml": d["bs_xml"], "groups": [tuple(g) for g in d["groups"]], "books_from": "2026-04-01"})
    monkeypatch.setattr(tally_gateway, "fetch_trial_balance_xml", lambda c, f, t: (TB / "Pratice_pre.xml").read_text(encoding="utf-8"))
    wb = _xl(client.get("/api/reports/balance-sheet?company=Pratice&as_on=2026-12-31&format=xlsx", headers=superadmin_headers).content)
    cells = [c.value for row in wb["Balance Sheet"].iter_rows() for c in row]
    assert "Difference in Opening Balances" in cells and 49882.41 in cells
    assert any(isinstance(v, str) and "difference in opening balances" in v.lower() for v in cells)      # the note under the title


def test_pdf_is_landscape_and_holds_the_title(api, superadmin_headers):
    pdfium = pytest.importorskip("pypdfium2")
    r = api.get(f"/api/reports/balance-sheet?{Q}&format=pdf", headers=superadmin_headers)
    assert r.status_code == 200 and r.content[:5] == b"%PDF-" and 'Balance_Sheet_Demo_2026-12-31.pdf' in r.headers["content-disposition"]
    page = pdfium.PdfDocument(r.content)[0]
    assert page.get_width() > page.get_height()
    text = page.get_textpage().get_text_range()
    assert "Balance Sheet" in text and "Liabilities" in text and "Assets" in text and "Both sides equal" in text


def test_download_needs_the_reports_permission_and_a_valid_format(api, superadmin_headers):
    assert api.get(f"/api/reports/balance-sheet?{Q}&format=docx", headers=superadmin_headers).status_code == 422
    assert api.get(f"/api/reports/balance-sheet?{Q}&format=pdf").status_code in (401, 403)


# ---- click-through: which lines open their vouchers ----
def _rows(r):
    return r["layout"]["liabilities"] + r["layout"]["assets"]


def test_groups_and_ledger_lines_can_be_opened_for_their_vouchers():
    d = load("demo_nested")
    r = bs.build(d["company"], AS_ON, FY, d["bs_xml"], d["pl_xml"], d["groups"], d["books_from"], 0)
    heads = [x for x in _rows(r) if x["level"] == 0 and x["drill"]]
    assert heads and all(x["drill"] == x["label"] for x in heads)
    fixed = next(x for x in _rows(r) if x["label"] == "Fixed Assets")
    assert fixed["drill"] == "Fixed Assets"
    lines = [x for x in _rows(r) if x["level"] == 1 and x["label"].lower() not in bs.NO_DRILL]
    assert lines and all(x["drill"] == x["label"] for x in lines)


def test_lines_that_are_not_built_from_vouchers_cannot_be_opened():
    d = load("demo_nested")
    r = bs.build(d["company"], AS_ON, FY, d["bs_xml"], d["pl_xml"], d["groups"], d["books_from"], 0)
    for x in _rows(r):
        if x["label"].lower() in ("profit & loss a/c", "closing stock"):
            assert not x["drill"], x
    r = build_tb(D("49882.41"))
    diff = next(x for x in _rows(r) if x["label"] == "Difference in Opening Balances")
    assert not diff["drill"]


def test_api_rows_carry_the_drill_name(api, superadmin_headers):
    j = api.get(f"/api/reports/balance-sheet?{Q}", headers=superadmin_headers).json()
    assert any(x["drill"] for x in j["layout"]["assets"]) and j["fy_from"] and j["as_on"] == "2026-12-31"
