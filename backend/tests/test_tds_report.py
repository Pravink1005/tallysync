"""TDS reports (phase 5): the register, per-PAN summary, section x month summary, exceptions, rules used, and the Excel workbook."""

from __future__ import annotations

import io
from datetime import date

import pytest
from openpyxl import load_workbook

from backend.app.models import TdsEntry, TdsSection, User
from backend.app.security import create_access_token, hash_password
from backend.app.services import tds_engine, tds_report
from backend.tests.test_tds_posting import GST_BILL, add, contractor, env, live, sid, tds  # noqa: F401  (fixtures + helpers)

CO = "QA_Company_A"


def supplier(client, headers, name, pan, **extra):
    r = client.put("/api/tds/suppliers", json={"company": CO, "supplier": name, "pan": pan, **extra}, headers=headers)
    assert r.status_code == 200, r.text


@pytest.fixture
def year(client, tds, superadmin_headers, TestingSessionLocal):
    """A tax year of bills, entered through the real API (Tally is faked)."""
    h = superadmin_headers
    c6b = contractor(client, h)
    prof = {"mode": "DEDUCT", "section_id": sid(client, h, "Sl. 6(iii)(b)")}
    supplier(client, h, "Override Co", "AAACO1234D")
    supplier(client, h, "Small Ltd", "AAACS1234E")
    supplier(client, h, "Exempt Co", "AAACE1234F")
    supplier(client, h, "Offline Co", "AAACF1234G")
    supplier(client, h, "Cert Co", "AAACG1234H", cert_rate=1, cert_no="LDC/OLD", cert_from="2019-04-01", cert_to="2020-03-31")
    supplier(client, h, "Gone Co", "AAACH1234J")

    def bill(ref, vendor, amount, gst=0, d="2026-11-01", choice=None):
        r = add(client, h, bill={"ref": ref, "vendor": vendor, "amount": amount, "gst_amount": gst, "date": d}, tds=choice or c6b)
        assert r.status_code == 201, r.text
        return r.json()

    bill("R-1", "Blue Star", 118000, 18000)                                                              # TDS 2,000 (Vch 1)
    bill("R-2", "Blue Star", 20000, d="2026-12-01")                                                       # catch-up: 400
    bill("R-3", "Kokila", 80000, d="2026-11-02", choice=prof)                                             # no PAN: 20% = 16,000
    bill("R-4", "Override Co", 60000, choice=contractor(client, h, rate_override=5, override_reason="agreed with the CA"))   # 3,000
    bill("R-5", "Small Ltd", 10000)                                                                       # below the limit
    bill("R-6", "Exempt Co", 90000, choice={"mode": "EXEMPT", "section_id": sid(client, h, "393(4) Sl. 9", "EXEMPT")})
    bill("R-7", "Cert Co", 50000)                                                                         # expired certificate: normal rate
    bill("R-8", "Gone Co", 70000)                                                                         # will be voided
    tds.online = False
    bill("R-9", "Offline Co", 70000, d="2026-12-05")                                                      # saved for Tally: pending
    tds.online = True
    with TestingSessionLocal() as db:
        e = db.query(TdsEntry).filter(TdsEntry.invoice_no == "R-8").first()
        e.status, e.voided_by, e.void_reason = "void", "superadmin", "bill deleted (entered twice)"
        db.commit()
    return h


