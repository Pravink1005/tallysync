"""The quarterly TDS return data: one row per bill with TDS, the challan that paid it, the certificates, and what to fix."""

from __future__ import annotations

import io
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from backend.app.models import TdsDeposit, TdsEntry
from backend.app.services import tds_return as tr

CO = "QA_Company_A"


def entry(i, d, tds, supplier, pan="AAACB1234C", status="posted", base=10000):
    return TdsEntry(id=i, company=CO, supplier=supplier, group_key=(pan or supplier).lower(), pan=pan, tax_year="2026-27", bill_date=d, invoice_no="B-" + i,
                    gross_amount=base, gst_amount=0, base_amount=base, taxable_base=base, mode="DEDUCT", outcome="DEDUCTED", rate=2 if pan else 20,
                    reason="r", tds_amount=tds, net_payable=base - tds, choice="{}", warnings="[]", snapshot="{}", status=status, created_by="t",
                    created_at=datetime.now(), tds_ledger="TDS Payable - Rent", section_label="Rent - 393(1) Sl. 2(ii)(a)")


@pytest.fixture
def quarter(TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.query(TdsDeposit).delete()
        db.add_all([
            entry("A", "2026-10-03", 200, "Blue Star"),                          # October: paid on the month's challan, on time
            entry("B", "2026-10-20", 2000, "Kokila", pan=None),                  # no PAN
            entry("C", "2026-11-05", 300, "Blue Star"),                          # November: Blue Star paid late on its own challan
            entry("D", "2026-11-08", 400, "Ravi Traders", pan="ABCD1234"),       # PAN in the wrong shape, not paid
            entry("E", "2026-12-02", 100, "Blue Star"),                          # December: ticked paid without a challan number
            entry("F", "2026-12-09", 50, "Blue Star", status="pending"),         # still in Pending
            entry("G", "2026-09-30", 999, "Blue Star"),                          # other quarter
        ])
        db.add_all([
            TdsDeposit(company=CO, month="2026-10", paid_by="t", challan_no="CIN-OCT-01", bank_account="Canara Bank", paid_on="2026-11-06", amount=2200),
            TdsDeposit(company=CO, month="2026-11", paid_by="t", challan_no="CIN-NOV-BS", bank_account="HDFC Bank", paid_on="2026-12-10", amount=300, supplier="Blue Star"),
            TdsDeposit(company=CO, month="2026-12", paid_by="t"),
        ])
        db.commit()
    yield
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.query(TdsDeposit).delete()
        db.commit()


def test_quarters_and_their_due_dates():
    assert tr.quarter_range("2026-27", 1) == ("2026-04-01", "2026-06-30", "Q1 (Apr-Jun) 2026-27", "2026-07-31")
    assert tr.quarter_range("2026-27", 3) == ("2026-10-01", "2026-12-31", "Q3 (Oct-Dec) 2026-27", "2027-01-31")
    assert tr.quarter_range("2026-27", 4) == ("2027-01-01", "2027-03-31", "Q4 (Jan-Mar) 2026-27", "2027-05-31")
    assert tr.quarter_of(date(2026, 12, 2)) == ("2026-27", 3) and tr.quarter_of(date(2027, 2, 1)) == ("2026-27", 4)


def test_one_row_per_bill_with_the_challan_that_paid_it(client, superadmin_headers, quarter):
    rep = client.get(f"/api/reports/tds-return?company={CO}&fy=2026-27&quarter=3", headers=superadmin_headers).json()
    rows = {r["bill_no"]: r for r in rep["rows"]}
    assert sorted(rows) == ["B-A", "B-B", "B-C", "B-D", "B-E"] and rep["pending"] == 1          # September and the pending bill left out
    assert (rows["B-A"]["challan_no"], rows["B-A"]["challan_date"], rows["B-A"]["section"], rows["B-A"]["problems"]) == ("CIN-OCT-01", "2026-11-06", "Rent - 393(1) Sl. 2(ii)(a)", [])
    assert rows["B-B"]["challan_no"] == "CIN-OCT-01" and rows["B-B"]["problems"] == ["No PAN"]   # the month's challan covers every supplier
    assert rows["B-C"]["challan_no"] == "CIN-NOV-BS" and rows["B-C"]["problems"] == ["Paid late"]   # due 07-12, paid 10-12
    assert rows["B-D"]["problems"] == ["PAN looks wrong", "TDS not paid"]                       # Blue Star's own challan is not Ravi's
    assert rows["B-E"]["problems"] == ["Marked paid, no challan number"]
    t = rep["totals"]
    assert (t["bills"], t["tds"], t["paid"], t["unpaid"], t["challans"], t["suppliers"]) == (5, 3000, 2500, 500, 2, 3)
    assert not rep["ready"] and {c["kind"] for c in rep["checks"]} == {"pan", "unpaid", "challan", "late", "pending"}
    assert [c["challan_no"] for c in rep["challans"]] == ["CIN-OCT-01", "CIN-NOV-BS"] and rep["challans"][0]["tds"] == 2200
    bs = next(s for s in rep["suppliers"] if s["supplier"] == "Blue Star")
    assert (bs["bills"], bs["tds"], bs["paid"], bs["challans"]) == (3, 600, 500, ["CIN-NOV-BS", "CIN-OCT-01"])


def test_a_clean_quarter_is_ready(client, superadmin_headers, quarter, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.id.in_(["B", "C", "D", "E", "F"])).delete(synchronize_session=False)
        db.commit()
    rep = client.get(f"/api/reports/tds-return?company={CO}&fy=2026-27&quarter=3", headers=superadmin_headers).json()
    assert rep["ready"] and rep["checks"] == [] and rep["totals"]["unpaid"] == 0


def test_the_excel_has_deductees_challans_certificates_and_checks(client, superadmin_headers, quarter):
    r = client.get(f"/api/reports/tds-return?company={CO}&fy=2026-27&quarter=3&format=xlsx", headers=superadmin_headers)
    assert r.status_code == 200 and "TDS_return_QA_Company_A_2026-27_Q3.xlsx" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Deductees", "Challans", "Certificates (16A)", "To check"]
    ded = [row for row in wb["Deductees"].iter_rows(values_only=True) if row and row[5] == "B-B"]
    assert ded[0][2] == "PANNOTAVBL" and ded[0][10] == 2000 and ded[0][12] == "CIN-OCT-01"       # no PAN: the code the return expects


@pytest.mark.parametrize("q", ["fy=2026-28&quarter=1", "fy=2026-27&quarter=5", "fy=26-27&quarter=1"])
def test_a_wrong_tax_year_or_quarter_is_refused(client, superadmin_headers, q):
    assert client.get(f"/api/reports/tds-return?company={CO}&{q}", headers=superadmin_headers).status_code == 422
