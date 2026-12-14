"""Profit & Loss A/c: parsing Tally's own report, the two lines Tally leaves out, the API and its guards.

The four fixtures in fixtures/pnl are real replies from a live Tally Prime (P&L, Balance Sheet, group tree). Each expected
nett profit below equals the 'Profit & Loss A/c' line of that company's Tally Balance Sheet.
"""

from __future__ import annotations

import json
from decimal import Decimal as D
from pathlib import Path

import pytest

from backend.app.security import create_access_token
from backend.app.models import PendingEntry, User
from backend.app.services import profit_loss as pl, tally_gateway

FIX = Path(__file__).parent / "fixtures" / "pnl"


def load(name):
    d = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    d["groups"] = [tuple(g) for g in d["groups"]]
    return d


def build(name, **kw):
    d = load(name)
    return pl.build(d["company"], d["period"][0], d["period"][1], d["pl_xml"], d["groups"], d["bs_xml"], d["books_from"], **kw)


def wrap(*rows):
    """A minimal Tally reply: ('G', name, plsub, bsmain) group rows and ('L', name, amount) lines."""
    out = ["<ENVELOPE>"]
    for r in rows:
        if r[0] == "G":
            out.append(f"<DSPACCNAME><DSPDISPNAME>{r[1]}</DSPDISPNAME></DSPACCNAME><PLAMT><PLSUBAMT>{r[2]}</PLSUBAMT><BSMAINAMT>{r[3]}</BSMAINAMT></PLAMT>")
        else:
            out.append(f"<BSNAME><DSPACCNAME><DSPDISPNAME>{r[1]}</DSPDISPNAME></DSPACCNAME></BSNAME><BSAMT><BSSUBAMT>{r[2]}</BSSUBAMT><BSMAINAMT></BSMAINAMT></BSAMT>")
    out.append("</ENVELOPE>")
    return "".join(out)


def sides_balance(r):
    t, p = r["trading"], r["profit_loss"]
    s = r["sections"]
    dr_t = sum((s[k]["amount"] for k in ("opening_stock", "purchase", "direct_expense")), D(0)) + (t["gross"] if t["gross"] > 0 else 0)
    cr_t = sum((s[k]["amount"] for k in ("sales", "direct_income", "closing_stock")), D(0)) + (-t["gross"] if t["gross"] < 0 else 0)
    assert dr_t == cr_t == t["debit_total"], (dr_t, cr_t)
    dr_p = s["indirect_expense"]["amount"] + (-t["gross"] if t["gross"] < 0 else 0) + (p["net"] if p["net"] > 0 else 0)
    cr_p = s["indirect_income"]["amount"] + (t["gross"] if t["gross"] > 0 else 0) + (-p["net"] if p["net"] < 0 else 0)
    assert dr_p == cr_p == p["debit_total"], (dr_p, cr_p)


# ---- real Tally replies ----
@pytest.mark.parametrize("name,gross,net", [
    ("pratice_profit", "340447.56", "-392790.01"),     # sales, round-off income, rent/salary expenses -> a loss overall
    ("pk_cost_of_sales", "-114000.00", "-312500.00"),  # purchases + direct expenses above sales -> gross loss
    ("qa_sales_returns", "394050.00", "394020.00"),    # sales net of a sales return, one indirect expense -> profit
    ("demo_nested", "5000.00", "-60734.56"),           # a sub-group line inside Indirect Expenses
])
def test_matches_tally_and_both_sides_balance(name, gross, net):
    r = build(name)
    assert r["trading"]["gross"] == D(gross)
    assert r["profit_loss"]["net"] == D(net)
    assert r["check"]["checked"] and r["check"]["match"], r["check"]       # equals Tally's own Balance Sheet
    assert r["warnings"] == []
    sides_balance(r)


def test_labels_follow_the_sign():
    assert build("pk_cost_of_sales")["trading"]["gross_label"] == "Gross Loss"
    assert build("qa_sales_returns")["profit_loss"]["net_label"] == "Nett Profit"
    assert build("pratice_profit")["profit_loss"]["net_label"] == "Nett Loss"


def test_cards():
    c = build("pratice_profit")["cards"]
    assert c["revenue"] == D("340448.42") and c["expenses"] == D("733238.43") and c["gross_pct"] == D("100.00")
    assert build("pk_cost_of_sales")["cards"]["gross_pct"] < 0