def report(client, headers, **kw):
    r = client.get("/api/tds/report", params={"company": CO, "tax_year": "2026-27", **kw}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def by(rows, key, value):
    return next(r for r in rows if r[key] == value)


# ----------------------------------------------------------------------------- JSON report

def test_summary_counts_and_totals(client, year):
    rep = report(client, year)
    s = rep["summary"]
    assert (s["bills"], s["with_tds"], s["without_tds"]) == (8, 6, 2)                       # R-8 is void; R-9 (pending) is live
    assert s["tds_total"] == 2000 + 400 + 16000 + 3000 + 1000 + 1400 == 23800               # R-1, R-2, R-3, R-4, R-7 (expired certificate: 2%), R-9
    assert s["by_outcome"] == {"DEDUCTED": 6, "BELOW_THRESHOLD": 1, "EXEMPT": 1, "NOT_APPLICABLE": 0}
    assert s["base_deducted"] == 100000 + 20000 + 80000 + 60000 + 50000 + 70000
    assert rep["tax_year"] == "2026-27" and "2026-27" in rep["years"] and rep["company"] == CO and rep["truncated"] is False


def test_the_register_rows_carry_everything_the_ca_asked_for(client, year):
    rows = report(client, year)["rows"]
    r1 = by(rows, "invoice_no", "R-1")
    assert (r1["supplier"], r1["pan"], r1["vch_type"], r1["vch_no"], r1["date"]) == ("Blue Star", "AAACB1234C", "Journal", "1", "2026-11-01")
    assert (r1["gross"], r1["gst"], r1["base"], r1["tds"], r1["net"], r1["rate"]) == (118000, 18000, 100000, 2000, 116000, 2)
    assert r1["outcome"] == "DEDUCTED" and r1["outcome_label"] == "Deducted" and "Rs. 1,00,000" in r1["reason"]
    assert r1["section"].startswith("Contractor (Company") and "contractors" in r1["nature"] and r1["created_by"] == "superadmin" and r1["posted_at"]
    assert (r1["ytd_before"], r1["ytd_after"]) == (0, 100000)
    r2 = by(rows, "invoice_no", "R-2")
    assert r2["tds"] == 400 and r2["ytd_before"] == 100000                                   # the second bill saw the first
    assert by(rows, "invoice_no", "R-9")["vch_no"] == "Waiting for Tally" and by(rows, "invoice_no", "R-9")["pending"] is True
    assert by(rows, "invoice_no", "R-6")["outcome_label"] == "Exempt" and by(rows, "invoice_no", "R-6")["tds"] == 0
    assert by(rows, "invoice_no", "R-4")["is_override"] and by(rows, "invoice_no", "R-4")["override_reason"] == "agreed with the CA"
    assert "R-8" not in [r["invoice_no"] for r in rows]                                      # voided rows are not in the register
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)


def test_pan_summary_groups_by_pan_and_by_name_when_there_is_none(client, year):
    pans = report(client, year)["pans"]
    bs = by(pans, "pan", "AAACB1234C")
    assert (bs["bills"], bs["with_tds"], bs["without_tds"], bs["tds"], bs["gross"], bs["base_paid"]) == (2, 2, 0, 2400, 138000, 120000)
    assert bs["suppliers"] == ["Blue Star"] and bs["deductee"] == "Company / Firm / LLP / Other" and bs["status"].startswith("Limit crossed")
    assert by(pans, "pan", "AAACS1234E")["status"] == "Below the limit" and by(pans, "pan", "AAACS1234E")["tds"] == 0
    assert by(pans, "pan", "AAACE1234F")["status"] == "Exempt / not applicable" and by(pans, "pan", "AAACE1234F")["base_paid"] == 0
    kok = by(pans, "key", "name:kokila")
    assert kok["pan"] == "" and kok["pan_status"] == "missing" and kok["tds"] == 16000
    assert by(pans, "pan", "AAACO1234D")["overrides"] == 1
    assert by(pans, "pan", "AAACG1234H")["cert"] == "expired" and by(pans, "pan", "AAACG1234H")["cert_to"] == "2020-03-31"
    assert pans == sorted(pans, key=lambda p: (-p["tds"], (p["suppliers"] or [""])[0].lower()))
    assert "AAACH1234J" not in [p["pan"] for p in pans]                                      # only a void bill


def test_section_month_summary_is_for_the_challan(client, year):
    secs = report(client, year)["sections"]
    contractor_nov = next(r for r in secs if r["section"].startswith("Contractor") and r["month"] == "2026-11")
    assert contractor_nov["bills"] == 3 and contractor_nov["tds"] == 2000 + 3000 + 1000 and contractor_nov["base"] == 100000 + 60000 + 50000   # R-1, R-4, R-7
    contractor_dec = next(r for r in secs if r["section"].startswith("Contractor") and r["month"] == "2026-12")
    assert contractor_dec["tds"] == 400 + 1400 and contractor_dec["bills"] == 2                          # R-2 and the pending R-9
    prof = next(r for r in secs if r["section"].startswith("Professional"))
    assert prof["tds"] == 16000 and prof["base"] == 80000
    assert all(r["tds"] > 0 for r in secs) and secs == sorted(secs, key=lambda r: (r["section"], r["month"]))
    assert not any("Exempt" in r["section"] or "393(4)" in r["section"] for r in secs)


