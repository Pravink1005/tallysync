"""Bills & Payments report: date range, one supplier or all, paid and remaining."""

from __future__ import annotations

import io
import json
import xml.etree.ElementTree as ET

import pytest

from backend.app.models import PendingEntry, User
from backend.app.services import supplier_report, tally_gateway
from src import tally_service


def _bill(vno, ref, d, amt):
    return {"type": "Journal", "voucher_no": vno, "ref": ref, "date": d, "bill_amount": amt, "paid_amount": 0.0,
            "narration": f"Bill {ref}", "item": "Course", "allocations": [{"name": ref, "type": "New Ref", "amount": amt}]}


def _pay(vno, target, d, amt, inst="", mode="UPI"):
    return {"type": "Payment", "voucher_no": vno, "ref": inst, "date": d, "bill_amount": 0.0, "paid_amount": amt,
            "narration": f"Payment to X ({mode}) [Against Bill: {target}]", "item": "Canara Bank",
            "allocations": [{"name": target, "type": "Agst Ref" if target != "On Account" else "On Account", "amount": amt}]}


# Blue Star: an October bill (paid in November), two November bills (one paid, one part paid),
# an advance in November and a December payment. Kokila: one unpaid November bill.
DATA = {
    "Blue Star": [
        _bill("1", "BS-OCT", "20261015", 3000.0),
        _bill("2", "BS-1", "20261101", 15000.0),
        _bill("3", "BS-3", "20261105", 1000.0),
        _pay("1", "BS-OCT", "20261102", 3000.0, "512345678901"),
        _pay("2", "BS-1", "20261110", 15000.0, "998877665544"),
        _pay("3", "On Account", "20261112", 5000.0, mode="Cash"),
        _pay("4", "BS-3", "20261120", 400.0, "111122223333"),
        _pay("5", "BS-3", "20261205", 100.0, "222233334444"),
    ],
    "Kokila": [_bill("7", "K-9", "20261103", 2500.0)],
    "Idle Supplier": [],
}


def test_bills_view_paid_and_remaining_per_bill():
    rep = supplier_report.compute("PK", DATA, "2026-11-01", "2026-11-30", today="2026-11-24")
    bills = {b["bill_ref"]: b for b in rep["bills"]}
    assert set(bills) == {"BS-1", "BS-3", "K-9"}  # only bills dated in November
    assert (bills["BS-1"]["paid"], bills["BS-1"]["balance"], bills["BS-1"]["status_label"]) == (15000.0, 0.0, "Paid")
    # paid as of today: the December payment of 100 also counts
    assert (bills["BS-3"]["paid"], bills["BS-3"]["balance"], bills["BS-3"]["status_label"]) == (500.0, 500.0, "Partly paid")
    assert [p["vch_no"] for p in bills["BS-3"]["payments"]] == ["4", "5"]
    assert bills["BS-3"]["payments"][0] == {"vch_no": "4", "date": "2026-11-20", "amount": 400.0,
                                            "ref": "111122223333", "mode": "UPI", "type": "Payment", "is_note": False}
    assert bills["BS-3"]["age_days"] == 19 and bills["BS-1"]["age_days"] is None
    assert (bills["K-9"]["paid"], bills["K-9"]["balance"], bills["K-9"]["status_label"]) == (0.0, 2500.0, "Not paid")
    assert [a["vch_no"] for a in rep["advances"]] == ["3"]
    assert [s["vendor"] for s in rep["suppliers"]] == ["Blue Star", "Kokila"]  # idle supplier left out


