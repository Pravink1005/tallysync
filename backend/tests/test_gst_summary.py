"""GST summary: output GST on sales, input GST on purchases, returns, rates and the checks. Tally is faked."""

from __future__ import annotations

import io
from datetime import datetime

import pytest

from backend.app.models import TdsEntry
from backend.app.services import gst_summary as gs, tally_gateway

CO = "QA_Company_A"


def V(date, typ, no, lines, ref="", party=""):
    return {"date": date, "type": typ, "number": no, "master_id": no, "ref": ref, "party": party, "lines": lines}


VOUCHERS = [
    # a sale in the state: Dr customer 1,180; Cr Sales 1,000; Cr Output CGST 90, Output SGST 90
    V("2026-11-05", "Sales", "1", [("Asha Stores", -1180), ("Sales", 1000), ("Output CGST", 90), ("Output SGST", 90)], "INV/1", "Asha Stores"),
    # a purchase from another state with TDS: Dr item 10,000; Dr Input IGST 1,800; Cr supplier 11,600; Cr TDS 200
    V("2026-11-10", "Journal", "7", [("Laptop", -10000), ("Input IGST", -1800), ("Blue Star", 11600), ("TDS Payable - X", 200)], "B-1", ""),
    # a purchase in the state at 5%
    V("2026-12-02", "Journal", "8", [("Rent", -20000), ("Input CGST", -500), ("Input SGST", -500), ("Kokila", 21000)], "R-1", "Kokila"),
    # a sales return: Dr Sales 500, Dr Output CGST 45, Dr Output SGST 45; Cr customer 590
    V("2026-12-03", "Credit Note", "1", [("Sales", -500), ("Output CGST", -45), ("Output SGST", -45), ("Asha Stores", 590)], "CN-1", "Asha Stores"),
    # a voucher with no GST at all: not in the report
    V("2026-12-04", "Payment", "3", [("Blue Star", -5000), ("Canara Bank", 5000)]),
]
PARTIES = ["Asha Stores", "Blue Star", "Kokila"]


def test_heads_and_rates():
    assert gs.gst_head("Output CGST") == "CGST" and gs.gst_head("Input SGST @9%") == "SGST" and gs.gst_head("UTGST Payable") == "SGST"
    assert gs.gst_head("Input IGST") == "IGST" and gs.gst_head("Sales") is None and gs.gst_head("TDS Payable") is None
    assert gs.snap_rate(17.98) == 18 and gs.snap_rate(5.04) == 5 and gs.snap_rate(2.5) == 2.5


def test_output_input_months_and_net():
    rep = gs.compute(CO, VOUCHERS, PARTIES, "2026-11-01", "2026-12-31")
    nov, dec = rep["months"]
    assert nov["month"] == "2026-11" and nov["output"] == {"CGST": 90, "SGST": 90, "IGST": 0} and nov["input"]["IGST"] == 1800
    assert nov["net"] == 180 - 1800
    assert dec["output"] == {"CGST": -45, "SGST": -45, "IGST": 0}                     # the sales return takes output GST back
    assert dec["input"] == {"CGST": 500, "SGST": 500, "IGST": 0}
    t = rep["totals"]
    assert (t["output"], t["input"], t["net"]) == (90.0, 2800.0, -2710.0) and t["vouchers"] == 4


def test_taxable_value_and_rate_per_voucher():
    rep = gs.compute(CO, VOUCHERS, PARTIES, "2026-11-01", "2026-12-31")
    v = {r["number"] + r["type"]: r for r in rep["vouchers"]}
    assert (v["1Sales"]["taxable"], v["1Sales"]["rate"], v["1Sales"]["side"]) == (1000.0, 18.0, "output")
    assert (v["7Journal"]["taxable"], v["7Journal"]["rate"], v["7Journal"]["party"]) == (10000.0, 18.0, "Blue Star")   # TDS and party left out
    assert (v["8Journal"]["taxable"], v["8Journal"]["rate"]) == (20000.0, 5.0)
    assert (v["1Credit Note"]["taxable"], v["1Credit Note"]["gst"], v["1Credit Note"]["return"]) == (-500.0, -90.0, True)
    rates = {(r["side"], r["rate"]): r for r in rep["by_rate"]}
    assert rates[("input", 18.0)]["IGST"] == 1800 and rates[("input", 5.0)]["taxable"] == 20000
    assert rates[("output", 18.0)]["taxable"] == 500.0 and rates[("output", 18.0)]["count"] == 2              # 1,000 sale less the 500 return