def test_exceptions_list_what_the_ca_should_look_at(client, year):
    exc = report(client, year)["exceptions"]
    issues = {e["issue"] for e in exc}
    assert issues >= {"PAN missing", "Rate overridden", "Check incomplete", "Certificate expired", "Voided", "Section not CA-verified"}
    pm = next(e for e in exc if e["issue"] == "PAN missing")
    assert pm["supplier"] == "Kokila" and "higher rate 20%" in pm["detail"] and pm["invoice_no"] == "R-3" and pm["tds"] == 16000
    assert next(e for e in exc if e["issue"] == "Rate overridden")["detail"].endswith("agreed with the CA")
    v = next(e for e in exc if e["issue"] == "Voided")
    assert v["invoice_no"] == "R-8" and "entered twice" in v["detail"] and "superadmin" in v["detail"]
    ce = next(e for e in exc if e["issue"] == "Certificate expired")
    assert ce["supplier"] == "Cert Co" and ce["pan"] == "AAACG1234H" and "LDC/OLD" in ce["detail"] and "2020-03-31" in ce["detail"]
    order = [e["issue"] for e in exc]
    assert order.index("PAN missing") < order.index("Voided") < order.index("Section not CA-verified")      # most important first
    assert report(client, year)["summary"]["exceptions"] == len(exc)


def test_rules_used_come_from_what_each_bill_saved_and_flag_later_changes(client, year, TestingSessionLocal):
    rules = report(client, year)["rules"]
    c = next(r for r in rules if r["section"] == "393(1) Sl. 6(i)(b)")
    assert (c["rate"], c["threshold_type"], c["threshold_single"], c["threshold_annual"], c["ca_verified"]) == (2.0, "PER_PAYMENT_OR_ANNUAL", 30000.0, 100000.0, False)
    assert c["bills"] == 6 and c["changed_since"] is False                                   # R-1, R-2, R-4, R-5, R-7, R-9 (the exempt one used no rule) and c["ledger"].startswith("TDS Payable - 393(1)")
    sec_id = sid(client, year, "Sl. 6(i)(b)")
    client.put(f"/api/tds/sections/{sec_id}", json={"rate": 3}, headers=year)                             # the master changes next year
    c2 = next(r for r in report(client, year)["rules"] if r["section"] == "393(1) Sl. 6(i)(b)")
    assert c2["rate"] == 2.0 and c2["changed_since"] is True                                              # the old bills still show the rate they used
    assert report(client, year)["unverified_sections"] >= 2


# ----------------------------------------------------------------------------- filters

def test_filters(client, year):
    assert {r["invoice_no"] for r in report(client, year, pan="AAACB1234C")["rows"]} == {"R-1", "R-2"}
    assert {r["invoice_no"] for r in report(client, year, pan="name:kokila")["rows"]} == {"R-3"}                         # a supplier without a PAN
    assert {r["invoice_no"] for r in report(client, year, supplier="override")["rows"]} == {"R-4"}
    assert {r["invoice_no"] for r in report(client, year, supplier="r-5")["rows"]} == {"R-5"}                            # invoice number search
    assert {r["invoice_no"] for r in report(client, year, outcome="EXEMPT")["rows"]} == {"R-6"}
    assert {r["invoice_no"] for r in report(client, year, section_id=sid(client, year, "Sl. 6(iii)(b)"))["rows"]} == {"R-3"}
    assert {r["invoice_no"] for r in report(client, year, date_from="2026-12-01")["rows"]} == {"R-2", "R-9"}
    assert {r["invoice_no"] for r in report(client, year, date_to="2026-11-01")["rows"]} == {"R-1", "R-4", "R-5", "R-6", "R-7"}
    one = report(client, year, pan="AAACB1234C", outcome="DEDUCTED", date_from="2026-12-01")
    assert [r["invoice_no"] for r in one["rows"]] == ["R-2"] and one["summary"]["tds_total"] == 400 and [p["pan"] for p in one["pans"]] == ["AAACB1234C"]
    assert one["filters"] == {"pan": "AAACB1234C", "outcome": "DEDUCTED", "date_from": "2026-12-01"}
    assert {e["issue"] for e in report(client, year, pan="AAACB1234C")["exceptions"]} <= {"Check incomplete", "Section not CA-verified"}


def test_other_tax_years_and_other_companies_are_empty(client, year):
    other = report(client, year, tax_year="2025-26")
    assert other["rows"] == [] and other["summary"]["bills"] == 0 and other["pans"] == [] and other["sections"] == []
    r = client.get("/api/tds/report", params={"company": "Other_Co", "tax_year": "2026-27"}, headers=year).json()
    assert r["rows"] == [] and r["summary"]["tds_total"] == 0
    assert report(client, year)["years"][0] >= "2026-27"