def test_summary_and_ledger_view_match_tally_by_voucher_date():
    rep = supplier_report.compute("PK", DATA, "2026-11-01", "2026-11-30", today="2026-11-24")
    bs = rep["suppliers"][0]
    assert (bs["bills_count"], bs["bills_amount"], bs["paid_on_bills"], bs["balance_on_bills"]) == (2, 16000.0, 15500.0, 500.0)
    assert bs["unpaid_count"] == 1 and bs["oldest_unpaid_days"] == 19 and bs["advances"] == 5000.0
    # ledger: opening = October bill; November = 2 bills, 4 payments (incl. October bill's payment and advance)
    assert (bs["opening_due"], bs["billed_in_period"], bs["paid_in_period"], bs["closing_due"]) == (3000.0, 16000.0, 23400.0, -4400.0)
    assert [(e["vch_type"], e["vch_no"], e["balance"]) for e in bs["ledger"]] == [
        ("Journal", "2", 18000.0), ("Payment", "1", 15000.0), ("Journal", "3", 16000.0),
        ("Payment", "2", 1000.0), ("Payment", "3", -4000.0), ("Payment", "4", -4400.0)]
    t = rep["totals"]
    assert (t["bills_count"], t["bills_amount"], t["paid_on_bills"], t["balance_on_bills"]) == (3, 18500.0, 15500.0, 3000.0)
    assert t["closing_due"] == -4400.0 + 2500.0


@pytest.mark.parametrize("status,refs", [("paid", {"BS-1"}), ("part", {"BS-3"}), ("unpaid", {"K-9"}),
                                         ("open", {"BS-3", "K-9"}), ("all", {"BS-1", "BS-3", "K-9"})])
def test_status_filter(status, refs):
    rep = supplier_report.compute("PK", DATA, "2026-11-01", "2026-11-30", status=status, today="2026-11-24")
    assert {b["bill_ref"] for b in rep["bills"]} == refs


def test_one_day_period_and_period_with_nothing():
    rep = supplier_report.compute("PK", DATA, "2026-11-05", "2026-11-05", today="2026-11-24")
    assert [b["bill_ref"] for b in rep["bills"]] == ["BS-3"]
    empty = supplier_report.compute("PK", {"Kokila": DATA["Kokila"]}, "2027-01-01", "2027-01-31", today="2027-02-01")
    # Kokila still owes 2,500 from before: shown in "all" (opening due), not as a bill of the period
    assert empty["bills"] == [] and empty["suppliers"][0]["opening_due"] == 2500.0
    assert supplier_report.compute("PK", {"Kokila": DATA["Kokila"]}, "2027-01-01", "2027-01-31",
                                   status="unpaid", today="2027-02-01")["suppliers"] == []


def test_dates_in_any_tally_format():
    assert supplier_report.iso("20261101") == "2026-11-01"
    assert supplier_report.iso("2026-11-01") == "2026-11-01"
    assert supplier_report.iso("01-11-2026") == "2026-11-01"
    assert supplier_report.iso("N/A") == ""


def test_exports_are_real_pdf_and_excel():
    rep = supplier_report.compute("PK", DATA, "2026-11-01", "2026-11-30", today="2026-11-24")
    rep["pending"] = [{"kind": "Bill", "vendor": "Kokila", "date": "2026-11-21", "ref": "K-10", "amount": 700.0,
                       "mode": "", "status": "waiting"}]
    pdf = supplier_report.to_pdf(rep)
    assert pdf.startswith(b"%PDF") and len(pdf) > 2000
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(supplier_report.to_xlsx(rep)))
    assert wb.sheetnames == ["Summary", "Bills", "Not against a bill", "Not in Tally yet"]
    rows = [tuple(r) for r in wb["Bills"].iter_rows(values_only=True)]
    header = rows.index(next(r for r in rows if r and r[0] == "Bill date"))
    assert rows[header + 1][:9] == ("01-11-2026", "Blue Star", "BS-1", "Journal 2", "Course", 15000, 15000, 0, "Paid")
    assert rows[-1][0] == "Total" and rows[-1][5:8] == (18500, 15500, 3000)