def test_wrapper_row_is_dropped_and_not_double_counted():
    d = load("pk_cost_of_sales")
    names = [g["name"] for g in pl.parse(d["pl_xml"])]
    assert "Cost of Sales :" not in names and "Purchase Accounts" in names
    assert build("pk_cost_of_sales")["sections"]["purchase"]["amount"] == D("100000.00")


def test_sub_group_line_is_marked_as_group():
    lines = build("demo_nested")["sections"]["indirect_expense"]["lines"]
    nested = next(l for l in lines if l["name"] == "QA Field Staff North")
    assert nested["is_group"] and nested["amount"] == D("1234.56")
    assert not next(l for l in lines if l["name"].startswith("QA Hardware"))["is_group"]


def test_blank_amounts_are_nil_not_errors():
    r = build("demo_nested")
    zero_lines = [l for l in r["sections"]["direct_expense"]["lines"] if l["name"].startswith("Test Office Stationery")]
    assert zero_lines and all(l["amount"] == 0 for l in zero_lines)


def test_net_profit_is_not_checked_when_period_starts_after_the_books():
    d = load("pratice_profit")
    r = pl.build(d["company"], "2026-07-01", "2026-12-31", d["pl_xml"], d["groups"], d["bs_xml"], d["books_from"])
    assert r["check"]["checked"] is False and r["warnings"] == []


# ---- accounting cases, made up ----
def test_stock_and_gross_profit():
    xml = wrap(("G", "Opening Stock", "", "-1000.00"), ("G", "Purchase Accounts", "", "-5000.00"), ("L", "Purchase", "-5000.00"),
               ("G", "Sales Accounts", "", "9000.00"), ("L", "Sales", "9000.00"), ("G", "Closing Stock", "", "2000.00"),
               ("G", "Indirect Expenses", "", "-1500.00"), ("L", "Rent", "-1500.00"))
    r = pl.build("X", "2026-04-01", "2026-12-31", xml, [])
    assert r["trading"]["gross"] == D("5000.00")             # 9000 + 2000 - 1000 - 5000
    assert r["profit_loss"]["net"] == D("3500.00")
    assert r["trading"]["debit_total"] == D("11000.00")
    sides_balance(r)


def test_purchase_return_reduces_purchases():
    xml = wrap(("G", "Purchase Accounts", "", "300.00"), ("L", "Purchase Returns", "300.00"))   # a credit on the expense side
    r = pl.build("X", "2026-04-01", "2026-12-31", xml, [])
    assert r["sections"]["purchase"]["amount"] == D("-300.00") and r["trading"]["gross"] == D("300.00")
    sides_balance(r)


def test_empty_period_is_all_zero():
    r = pl.build("X", "2026-04-01", "2026-04-30", wrap(("G", "Sales Accounts", "", ""), ("G", "Indirect Expenses", "", "")), [])
    assert r["trading"]["gross"] == 0 and r["profit_loss"]["net"] == 0 and r["cards"]["gross_pct"] is None
    sides_balance(r)


def test_group_outside_the_standard_ones_is_flagged_not_lost():
    r = pl.build("X", "2026-04-01", "2026-12-31", wrap(("G", "Mystery Group", "", "-70.00"), ("L", "Thing", "-70.00")), [])
    assert r["sections"]["indirect_expense"]["amount"] == D("70.00") and r["warnings"]


def test_total_that_differs_from_its_lines_is_warned():
    r = pl.build("X", "2026-04-01", "2026-12-31", wrap(("G", "Direct Expenses", "", "-100.00"), ("L", "Freight", "-90.00")), [])
    assert any("differs" in w for w in r["warnings"])


def test_paise_are_exact():
    r = pl.build("X", "2026-04-01", "2026-12-31",
                 wrap(("G", "Sales Accounts", "", "0.30"), ("L", "Sales", "0.30"), ("G", "Direct Expenses", "", "-0.10"), ("L", "Freight", "-0.10")), [])
    assert r["trading"]["gross"] == D("0.20")


def test_tally_net_profit_reads_the_balance_sheet_line():
    d = load("pratice_profit")
    assert pl.tally_net_profit(d["bs_xml"]) == D("-392790.01")
    assert pl.tally_net_profit("<ENVELOPE></ENVELOPE>") is None and pl.tally_net_profit("not xml") is None