@pytest.mark.parametrize("params", [
    {"tax_year": "2026"}, {"tax_year": "2026-28"}, {"tax_year": "26-27"}, {"outcome": "MAYBE"}, {"date_from": "yesterday"},
    {"date_to": "31/12/2026"}, {"date_from": "2026-12-01", "date_to": "2026-11-01"},
])
def test_bad_filters_are_refused(client, year, params):
    r = client.get("/api/tds/report", params={"company": CO, **params}, headers=year)
    assert r.status_code == 422 and r.json()["detail"]


def test_default_tax_year_is_the_current_one(client, year):
    r = client.get("/api/tds/report", params={"company": CO}, headers=year).json()
    assert r["tax_year"] == tds_engine.tax_year(date.today())


@pytest.mark.parametrize("d,ty", [(date(2026, 3, 31), "2025-26"), (date(2026, 4, 1), "2026-27"), (date(2027, 3, 31), "2026-27")])
def test_current_tax_year_boundaries(d, ty):
    assert tds_report.current_tax_year(d) == ty
    assert tds_report.check_tax_year(ty) == ty and tds_report.check_tax_year(None) == tds_report.current_tax_year()


# ----------------------------------------------------------------------------- Excel

def xlsx(client, headers, **kw):
    r = client.get("/api/tds/report.xlsx", params={"company": CO, "tax_year": "2026-27", **kw}, headers=headers)
    assert r.status_code == 200, r.text
    return r, load_workbook(io.BytesIO(r.content))


def table(ws):
    """(header, rows) of a sheet: the header is the first row with 'Total'-free bold cells after the title block."""
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    hdr = next(i for i, r in enumerate(rows) if r and r[0] not in (None,) and ws.cell(row=i + 1, column=1).font.bold and i >= 2)
    return rows[hdr], [r for r in rows[hdr + 1:] if any(v not in (None, "") for v in r)]


def test_workbook_has_the_five_sheets_and_a_title_block(client, year):
    r, wb = xlsx(client, year)
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert r.headers["content-disposition"] == 'attachment; filename="TDS_Register_QA_Company_A_2026-27.xlsx"'
    assert wb.sheetnames == ["TDS Register", "PAN Summary", "Section Summary", "Exceptions", "Rules used"]
    ws = wb["TDS Register"]
    assert ws["A1"].value == "TDS register - QA_Company_A"
    assert "Tax year 2026-27" in ws["A2"].value and "Generated" in ws["A3"].value and "8 bill(s)" in ws["A3"].value and "TDS deducted Rs. 23,800" in ws["A3"].value
    assert "have not yet been confirmed by a CA" in ws["A4"].value


def test_register_sheet_columns_rows_and_total(client, year):
    _, wb = xlsx(client, year)
    header, rows = table(wb["TDS Register"])
    assert header == ["Date", "Voucher type", "Voucher number", "Supplier", "PAN", "Invoice number", "Invoice date", "Gross amount", "GST",
                      "Base amount (before GST)", "Section", "Nature of payment", "Rate %", "Outcome", "Reason", "TDS deducted", "Net payable",
                      "PAN total before", "PAN total after", "Entered by", "Posted on", "Status", "Override reason", "Check incomplete"]
    data = [r for r in rows if r[0] != "Total"]
    assert len(data) == 8
    r1 = next(r for r in data if r[5] == "R-1")
    assert r1[:4] == ["01-11-2026", "Journal", "1", "Blue Star"] and r1[4] == "AAACB1234C" and r1[6] == "01-11-2026"
    assert r1[7:10] == [118000, 18000, 100000] and r1[12] == 2 and r1[13] == "Deducted" and r1[15] == 2000 and r1[16] == 116000
    assert "TDS 2%" in r1[14] and r1[17] == 0 and r1[18] == 100000 and r1[19] == "superadmin" and r1[21] == "Posted" and r1[23] == "Yes"
    assert next(r for r in data if r[5] == "R-3")[4] == "(none)"
    assert next(r for r in data if r[5] == "R-9")[2] == "Waiting for Tally" and next(r for r in data if r[5] == "R-9")[21] == "Pending"
    assert next(r for r in data if r[5] == "R-4")[22] == "agreed with the CA"
    total = next(r for r in rows if r[0] == "Total")
    assert total[7] == sum(r[7] for r in data) and total[15] == 23800 and total[16] == sum(r[16] for r in data)
    ws = wb["TDS Register"]
    first_money = next(c for c in ws[ws.max_row - 1] if c.column == 8)
    assert first_money.number_format == "#,##0.00" and ws.freeze_panes is not None