def test_party_transactions_reads_each_supplier_from_one_tally_reply():
    xml = """<ENVELOPE><BODY><DATA><COLLECTION>
      <VOUCHER><DATE>20261101</DATE><VOUCHERTYPENAME>Journal</VOUCHERTYPENAME><VOUCHERNUMBER>5</VOUCHERNUMBER>
        <NARRATION>Bill QV-1</NARRATION><REFERENCE>QV-1</REFERENCE>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Course</LEDGERNAME><AMOUNT>-1000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Blue Star</LEDGERNAME><AMOUNT>1000.00</AMOUNT>
          <BILLALLOCATIONS.LIST><NAME>QV-1</NAME><BILLTYPE>New Ref</BILLTYPE><AMOUNT>1000.00</AMOUNT></BILLALLOCATIONS.LIST>
        </ALLLEDGERENTRIES.LIST></VOUCHER>
      <VOUCHER><DATE>20261102</DATE><VOUCHERTYPENAME>Payment</VOUCHERTYPENAME><VOUCHERNUMBER>6</VOUCHERNUMBER>
        <NARRATION>x</NARRATION><REFERENCE>UTR1</REFERENCE>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Kokila</LEDGERNAME><AMOUNT>-400.00</AMOUNT>
          <BILLALLOCATIONS.LIST><NAME>K-1</NAME><BILLTYPE>Agst Ref</BILLTYPE><AMOUNT>-400.00</AMOUNT></BILLALLOCATIONS.LIST>
        </ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Canara Bank</LEDGERNAME><AMOUNT>400.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
    </COLLECTION></DATA></BODY></ENVELOPE>"""
    out = tally_service._party_transactions(ET.fromstring(xml), {"blue star", "kokila"})
    assert [(t["voucher_no"], t["bill_amount"], t["item"]) for t in out["blue star"]] == [("5", 1000.0, "Course")]
    k = out["kokila"][0]
    assert (k["voucher_no"], k["paid_amount"], k["ref"], k["item"]) == ("6", 400.0, "UTR1", "Canara Bank")
    assert k["allocations"] == [{"name": "K-1", "type": "Agst Ref", "amount": 400.0, "due_date": ""}]


# ----------------------------------------------------------------------------- API

@pytest.fixture
def fake_tally(monkeypatch):
    calls = []
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["QA_Company_A", "QA_Company_B"])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"vendors": list(DATA)})

    def tx(company, vendors):
        calls.append((company, tuple(vendors)))
        return {v: DATA.get(v, []) for v in vendors}
    monkeypatch.setattr(tally_gateway, "fetch_supplier_transactions", tx)
    return calls


URL = "/api/reports/bills-payments?company=QA_Company_A&date_from=2026-11-01&date_to=2026-11-30"