def test_drill_down_group_and_ledger():
    groups = [("Indirect Expenses", "Primary"), ("QA Field Staff", "Indirect Expenses"), ("QA Field Staff North", "QA Field Staff")]   # nested two deep
    parents = {"QA Staff Travel": "QA Field Staff North", "Rent": "Indirect Expenses", "Sales": "Sales Accounts"}
    assert pl.group_ledgers("QA Field Staff", parents, groups) == ["QA Staff Travel"]        # two levels down
    assert sorted(pl.group_ledgers("Indirect Expenses", parents, groups)) == ["QA Staff Travel", "Rent"]
    vouchers = [{"date": "2026-12-05", "type": "Purchase", "number": "1", "lines": [("QA Staff Travel", -1234.56), ("V", 1234.56)]},
                {"date": "2026-12-06", "type": "Journal", "number": "2", "lines": [("Rent", -10.0), ("Bank", 10.0)]}]
    rows = pl.ledger_vouchers(vouchers, ["QA Staff Travel"])
    assert len(rows) == 1 and rows[0]["amount"] == D("-1234.56")


# ---- layout and files ----
def test_layout_rows_match_the_statement():
    r = build("pk_cost_of_sales")
    lay = pl.layout(r)
    t = lay["t"]
    assert t["trading_cr"][-1]["label"] == "Gross Loss c/o" and t["trading_cr"][-1]["amount"] == D("114000.00")
    assert t["pl_dr"][0]["label"] == "Gross Loss b/f"
    assert t["pl_cr"][-1]["label"] == "Nett Loss" and t["pl_cr"][-1]["amount"] == D("312500.00")
    heads = [x["label"] for x in lay["vertical"] if x["level"] == 0]
    assert heads == ["Sales Accounts", "Direct Incomes", "Closing Stock", "Total income (trading)", "Opening Stock", "Purchase Accounts",
                     "Direct Expenses", "Total cost (trading)", "Gross Loss", "Indirect Incomes", "Indirect Expenses", "Nett Loss"]


def test_pick_hides_nil_rows_and_condenses():
    lay = pl.layout(build("pratice_profit"))
    shown = [x["label"] for x in pl.pick(lay["t"]["pl_dr"])]
    assert "Rent" in shown and "Purchase Accounts" not in [x["label"] for x in pl.pick(lay["t"]["trading_dr"])]
    assert [x["label"] for x in pl.pick(lay["t"]["pl_dr"], detailed=False)] == ["Indirect Expenses"]
    assert "Purchase Accounts" in [x["label"] for x in pl.pick(lay["t"]["trading_dr"], show_zero=True)]


def sheet_rows(data):
    import io
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    return [[c for c in row] for row in ws.iter_rows(values_only=True)]


def test_excel_t_format_has_exact_numbers_and_balanced_totals():
    r = build("pratice_profit")
    rows = sheet_rows(pl.to_xlsx(r))
    assert rows[0][0] == "Pratice" and rows[1][0] == "Profit & Loss A/c"
    assert any("matches Tally's Balance Sheet" in (x[0] or "") for x in rows[:6])
    totals = [x for x in rows if x[0] == "Total"]
    assert len(totals) == 2 and totals[0][1] == totals[0][3] == 340447.56 and totals[1][1] == totals[1][3] == 733238.43
    labels = [(x[0], x[1]) for x in rows if x[0]] + [(x[2], x[3]) for x in rows if len(x) > 3 and x[2]]
    assert ("Rent", 24000.0) in labels and ("Nett Loss", 392790.01) in labels and ("Gross Profit c/o", 340447.56) in labels
    assert all(isinstance(x[1], (int, float)) for x in rows if x[0] == "Rent")          # real numbers, not text


def test_excel_vertical_and_condensed():
    r = build("pk_cost_of_sales")
    v = sheet_rows(pl.to_xlsx(r, "vertical"))
    labels = [x[0] for x in v]
    assert "Gross Loss" in labels and "Nett Loss" in labels and "Total cost (trading)" in labels and "Warehouse monthly rent" in labels
    c = [x[0] for x in sheet_rows(pl.to_xlsx(r, "vertical", detailed=False))]
    assert "Warehouse monthly rent" not in c and "Indirect Expenses" in c
    z = [x[0] for x in sheet_rows(pl.to_xlsx(build("demo_nested"), "t", show_zero=True))]
    assert any((n or "").startswith("Test Office Stationery") for n in z)
    z2 = [x[0] for x in sheet_rows(pl.to_xlsx(build("demo_nested"), "t"))]
    assert not any((n or "").startswith("Test Office Stationery") for n in z2)


