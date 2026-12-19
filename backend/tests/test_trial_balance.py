"""Trial Balance: reading Tally's own report (real replies saved in fixtures/tb), the checks, and the API with its guards."""

from __future__ import annotations

import json
from decimal import Decimal as D
from pathlib import Path

import pytest

from backend.app.models import PendingEntry
from backend.app.services import tally_gateway, trial_balance as tb

FIX = Path(__file__).parent / "fixtures" / "tb"
FROM, TO = "2026-04-01", "2026-12-31"


def load(name):
    d = json.loads((FIX / f"{name}_pl.json").read_text(encoding="utf-8"))
    d["groups"] = [tuple(g) for g in d["groups"]]
    d["tb"] = (FIX / f"{name}.xml").read_text(encoding="utf-8")
    d["pre"] = (FIX / "Pratice_pre.xml").read_text(encoding="utf-8") if name == "Pratice" else ""
    return d


def build(name, **kw):
    d = load(name)
    return tb.build(name, FROM, TO, d["tb"], d["groups"], d["books_from"], d["pre"], d["pl_xml"], d["bs_xml"], **kw)


@pytest.mark.parametrize("name,total", [("Demo", "230200.00"), ("PK", "808970.60")])
def test_real_replies_balance_and_pass_every_check(name, total):
    r = build(name)
    assert r["totals"]["debit"] == r["totals"]["credit"] == D(total)
    c = r["checks"]
    assert c["balanced"]["ok"] and c["groups"]["ok"] and c["profit"]["checked"] and c["profit"]["match"], c
    assert r["warnings"] == [] and r["extra"] is None


def test_the_opening_difference_tallys_export_leaves_out_is_shown_on_its_own():
    r = build("Pratice")                                              # Dr is more than Cr by 49,882.41, the same amount as before the books begin
    assert r["extra"]["name"] == "Difference in opening balances" and r["extra"]["explained"] is True
    assert r["extra"]["cr"] == D("49882.41") and r["extra"]["dr"] == 0
    assert r["totals"]["debit"] == r["totals"]["credit"] and r["cards"]["difference"] == 0
    assert r["checks"]["balanced"]["ok"] and r["warnings"] == []


def test_an_unexplained_difference_is_a_red_warning_never_hidden():
    d = load("Pratice")
    r = tb.build("Pratice", FROM, TO, d["tb"], d["groups"], d["books_from"], "", d["pl_xml"], d["bs_xml"])     # no 'before the books' reading to explain it
    assert r["checks"]["balanced"]["ok"] is False and r["extra"]["explained"] is False
    assert r["cards"]["difference"] == D("49882.41")
    assert any("differ by" in w and "Compare with Tally" in w for w in r["warnings"])


def test_amounts_are_exact_paise_and_debits_and_credits_are_positive():
    r = build("PK")
    cl = next(g for g in r["groups"] if g["name"] == "Current Liabilities")
    assert cl["dr"] == D("85184.39") and cl["cr"] == D("547456.60")


def test_groups_hold_what_is_listed_under_them_and_sub_groups_are_marked():
    r = build("Pratice")
    ca = next(g for g in r["groups"] if g["name"] == "Current Assets")
    assert [(c["name"], c["is_group"]) for c in ca["children"]] == [("Sundry Debtors", True), ("Bank Accounts", True)]
    fa = next(g for g in build("Demo")["groups"] if g["name"] == "Fixed Assets")
    assert all(c["is_group"] is False for c in fa["children"]) and len(fa["children"]) == 5


def test_a_group_that_differs_from_its_lines_fails_the_check():
    d = load("Demo")
    bad = d["tb"].replace("<DSPCLDRAMTA>-180000.00</DSPCLDRAMTA>", "<DSPCLDRAMTA>-170000.00</DSPCLDRAMTA>")
    r = tb.build("Demo", FROM, TO, bad, d["groups"], d["books_from"])
    assert r["checks"]["groups"]["ok"] is False and r["checks"]["groups"]["bad"] == ["Fixed Assets"]


def test_profit_check_is_not_compared_when_stock_is_valued(monkeypatch):
    d = load("Demo")
    real = tb.pl.build

    def with_stock(*a, **k):
        p = real(*a, **k)
        p["sections"]["closing_stock"]["amount"] = D("5000.00")
        return p
    monkeypatch.setattr(tb.pl, "build", with_stock)
    r = tb.build("Demo", FROM, TO, d["tb"], d["groups"], d["books_from"], "", d["pl_xml"], d["bs_xml"])
    p = r["checks"]["profit"]
    assert p["checked"] is False and "stock" in p["reason"]
    assert r["cards"]["profit"] == D("-38500.00")