def test_checks_flag_mixed_and_unequal_halves():
    bad = [V("2026-11-20", "Journal", "9", [("Item", -1000), ("Input IGST", -90), ("Input CGST", -45), ("Sup", 1135)]),
           V("2026-11-21", "Sales", "2", [("Cust", -1190), ("Sales", 1000), ("Output CGST", 100), ("Output SGST", 90)])]
    kinds = [c["kind"] for c in gs.compute(CO, bad, ["Sup", "Cust"], "2026-11-01", "2026-11-30")["checks"]]
    assert kinds == ["mixed", "halves"]


def test_excel_has_every_sheet():
    from openpyxl import load_workbook
    rep = gs.compute(CO, VOUCHERS, PARTIES, "2026-11-01", "2026-12-31", [{"ref": "Z-1", "supplier": "Zed", "date": "2026-11-02", "gst": 18}])
    wb = load_workbook(io.BytesIO(gs.to_xlsx(rep)))
    assert wb.sheetnames == ["By month", "By rate", "Vouchers", "To check"]


# ----------------------------------------------------------------------------- the endpoint

@pytest.fixture
def fake(monkeypatch, TestingSessionLocal):
    calls = []
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: [CO])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"vendors": ["Blue Star", "Kokila"], "customers": ["Asha Stores"]})
    monkeypatch.setattr(tally_gateway, "fetch_gst_vouchers", lambda c, f, t: calls.append((c, f, t)) or [v for v in VOUCHERS if f <= v["date"] <= t])
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.commit()
    yield calls
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.commit()


URL = f"/api/reports/gst-summary?company={CO}&date_from=2026-11-01&date_to=2026-11-30"


def test_endpoint_reads_the_period_and_lists_bills_whose_gst_is_inside_the_amount(client, superadmin_headers, fake, TestingSessionLocal):
    def entry(i, ref, gst):
        return TdsEntry(id=i, company=CO, supplier="Blue Star", group_key="blue star", tax_year="2026-27", bill_date="2026-11-12", invoice_no=ref,
                        gross_amount=11800, gst_amount=gst, base_amount=10000, mode="DEDUCT", outcome="DEDUCTED", rate=2, reason="r", tds_amount=200,
                        net_payable=11600, choice="{}", warnings="[]", snapshot="{}", status="posted", created_by="t", created_at=datetime.now())
    with TestingSessionLocal() as db:
        db.add_all([entry("G1", "OLD-INSIDE", 1800), entry("G2", "B-1", 1800), entry("G3", "NO-GST", 0)])
        db.commit()
    body = client.get(URL, headers=superadmin_headers).json()
    assert fake == [(CO, "2026-11-01", "2026-11-30")]
    assert body["totals"]["output"] == 180 and body["totals"]["input"] == 1800
    inside = [c for c in body["checks"] if c["kind"] == "inside"]
    assert len(inside) == 1 and "OLD-INSIDE" in inside[0]["text"]                       # B-1 has its IGST line in Tally; NO-GST has none to claim
    x = client.get(URL + "&format=xlsx", headers=superadmin_headers)
    assert x.status_code == 200 and x.content[:2] == b"PK" and "GST_summary_QA_Company_A_2026-11-01_2026-11-30.xlsx" in x.headers["content-disposition"]


def test_endpoint_refuses_a_bad_period_a_closed_company_and_people_without_reports(client, superadmin_headers, customer_a_headers, fake):
    assert client.get(f"/api/reports/gst-summary?company={CO}&date_from=2026-12-01&date_to=2026-11-01", headers=superadmin_headers).status_code == 422
    assert client.get(URL.replace(CO, "Not_Open"), headers=superadmin_headers).status_code in (403, 409)
    assert client.get(URL, headers=customer_a_headers).status_code == 403