def test_excel_carries_the_pending_note_and_warnings():
    r = build("pratice_profit", pending=3)
    r["warnings"].append("Look at this")
    top = [x[0] for x in sheet_rows(pl.to_xlsx(r))[:9] if x[0]]
    assert any("3 entries are still in TallyFlow's Pending" in t for t in top) and "Note: Look at this" in top


def pdf_text(data):
    pdfium = pytest.importorskip("pypdfium2")
    doc = pdfium.PdfDocument(data)
    return "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc))), doc


def test_pdf_t_format_is_landscape_and_has_the_figures():
    data = pl.to_pdf(build("pk_cost_of_sales"))
    assert data[:5] == b"%PDF-"
    text, doc = pdf_text(data)
    w, h = doc[0].get_size()
    assert w > h                                                       # A4 landscape for the two columns
    for needle in ("PK", "Trading Account", "Profit & Loss Account", "114,000.00", "312,500.00", "136,000.00", "Gross Loss c/o", "Nett Loss", "Warehouse monthly rent"):
        assert needle in text, needle


def test_pdf_vertical_is_portrait_and_condensed_drops_ledgers():
    text, doc = pdf_text(pl.to_pdf(build("pk_cost_of_sales"), "vertical", detailed=False))
    w, h = doc[0].get_size()
    assert h > w and "Total cost (trading)" in text and "312,500.00" in text and "Warehouse monthly rent" not in text


def test_pdf_with_many_lines_runs_to_more_pages():
    xml = wrap(("G", "Indirect Expenses", "", "-5000.00"), *[("L", f"Expense {i:03d}", "-10.00") for i in range(500)])
    text, doc = pdf_text(pl.to_pdf(pl.build("Big Co", "2026-04-01", "2026-12-31", xml, [])))
    assert len(doc) > 1 and "Expense 499" in text


def test_pdf_escapes_markup_in_names():
    xml = wrap(("G", "Indirect Expenses", "", "-5.00"), ("L", "Tom &amp; &lt;Jerry&gt;", "-5.00"))
    r = pl.build("A & B <Co>", "2026-04-01", "2026-12-31", xml, [])
    assert pl.to_pdf(r)[:5] == b"%PDF-"


# ---- API ----
@pytest.fixture
def api(client, monkeypatch, TestingSessionLocal):
    d = load("pratice_profit")
    calls = []
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    def fake(company, f, t):
        calls.append((company, f, t))
        return {"pl_xml": d["pl_xml"], "bs_xml": d["bs_xml"], "groups": d["groups"], "books_from": "2026-04-01"}
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data", fake)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["Pratice", "QA_Company_A"])
    monkeypatch.setattr(tally_gateway, "fetch_group_list", lambda c: d["groups"])
    monkeypatch.setattr(tally_gateway, "fetch_ledger_parents", lambda c: {"Rent": "Indirect Expenses"})
    monkeypatch.setattr(tally_gateway, "fetch_gst_vouchers", lambda c, f, t: [
        {"date": "2026-05-02", "type": "Payment", "number": "7", "lines": [("Rent", -24000.0), ("Bank", 24000.0)], "party": "", "ref": "", "narration": ""}])
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        if not db.query(User).filter(User.username == "qa_reports_user").first():
            db.add(User(username="qa_reports_user", password_hash="x", role="customer", full_name="R", assigned_companies="QA_Company_A",
                        permissions="reports", is_active=1, created_by="t"))
        db.commit()
    client.calls = calls
    return client


Q = "company=Pratice&date_from=2026-04-01&date_to=2026-12-31"


def test_api_returns_the_statement(api, superadmin_headers):
    r = api.get(f"/api/reports/profit-loss?{Q}", headers=superadmin_headers)
    assert r.status_code == 200
    j = r.json()
    assert j["profit_loss"]["net"] == -392790.01 and j["check"]["match"] is True and j["pending_count"] == 0
    assert j["sections"]["sales"]["amount"] == 340447.56