def test_api_all_suppliers_in_one_tally_read(client, superadmin_headers, fake_tally):
    res = client.get(URL, headers=superadmin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(fake_tally) == 1 and fake_tally[0][0] == "QA_Company_A"
    assert {b["bill_ref"] for b in body["bills"]} == {"BS-1", "BS-3", "K-9"} and body["vendor"] is None


def test_api_one_supplier_and_status(client, superadmin_headers, fake_tally):
    body = client.get(URL + "&vendor=Kokila&status=unpaid", headers=superadmin_headers).json()
    assert [s["vendor"] for s in body["suppliers"]] == ["Kokila"] and body["vendor"] == "Kokila"
    assert fake_tally[-1][1] == ("Kokila",)


def test_api_downloads(client, superadmin_headers, fake_tally):
    pdf = client.get(URL + "&format=pdf", headers=superadmin_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert 'filename="Bills_Payments_QA_Company_A_All_2026-11-01_2026-11-30.pdf"' in pdf.headers["content-disposition"]
    xlsx = client.get(URL + "&format=xlsx&vendor=Blue Star", headers=superadmin_headers)
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    assert "Blue_Star" in xlsx.headers["content-disposition"]


def test_api_rejects_bad_period_and_closed_company(client, superadmin_headers, fake_tally):
    bad = client.get("/api/reports/bills-payments?company=QA_Company_A&date_from=2026-11-30&date_to=2026-11-01",
                     headers=superadmin_headers)
    assert bad.status_code == 422 and "From date" in bad.json()["detail"]
    closed = client.get(URL.replace("QA_Company_A", "Not_Open_Co"), headers=superadmin_headers)
    assert closed.status_code == 409 and "not open in Tally" in closed.json()["detail"]
    assert fake_tally == []  # nothing read from Tally


def test_api_lists_entries_saved_offline_in_the_period(client, superadmin_headers, fake_tally, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        db.add(PendingEntry(id="TF-REP00001", kind="bill", company="QA_Company_A", status="waiting",
                            payload=json.dumps({"vendor": "Kokila", "ref": "K-10", "date": "2026-11-21", "amount": 700}),
                            tally_host="127.0.0.2", tally_port=9555, created_by="superadmin", created_role="admin"))
        db.add(PendingEntry(id="TF-REP00002", kind="bill", company="QA_Company_A", status="waiting",
                            payload=json.dumps({"vendor": "Kokila", "ref": "K-11", "date": "2026-12-21", "amount": 1}),
                            tally_host="127.0.0.2", tally_port=9555, created_by="superadmin", created_role="admin"))
        db.commit()
    try:
        body = client.get(URL, headers=superadmin_headers).json()
        assert [(p["kind"], p["ref"], p["amount"]) for p in body["pending"]] == [("Bill", "K-10", 700.0)]
    finally:
        with TestingSessionLocal() as db:
            db.query(PendingEntry).delete()
            db.commit()


def _set_perms(TestingSessionLocal, username, perms):
    with TestingSessionLocal() as db:
        u = db.query(User).filter(User.username == username).first()
        old, u.permissions = u.permissions, perms
        db.commit()
        return old


def test_api_needs_reports_permission_and_company_access(client, customer_a_headers, fake_tally, TestingSessionLocal):
    old = _set_perms(TestingSessionLocal, "qa_customer_a", "unpaid_bills,add_bill")
    try:
        assert client.get(URL, headers=customer_a_headers).status_code == 403
        _set_perms(TestingSessionLocal, "qa_customer_a", "unpaid_bills,add_bill,reports")
        assert client.get(URL, headers=customer_a_headers).status_code == 200
        other = client.get(URL.replace("QA_Company_A", "QA_Company_B"), headers=customer_a_headers)
        assert other.status_code == 403
    finally:
        _set_perms(TestingSessionLocal, "qa_customer_a", old)


def test_reports_permission_granted_once_to_users_who_see_statements(TestingSessionLocal):
    from backend.app.main import _grant_reports_permission_once
    from backend.app.models import AppSetting
    old_a = _set_perms(TestingSessionLocal, "qa_customer_a", "add_bill,all_suppliers")
    old_b = _set_perms(TestingSessionLocal, "qa_customer_b", "pay_bill")
    try:
        with TestingSessionLocal() as db:
            db.query(AppSetting).filter(AppSetting.key == "perm_reports_granted").delete()
            db.commit()
            _grant_reports_permission_once(db)
            perms = {u.username: u.permissions for u in db.query(User).all()}
            assert perms["qa_customer_a"] == "add_bill,all_suppliers,reports"
            assert perms["qa_customer_b"] == "pay_bill"  # cannot see statements: not given
            assert perms["admin"] == "ALL"
        _set_perms(TestingSessionLocal, "qa_customer_a", "add_bill,all_suppliers")
        with TestingSessionLocal() as db:
            _grant_reports_permission_once(db)  # only once
            assert db.query(User).filter(User.username == "qa_customer_a").first().permissions == "add_bill,all_suppliers"
    finally:
        _set_perms(TestingSessionLocal, "qa_customer_a", old_a)
        _set_perms(TestingSessionLocal, "qa_customer_b", old_b)


# ----------------------------------------------------------------------------- Supplier Statements: Excel with all the information

SX = "/api/vendors/statement-export?company=QA_Company_A"


def _sheets(res):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(res.content))
    return {ws.title: [[c for c in r] for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}


def test_statement_excel_one_supplier_has_every_bill_payment_and_the_ledger(client, superadmin_headers, fake_tally):
    res = client.get(SX + "&vendor=Blue Star", headers=superadmin_headers)
    assert res.status_code == 200 and res.content[:2] == b"PK"
    assert 'filename="Supplier_statement_QA_Company_A_Blue_Star.xlsx"' in res.headers["content-disposition"]
    assert fake_tally[-1][1] == ("Blue Star",)
    sh = _sheets(res)
    assert list(sh) == ["Bills", "Payments", "Not against a bill", "Ledger"]                      # one supplier: no all-suppliers summary
    bills = [r for r in sh["Bills"] if r[2] in ("BS-OCT", "BS-1", "BS-3")]
    assert {r[2] for r in bills} == {"BS-OCT", "BS-1", "BS-3"}                                    # every bill, not just one month
    bs3 = next(r for r in bills if r[2] == "BS-3")
    assert (bs3[5], bs3[6], bs3[8], bs3[9]) == (1000.0, 500.0, 500.0, "Partly paid")               # amount, paid, still to pay, status
    pay = [r for r in sh["Payments"] if r[2] == "BS-3"]
    assert [(r[5], r[7]) for r in pay] == [(400.0, "111122223333"), (100.0, "222233334444")]       # both payments with their UTR
    assert [(r[2], r[3]) for r in sh["Not against a bill"][4:]] == [("Payment 3", 5000)]
    assert len([r for r in sh["Ledger"] if r[1] == "Blue Star"]) == 8                              # 3 bills + 5 payments


def test_statement_excel_all_suppliers_adds_a_summary_with_totals(client, superadmin_headers, fake_tally):
    res = client.get(SX, headers=superadmin_headers)
    assert res.status_code == 200 and "Supplier_statement_QA_Company_A_All.xlsx" in res.headers["content-disposition"]
    assert len(fake_tally) == 1                                                                   # one Tally read for everyone
    sh = _sheets(res)
    assert list(sh)[0] == "Suppliers"
    rows = {r[0]: r for r in sh["Suppliers"] if r[0]}
    assert rows["Kokila"][2] == 2500.0 and rows["Kokila"][5] == 2500.0
    assert rows["Total"][5] == rows["Blue Star"][5] + rows["Kokila"][5]


def test_statement_excel_carries_gst_and_tds_where_tallyflow_recorded_them(client, superadmin_headers, fake_tally, monkeypatch):
    from types import SimpleNamespace
    te = SimpleNamespace(gst_amount=180.0, tds_amount=20.0, section_label="Rent - 393(1)", outcome="DEDUCTED")
    monkeypatch.setattr("backend.app.routers.vendors.tds_register.by_bills", lambda db, cos: {("qa_company_a", "k-9", "kokila"): te})
    sh = _sheets(client.get(SX + "&vendor=Kokila", headers=superadmin_headers))
    k9 = next(r for r in sh["Bills"] if r[2] == "K-9")
    assert (k9[14], k9[15], k9[16], k9[17]) == (180.0, 20.0, "Rent - 393(1)", "DEDUCTED")


def test_statement_excel_needs_the_supplier_statements_permission_and_an_open_company(client, superadmin_headers, customer_a_headers,
                                                                                         fake_tally, TestingSessionLocal):
    assert client.get(SX.replace("QA_Company_A", "Not_Open_Co"), headers=superadmin_headers).status_code == 409
    old = _set_perms(TestingSessionLocal, "qa_customer_a", "add_bill")
    try:
        assert client.get(SX, headers=customer_a_headers).status_code == 403
        _set_perms(TestingSessionLocal, "qa_customer_a", "add_bill,all_suppliers")
        assert client.get(SX, headers=customer_a_headers).status_code == 200
        assert client.get(SX.replace("QA_Company_A", "QA_Company_B"), headers=customer_a_headers).status_code == 403
    finally:
        _set_perms(TestingSessionLocal, "qa_customer_a", old)