def test_pan_section_and_exception_sheets(client, year):
    _, wb = xlsx(client, year)
    h, rows = table(wb["PAN Summary"])
    assert h[:4] == ["PAN", "Supplier name(s)", "Supplier is", "Bills"] and h[8] == "TDS deducted"
    bs = next(r for r in rows if r[0] == "AAACB1234C")
    assert bs[1] == "Blue Star" and bs[3:6] == [2, 2, 0] and bs[8] == 2400 and bs[9].startswith("Limit crossed") and bs[10] == "None"
    assert next(r for r in rows if r[0] == "AAACG1234H")[10] == "Expired (to 31-03-2020)"
    assert next(r for r in rows if r[0] == "(none)")[1] == "Kokila"
    assert next(r for r in rows if r[0] == "Total")[8] == 23800
    h, rows = table(wb["Section Summary"])
    assert h == ["Section", "Month (bill date)", "Bills", "Base amount", "TDS deducted"]
    assert next(r for r in rows if r[0] == "Total")[4] == 23800 and next(r for r in rows if r[0].startswith("Professional"))[4] == 16000
    h, rows = table(wb["Exceptions"])
    assert h[:3] == ["Issue", "Date", "Voucher"] and {r[0] for r in rows} >= {"PAN missing", "Rate overridden", "Voided", "Certificate expired"}
    assert next(r for r in rows if r[0] == "Voided")[5] == "R-8"


def test_rules_sheet_shows_the_limits_in_words(client, year):
    _, wb = xlsx(client, year)
    h, rows = table(wb["Rules used"])
    assert h[:5] == ["Section", "Category", "Rate type", "Rate %", "Rate % if no PAN"] and h[7] == "CA verified"
    c = next(r for r in rows if r[0] == "393(1) Sl. 6(i)(b)")
    assert c[3] == 2 and c[4] == 20 and "Per payment or per tax year" in c[5] and "Rs. 30,000" in c[5] and "Rs. 1,00,000" in c[5]
    assert c[7] == "No" and c[8] == 6 and c[9] == "01-11-2026 to 05-12-2026"


def test_filters_apply_to_the_workbook_and_appear_in_its_title(client, year):
    _, wb = xlsx(client, year, pan="AAACB1234C", date_from="2026-12-01")
    ws = wb["TDS Register"]
    assert "pan: AAACB1234C" in ws["A2"].value and "date from: 2026-12-01" in ws["A2"].value
    _, rows = table(ws)
    assert [r[5] for r in rows if r[0] != "Total"] == ["R-2"]


def test_an_empty_year_still_gives_a_valid_workbook(client, year):
    _, wb = xlsx(client, year, tax_year="2025-26")
    assert wb.sheetnames == ["TDS Register", "PAN Summary", "Section Summary", "Exceptions", "Rules used"]
    for ws in wb.worksheets:
        _, rows = table(ws)
        assert rows == []


# ----------------------------------------------------------------------------- access

def test_report_needs_the_reports_permission_and_the_company(client, year, customer_a_headers, customer_demo_headers, TestingSessionLocal):
    assert client.get("/api/tds/report", params={"company": CO}, headers=customer_a_headers).status_code == 403          # no 'reports'
    assert client.get("/api/tds/report.xlsx", params={"company": CO}, headers=customer_a_headers).status_code == 403
    assert client.get("/api/tds/report", params={"company": CO}).status_code == 401
    with TestingSessionLocal() as db:
        db.add(User(username="tds_ca", password_hash=hash_password("Secret123!"), role="customer", full_name="CA", assigned_companies=CO,
                    permissions="reports", is_active=1, created_by="superadmin"))
        db.commit()
    try:
        tok = create_access_token({"sub": "tds_ca", "role": "customer", "permissions": ["reports"], "assigned_companies": [CO],
                                   "must_change_password": False, "full_name": "CA"})
        h = {"Authorization": f"Bearer {tok}"}
        assert client.get("/api/tds/report", params={"company": CO, "tax_year": "2026-27"}, headers=h).status_code == 200
        assert client.get("/api/tds/report.xlsx", params={"company": CO, "tax_year": "2026-27"}, headers=h).status_code == 200
        assert client.get("/api/tds/report", params={"company": "Other_Co"}, headers=h).status_code == 403
    finally:
        with TestingSessionLocal() as db:
            db.query(User).filter(User.username == "tds_ca").delete()
            db.commit()