def test_api_needs_the_reports_permission(api, customer_a_headers):
    assert api.get(f"/api/reports/profit-loss?{Q}", headers=customer_a_headers).status_code == 403
    assert api.get(f"/api/reports/profit-loss/vouchers?{Q}&name=Rent", headers=customer_a_headers).status_code == 403
    assert api.get(f"/api/reports/profit-loss?{Q}").status_code in (401, 403)


def test_api_keeps_to_the_users_companies(api):
    h = {"Authorization": "Bearer " + create_access_token({"sub": "qa_reports_user", "role": "customer", "permissions": ["reports"],
                                                          "assigned_companies": ["QA_Company_A"], "must_change_password": False, "full_name": "R"})}
    assert api.get(f"/api/reports/profit-loss?{Q}", headers=h).status_code == 403
    assert api.get(f"/api/reports/profit-loss/vouchers?{Q}&name=Rent", headers=h).status_code == 403
    assert api.get("/api/reports/profit-loss?company=QA_Company_A&date_from=2026-04-01&date_to=2026-12-31", headers=h).status_code == 200


def test_api_rejects_a_backwards_period(api, superadmin_headers):
    r = api.get("/api/reports/profit-loss?company=Pratice&date_from=2026-12-31&date_to=2026-04-01", headers=superadmin_headers)
    assert r.status_code == 422 and "From date" in r.json()["detail"]


def test_api_starts_at_the_books_beginning(api, superadmin_headers):
    r = api.get("/api/reports/profit-loss?company=Pratice&date_from=2025-01-01&date_to=2026-12-31", headers=superadmin_headers)
    assert r.status_code == 200 and r.json()["date_from"] == "2026-04-01" and any("books begin" in w for w in r.json()["warnings"])
    assert api.calls[-1][1] == "2026-04-01"
    r = api.get("/api/reports/profit-loss?company=Pratice&date_from=2025-01-01&date_to=2026-01-31", headers=superadmin_headers)
    assert r.status_code == 422


def test_api_counts_unposted_entries(api, superadmin_headers, TestingSessionLocal):
    with TestingSessionLocal() as db:
        for i, (kind, status) in enumerate([("bill", "waiting"), ("invoice", "failed"), ("payment", "waiting"), ("bill", "posted")]):
            db.add(PendingEntry(id=f"P{i}", kind=kind, company="Pratice", payload="{}", status=status, tally_host="h", tally_port=9000,
                                created_by="x", created_role="admin"))
        db.commit()
    assert api.get(f"/api/reports/profit-loss?{Q}", headers=superadmin_headers).json()["pending_count"] == 2   # bill + invoice not yet in Tally


def test_api_tally_offline_is_503(api, superadmin_headers, monkeypatch):
    from fastapi import HTTPException
    def off():
        raise HTTPException(503, "Tally Prime is offline")
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", off)
    assert api.get(f"/api/reports/profit-loss?{Q}", headers=superadmin_headers).status_code == 503