def test_profit_check_without_a_pl_reading_is_not_compared():
    d = load("Demo")
    r = tb.build("Demo", FROM, TO, d["tb"], d["groups"], d["books_from"])
    assert r["checks"]["profit"]["checked"] is False and r["checks"]["profit"]["reason"]


def test_to_json_has_plain_numbers():
    j = tb.to_json(build("Demo"))
    assert j["totals"]["debit"] == 230200.0 and isinstance(j["groups"][0]["dr"], float)
    json.dumps(j)


# ---- API ----
@pytest.fixture
def api(client, monkeypatch, TestingSessionLocal):
    d = load("Pratice")
    calls = []
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data",
                        lambda c, f, t: {"pl_xml": d["pl_xml"], "bs_xml": d["bs_xml"], "groups": d["groups"], "books_from": "2026-04-01"})

    def fake_tb(company, f, t):
        calls.append((f, t))
        return d["pre"] if t < "2026-04-01" else d["tb"]
    monkeypatch.setattr(tally_gateway, "fetch_trial_balance_xml", fake_tb)
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        db.commit()
    client.calls = calls
    return client


Q = f"company=Pratice&date_from={FROM}&date_to={TO}"


def test_api_returns_the_trial_balance_and_explains_the_opening_difference(api, superadmin_headers):
    r = api.get(f"/api/reports/trial-balance?{Q}", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["totals"]["debit"] == j["totals"]["credit"] and j["extra"]["explained"] is True
    assert j["checks"]["profit"]["match"] is True
    assert api.calls[0] == (FROM, TO) and api.calls[1][1] == "2026-03-31"          # the reading before the books begin


def test_api_needs_the_reports_permission(api, customer_a_headers):
    assert api.get(f"/api/reports/trial-balance?{Q}", headers=customer_a_headers).status_code == 403
    assert api.get(f"/api/reports/trial-balance?{Q}").status_code in (401, 403)


def test_api_counts_unposted_entries(api, superadmin_headers, TestingSessionLocal):
    with TestingSessionLocal() as db:
        for i, (kind, status) in enumerate([("bill", "waiting"), ("invoice", "failed"), ("payment", "waiting"), ("bill", "posted")]):
            db.add(PendingEntry(id=f"T{i}", kind=kind, company="Pratice", payload="{}", status=status, tally_host="h", tally_port=9000,
                                created_by="x", created_role="admin"))
        db.commit()
    assert api.get(f"/api/reports/trial-balance?{Q}", headers=superadmin_headers).json()["pending_count"] == 2


def test_api_tally_offline_is_503(api, superadmin_headers, monkeypatch):
    from fastapi import HTTPException

    def off():
        raise HTTPException(status_code=503, detail="Tally Prime is offline.")
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", off)
    assert api.get(f"/api/reports/trial-balance?{Q}", headers=superadmin_headers).status_code == 503


def test_api_unreadable_reply_is_502(api, superadmin_headers, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_trial_balance_xml", lambda c, f, t: "<html>")
    assert api.get(f"/api/reports/trial-balance?{Q}", headers=superadmin_headers).status_code == 502


def test_api_a_period_before_the_books_is_clamped_or_refused(api, superadmin_headers):
    r = api.get("/api/reports/trial-balance?company=Pratice&date_from=2025-04-01&date_to=2026-03-31", headers=superadmin_headers)
    assert r.status_code == 422 and "begin on 2026-04-01" in r.json()["detail"]


@pytest.mark.live_tally
def test_live_trial_balance_checks(client, superadmin_headers):
    import os
    company = os.environ.get("TALLYFLOW_TEST_COMPANY", "Demo")
    r = client.get(f"/api/reports/trial-balance?company={company}&date_from={FROM}&date_to={TO}", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    c = r.json()["checks"]
    assert c["balanced"]["ok"] and c["groups"]["ok"], c
    r = client.get(f"/api/reports/trial-balance?company={company}&date_from={FROM}&date_to={TO}&view=full", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    f = r.json()["full"]["checks"]
    assert f["movement"]["ok"] and f["opening"]["ok"], f
    for fmt in ("xlsx", "pdf"):                                                        # the downloads, from the real reply
        d = client.get(f"/api/reports/trial-balance?company={company}&date_from={FROM}&date_to={TO}&view=full&format={fmt}", headers=superadmin_headers)
        assert d.status_code == 200 and len(d.content) > 1000, (fmt, d.text[:200])


# ---- Full CA view: Opening | Transactions | Closing ----
def vouchers(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def full(name="Demo", ledger_parents=None):
    d = load(name)
    r = tb.build(name, FROM, TO, d["tb"], d["groups"], d["books_from"], d["pre"], d["pl_xml"], d["bs_xml"])
    lp = ledger_parents if ledger_parents is not None else vouchers(f"{name}_parents.json")
    return tb.add_full(r, vouchers(f"{name}_vouchers.json"), lp, d["groups"])


@pytest.mark.parametrize("name", ["Demo", "PK", "Pratice"])
def test_full_view_real_data_passes_its_checks_and_balances_in_every_pair(name):
    f = full(name)["full"]
    t = f["totals"]
    assert t["opening"]["dr"] == t["opening"]["cr"] and t["mov"]["dr"] == t["mov"]["cr"] and t["closing"]["dr"] == t["closing"]["cr"]
    assert f["checks"]["movement"]["ok"] and f["checks"]["opening"]["ok"], f["checks"]


def test_every_line_closes_as_opening_plus_debit_less_credit():
    for g in full("Pratice")["full"]["groups"]:
        for r in [g] + g["children"]:
            net = lambda p: p["dr"] - p["cr"]
            assert net(r["closing"]) == net(r["opening"]) + r["mov_dr"] - r["mov_cr"], r["name"]


def test_demo_transactions_match_the_vouchers():
    r = full("Demo")["full"]
    assert r["totals"]["mov"]["dr"] == D("460700.00")
    sales = next(g for g in r["groups"] if g["name"] == "Sales Accounts")
    assert sales["mov_cr"] == D("5000.00") and sales["opening"] == {"dr": 0, "cr": 0}      # a nominal account starts nil


def test_the_opening_difference_stays_in_opening_and_closing_only():
    f = full("Pratice")["full"]
    assert f["extra"]["name"] == "Difference in opening balances" and f["extra"]["mov_dr"] == 0 and f["extra"]["mov_cr"] == 0
    assert f["extra"]["opening"] == f["extra"]["closing"]


def test_a_voucher_ledger_in_no_group_is_flagged():
    d = load("Demo")
    r = tb.build("Demo", FROM, TO, d["tb"], d["groups"], d["books_from"])
    lp = vouchers("Demo_parents.json")
    some = next(k for k, v in lp.items() if v == "Bank Accounts")
    lp = {k: v for k, v in lp.items() if k != some}                         # forget where one ledger belongs
    tb.add_full(r, vouchers("Demo_vouchers.json"), lp, d["groups"])
    assert r["full"]["checks"]["movement"]["ok"] is False and r["full"]["checks"]["movement"]["unplaced"]
    assert any("none of the groups" in w for w in r["warnings"])


def test_mid_year_period_has_the_profit_and_loss_row_and_opening_agrees_with_tally():
    d = load("Pratice")
    x = (FIX / "Pratice_q3.xml").read_text(encoding="utf-8")
    r = tb.build("Pratice", "2026-10-01", "2026-12-31", x, d["groups"], d["books_from"], d["pre"])
    assert [g["name"] for g in r["groups"]][-1] == "Profit & Loss A/c"                 # Tally's result before the period: a row of its own
    assert r["checks"]["balanced"]["ok"] and r["checks"]["groups"]["ok"] and r["warnings"] == []
    tb.add_full(r, vouchers("Pratice_q3_vouchers.json"), vouchers("Pratice_parents.json"), d["groups"], (FIX / "Pratice_prior.xml").read_text(encoding="utf-8"))
    o = r["full"]["checks"]["opening"]
    assert o["ok"] and o["against_tally"] is True
    pl_row = next(g for g in r["full"]["groups"] if g["name"] == "Profit & Loss A/c")
    assert pl_row["opening"]["dr"] == D("326223.06")


def test_opening_that_differs_from_tallys_balance_the_day_before_is_flagged():
    d = load("Pratice")
    x = (FIX / "Pratice_q3.xml").read_text(encoding="utf-8")
    r = tb.build("Pratice", "2026-10-01", "2026-12-31", x, d["groups"], d["books_from"], d["pre"])
    prior = (FIX / "Pratice_prior.xml").read_text(encoding="utf-8").replace("<DSPCLDRAMTA>-231782.14</DSPCLDRAMTA>", "<DSPCLDRAMTA>-231000.00</DSPCLDRAMTA>")
    tb.add_full(r, vouchers("Pratice_q3_vouchers.json"), vouchers("Pratice_parents.json"), d["groups"], prior)
    assert r["full"]["checks"]["opening"]["ok"] is False and "Current Assets" in r["full"]["checks"]["opening"]["differs_from_tally"]


def test_api_full_view_adds_the_full_block_and_closing_view_does_not(api, superadmin_headers, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_gst_vouchers", lambda c, f, t: vouchers("Pratice_vouchers.json"))
    monkeypatch.setattr(tally_gateway, "fetch_ledger_parents", lambda c: vouchers("Pratice_parents.json"))
    assert "full" not in api.get(f"/api/reports/trial-balance?{Q}", headers=superadmin_headers).json()
    j = api.get(f"/api/reports/trial-balance?{Q}&view=full", headers=superadmin_headers).json()
    assert j["full"]["checks"]["movement"]["ok"] and j["full"]["totals"]["closing"]["dr"] == j["full"]["totals"]["closing"]["cr"]
    assert api.get(f"/api/reports/trial-balance?{Q}&view=nope", headers=superadmin_headers).status_code == 422


def test_api_full_view_tally_offline_is_503(api, superadmin_headers, monkeypatch):
    def off(c, f, t):
        raise ConnectionError("x")
    monkeypatch.setattr(tally_gateway, "fetch_gst_vouchers", off)
    monkeypatch.setattr(tally_gateway, "fetch_ledger_parents", lambda c: {})
    assert api.get(f"/api/reports/trial-balance?{Q}&view=full", headers=superadmin_headers).status_code == 503


# ---- Excel and PDF ----
def _xl(b):
    import io
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(b))


@pytest.fixture
def fullapi(api, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_gst_vouchers", lambda c, f, t: vouchers("Pratice_vouchers.json"))
    monkeypatch.setattr(tally_gateway, "fetch_ledger_parents", lambda c: vouchers("Pratice_parents.json"))
    return api


def test_excel_closing_view_has_real_numbers_and_the_three_sheets(fullapi, superadmin_headers):
    r = fullapi.get(f"/api/reports/trial-balance?{Q}&format=xlsx", headers=superadmin_headers)
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    assert "Trial_Balance_Pratice_2026-04-01_2026-12-31.xlsx" in r.headers["content-disposition"]
    wb = _xl(r.content)
    assert wb.sheetnames == ["Trial Balance", "Ledger-wise", "Checks"]
    ws = wb["Trial Balance"]
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    total = next(x for x in rows if x[0] == "Grand Total")
    assert isinstance(total[1], float) and total[1] == total[2]                       # real numbers, and Debit = Credit
    assert any(x[0] == "Difference in opening balances" and x[2] == 49882.41 for x in rows)
    assert [c.value for c in wb["Checks"]["B"]][1:4] == ["OK", "OK", "OK"]


def test_excel_full_view_has_six_amount_columns_that_balance_in_pairs(fullapi, superadmin_headers):
    wb = _xl(fullapi.get(f"/api/reports/trial-balance?{Q}&format=xlsx&view=full", headers=superadmin_headers).content)
    rows = [[c.value for c in row] for row in wb["Trial Balance"].iter_rows()]
    hdr = next(x for x in rows if x[0] == "Particulars")
    assert hdr[1:] == ["Opening Dr", "Opening Cr", "Transactions Dr", "Transactions Cr", "Closing Dr", "Closing Cr"]
    t = next(x for x in rows if x[0] == "Grand Total")
    assert t[1] == t[2] and t[3] == t[4] and t[5] == t[6] and t[3] > 0
    assert len(list(wb["Checks"].iter_rows())) == 6                                      # header + five checks


def test_excel_ledger_wise_lists_every_line_with_its_group_and_condensed_drops_them(fullapi, superadmin_headers):
    wb = _xl(fullapi.get(f"/api/reports/trial-balance?{Q}&format=xlsx&detail=condensed", headers=superadmin_headers).content)
    lw = [[c.value for c in row] for row in wb["Ledger-wise"].iter_rows()][1:]
    assert ["Indirect Expenses", "Rent"] in [x[:2] for x in lw]
    main = [x[0] for x in [[c.value for c in row] for row in wb["Trial Balance"].iter_rows()]]
    assert "Rent" not in main and "Indirect Expenses" in main


def test_pdf_is_portrait_for_closing_and_landscape_for_full(fullapi, superadmin_headers):
    pdfium = pytest.importorskip("pypdfium2")
    a = fullapi.get(f"/api/reports/trial-balance?{Q}&format=pdf", headers=superadmin_headers)
    assert a.status_code == 200 and a.content.startswith(b"%PDF")
    p = pdfium.PdfDocument(a.content)[0]
    assert p.get_width() < p.get_height()
    txt = p.get_textpage().get_text_range()
    assert "Trial Balance" in txt and "Difference in opening balances" in txt and "Checks" in txt
    q = pdfium.PdfDocument(fullapi.get(f"/api/reports/trial-balance?{Q}&format=pdf&view=full", headers=superadmin_headers).content)[0]
    assert q.get_width() > q.get_height() and "Transactions" in q.get_textpage().get_text_range()


def test_downloads_need_the_permission(api, customer_a_headers):
    assert api.get(f"/api/reports/trial-balance?{Q}&format=pdf", headers=customer_a_headers).status_code == 403
    assert api.get(f"/api/reports/trial-balance?{Q}&format=csv").status_code in (401, 403, 422)


def test_full_view_stays_fast_with_fifty_thousand_vouchers():
    """A big company: the Full view only adds up the vouchers once, so it must not slow down with their number."""
    import time
    d = load("Pratice")
    base = vouchers("Pratice_vouchers.json")
    big = [dict(base[i % len(base)], number=str(i)) for i in range(50_000)]
    r = tb.build("Pratice", FROM, TO, d["tb"], d["groups"], d["books_from"])
    t0 = time.perf_counter()
    tb.add_full(r, big, vouchers("Pratice_parents.json"), d["groups"])
    took = time.perf_counter() - t0
    assert took < 5, f"Full view took {took:.1f}s for 50,000 vouchers"
    assert r["full"]["checks"]["movement"]["ok"] is not None


def test_groups_inside_groups_are_not_counted_twice():
    """A big company has groups inside sub-groups. Tally lists them one after another under the main group; each line adds up
    only to the group it sits in, so the 'group equals its lines' check must stay green."""
    groups = [("Current Assets", "Primary"), ("Sundry Debtors", "Current Assets"), ("Region 1", "Sundry Debtors"), ("Region 2", "Sundry Debtors"),
              ("Bank Accounts", "Current Assets"), ("Capital Account", "Primary")]

    def row(n, dr="", cr=""):
        return (f"<DSPACCNAME><DSPDISPNAME>{n}</DSPDISPNAME></DSPACCNAME><DSPACCINFO><DSPCLDRAMT><DSPCLDRAMTA>{dr}</DSPCLDRAMTA></DSPCLDRAMT>"
                f"<DSPCLCRAMT><DSPCLCRAMTA>{cr}</DSPCLCRAMTA></DSPCLCRAMT></DSPACCINFO>")
    xml = "<ENVELOPE>" + row("Current Assets", "-1000.00") + row("Sundry Debtors", "-700.00") + row("Region 1", "-400.00") + row("Region 2", "-300.00") \
        + row("Bank Accounts", "-300.00") + row("Capital Account", "", "1000.00") + "</ENVELOPE>"
    r = tb.build("Big", FROM, TO, xml, groups, "2026-04-01")
    assert r["checks"]["groups"] == {"ok": True, "bad": []}
    # and a group that really does not equal its direct lines is still caught
    bad = xml.replace("<DSPCLDRAMTA>-300.00</DSPCLDRAMTA></DSPCLDRAMT><DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT></DSPACCINFO><DSPACCNAME><DSPDISPNAME>Capital", "<DSPCLDRAMTA>-250.00</DSPCLDRAMTA></DSPCLDRAMT><DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT></DSPACCINFO><DSPACCNAME><DSPDISPNAME>Capital")
    assert tb.build("Big", FROM, TO, bad, groups, "2026-04-01")["checks"]["groups"]["bad"] == ["Current Assets"]