def test_api_unreadable_reply_is_502(api, superadmin_headers, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_profit_loss_data", lambda c, f, t: {"pl_xml": "<html>", "bs_xml": "", "groups": [], "books_from": ""})
    assert api.get(f"/api/reports/profit-loss?{Q}", headers=superadmin_headers).status_code == 502


def test_api_voucher_drill_down(api, superadmin_headers):
    r = api.get(f"/api/reports/profit-loss/vouchers?{Q}&name=Rent", headers=superadmin_headers).json()
    assert r["total"] == -24000.0 and r["vouchers"][0]["number"] == "7"
    g = api.get(f"/api/reports/profit-loss/vouchers?{Q}&name=Indirect Expenses", headers=superadmin_headers).json()
    assert g["ledgers"] == 1 and g["total"] == -24000.0                     # a group: its ledgers' vouchers


def test_api_downloads_excel_and_pdf(api, superadmin_headers):
    x = api.get(f"/api/reports/profit-loss?{Q}&format=xlsx", headers=superadmin_headers)
    assert x.status_code == 200 and x.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'filename="Profit_Loss_Pratice_2026-04-01_2026-12-31.xlsx"' in x.headers["content-disposition"]
    assert [r for r in sheet_rows(x.content) if r[0] == "Total"][0][1] == 340447.56
    p = api.get(f"/api/reports/profit-loss?{Q}&format=pdf&view=vertical&detail=condensed", headers=superadmin_headers)
    assert p.status_code == 200 and p.headers["content-type"] == "application/pdf" and p.content[:5] == b"%PDF-"
    assert p.headers["content-disposition"].endswith('.pdf"')


def test_api_export_options_are_checked_and_json_has_the_layout(api, superadmin_headers):
    assert api.get(f"/api/reports/profit-loss?{Q}&format=docx", headers=superadmin_headers).status_code == 422
    assert api.get(f"/api/reports/profit-loss?{Q}&view=circle", headers=superadmin_headers).status_code == 422
    j = api.get(f"/api/reports/profit-loss?{Q}", headers=superadmin_headers).json()
    assert j["layout"]["t"]["pl_cr"][-1]["label"] == "Nett Loss" and j["layout"]["t"]["pl_cr"][-1]["amount"] == 392790.01
    assert {"t", "vertical"} == set(j["layout"])


def test_api_exports_need_permission_and_scope(api, customer_a_headers):
    for f in ("xlsx", "pdf"):
        assert api.get(f"/api/reports/profit-loss?{Q}&format={f}", headers=customer_a_headers).status_code == 403
        assert api.get(f"/api/reports/profit-loss?{Q}&format={f}").status_code in (401, 403)
    h = {"Authorization": "Bearer " + create_access_token({"sub": "qa_reports_user", "role": "customer", "permissions": ["reports"],
                                                          "assigned_companies": ["QA_Company_A"], "must_change_password": False, "full_name": "R"})}
    assert api.get(f"/api/reports/profit-loss?{Q}&format=pdf", headers=h).status_code == 403      # Pratice is not theirs


def test_api_export_of_a_backwards_period_is_422(api, superadmin_headers):
    assert api.get("/api/reports/profit-loss?company=Pratice&date_from=2026-12-31&date_to=2026-04-01&format=pdf", headers=superadmin_headers).status_code == 422


# ---- against the real Tally (opt-in: --live-tally, company from TALLYFLOW_TEST_COMPANY) ----
@pytest.mark.live_tally
def test_live_matches_tally_balance_sheet(client, superadmin_headers):
    import os
    company = os.environ.get("TALLYFLOW_TEST_COMPANY", "Demo")
    books = tally_gateway.fetch_books_from(company) or "2026-04-01"
    r = client.get(f"/api/reports/profit-loss?company={company}&date_from={books}&date_to=2026-12-31", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["check"]["checked"] and j["check"]["match"], j["check"]
    assert j["warnings"] == []
    assert j["trading"]["debit_total"] == j["trading"]["credit_total"] and j["profit_loss"]["debit_total"] == j["profit_loss"]["credit_total"]

    # the files carry the same figures as the screen
    x = client.get(f"/api/reports/profit-loss?company={company}&date_from={books}&date_to=2026-12-31&format=xlsx", headers=superadmin_headers)
    assert x.status_code == 200
    totals = [r for r in sheet_rows(x.content) if r[0] == "Total"]
    assert totals[0][1] == totals[0][3] == j["trading"]["debit_total"] and totals[1][1] == totals[1][3] == j["profit_loss"]["debit_total"]
    p = client.get(f"/api/reports/profit-loss?company={company}&date_from={books}&date_to=2026-12-31&format=pdf", headers=superadmin_headers)
    assert p.status_code == 200 and p.content[:5] == b"%PDF-"


def test_pdf_profit_and_loss_lines_are_coloured_label_and_amount(monkeypatch):
    """A Paragraph ignores the table's TEXTCOLOR, so the label carries its own colour."""
    from reportlab import platypus
    from backend.app.services import profit_loss as pl
    seen = []
    real = platypus.Paragraph
    monkeypatch.setattr(platypus, "Paragraph", lambda text, *a, **kw: (seen.append(text), real(text, *a, **kw))[1])
    row = lambda label, tone: {"key": label, "label": label, "amount": 5, "level": 0, "tone": tone, "zero": False}  # noqa: E731
    monkeypatch.setattr(pl, "_blocks", lambda *a: [("Vertical", [row("Gross Profit", "good"), row("Nett Loss", "bad")], None, 0, 0)])
    monkeypatch.setattr(pl, "_title", lambda r: ["Co", "Profit & Loss A/c", "period"])
    assert pl.to_pdf({"company": "Co"}, view="vertical").startswith(b"%PDF")
    assert "<font color='#15803D'><b>Gross Profit</b></font>" in seen
    assert "<font color='#B91C1C'><b>Nett Loss</b></font>" in seen
