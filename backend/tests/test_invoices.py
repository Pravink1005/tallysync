"""Add Invoice: numbering, optional GST, new customer / group / ledger created, Tally format."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from backend.app.models import AppSetting, User
from backend.app.services import invoices, tally_gateway, voucher_folders
from src import tally_service


# ----------------------------------------------------------------------------- pure

def test_financial_year_and_series():
    assert invoices.financial_year("2026-11-24") == "2026-27"
    assert invoices.financial_year("2027-03-31") == "2026-27"
    assert invoices.financial_year("2027-04-01") == "2027-28"
    assert invoices.series("2026-11-24") == "INV/2026-27/"


def test_highest_number_in_series():
    refs = ["INV/2026-27/007", "INV/2026-27/012", "INV/2025-26/099", "QV-1", "inv/2026-27/003"]
    assert invoices.highest(refs, "INV/2026-27/") == 12


@pytest.mark.parametrize("rate,kind,lines", [
    (18, "intra", [("CGST", 90.0), ("SGST", 90.0)]),
    (18, "inter", [("IGST", 180.0)]),
    (5, "intra", [("CGST", 25.0), ("SGST", 25.0)]),
])
def test_gst_lines(rate, kind, lines):
    assert invoices.gst_lines(1000, rate, kind) == lines


def test_tax_ledger_prefers_existing_output_ledgers():
    have = ["Input CGST", "Output CGST 9%", "SGST Payable", "Rent"]
    assert invoices.tax_ledger("CGST", have) == ("Output CGST 9%", False)
    assert invoices.tax_ledger("SGST", have) == ("SGST Payable", False)
    assert invoices.tax_ledger("IGST", have) == ("Output IGST", True)


# ----------------------------------------------------------------------------- Tally XML

@pytest.fixture
def sent(monkeypatch):
    box = []
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: box.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    return box


def test_sales_invoice_xml_with_gst(sent):
    res = tally_service.post_sales_invoice("PK", "2026-11-01", "New Student", "INV/2026-27/001", "Course Fees", 1000,
                                           [("Output CGST", 90), ("Output SGST", 90)], 30, narration="Course fee", narration_tag="TF-1")
    v = ET.fromstring(sent[-1]).find(".//VOUCHER")
    assert v.attrib["VCHTYPE"] == "Sales" and v.findtext("REFERENCE") == "INV/2026-27/001" and v.findtext("NARRATION") == "Course fee [TF-1]"
    e = [(x.findtext("LEDGERNAME"), x.findtext("ISDEEMEDPOSITIVE"), x.findtext("AMOUNT")) for x in v.findall("ALLLEDGERENTRIES.LIST")]
    # the format a real TallyPrime accepted: customer debited the total, sales and GST credited
    assert e == [("New Student", "Yes", "-1180.00"), ("Course Fees", "No", "1000.00"),
                 ("Output CGST", "No", "90.00"), ("Output SGST", "No", "90.00")]
    a = v.find("ALLLEDGERENTRIES.LIST/BILLALLOCATIONS.LIST")
    assert (a.findtext("NAME"), a.findtext("BILLTYPE"), a.findtext("AMOUNT")) == ("INV/2026-27/001", "New Ref", "-1180.00")
    assert a.find("BILLCREDITPERIOD").attrib == {"JD": "46326", "P": "30 Days"}
    assert res["total"] == 1180.0


def test_create_master_only_creates(sent):
    tally_service.create_master_if_new("PK", "LEDGER", 'Ravi "R" & Sons', "Students", True)
    m = ET.fromstring(sent[-1]).find(".//LEDGER")
    assert m.attrib == {"NAME": 'Ravi "R" & Sons', "ACTION": "Create"}  # never Alter
    assert (m.findtext("PARENT"), m.findtext("ISBILLWISEON")) == ("Students", "Yes")
    tally_service.create_master_if_new("PK", "GROUP", "Students", "Sundry Debtors")
    g = ET.fromstring(sent[-1]).find(".//GROUP")
    assert g.attrib["ACTION"] == "Create" and g.findtext("PARENT") == "Sundry Debtors" and g.find("ISBILLWISEON") is None


# ----------------------------------------------------------------------------- API

@pytest.fixture
def tally(monkeypatch, tmp_path, TestingSessionLocal):
    state = {"masters": [], "posted": [], "tx": {"Asha Traders": [
        {"type": "Sales", "voucher_no": "1", "ref": "INV/2026-27/004", "date": "20261101", "bill_amount": 500.0, "paid_amount": 0.0,
         "allocations": [{"name": "INV/2026-27/004", "amount": 500.0, "due_date": ""}], "ledgers": []}]}}
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("invoice_counter|%")).delete(synchronize_session=False)
        db.commit()
    tally_gateway.clear_read_cache()
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: True)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["QA_Company_A"])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {
        "customers": ["Asha Traders"], "debtor_groups": ["Students", "Sundry Debtors"], "income_ledgers": ["Sales"],
        "tax_ledgers": ["Output CGST"], "ledger_details": {"Asha Traders": {"parent": "Sundry Debtors"}, "Sales": {"parent": "Sales Accounts"},
                                                         "Blue Star": {"parent": "Sundry Creditors"}, "Output CGST": {"parent": "Duties & Taxes"}}})
    monkeypatch.setattr(tally_gateway, "fetch_customer_transactions", lambda c, names: {n: state["tx"].get(n, []) for n in names})
    monkeypatch.setattr(tally_gateway, "execute_tally_write", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(tally_service, "create_master_if_new", lambda c, kind, name, parent, billwise=False, h=None, p=None:
                        state["masters"].append((kind, name, parent, billwise)) or {"success": True})

    def post(company, d, customer, no, sales, taxable, taxes, days, narration="", narration_tag="", host=None, port=None, billwise=True, lines=None):
        state["posted"].append({"date": d, "customer": customer, "no": no, "sales": sales, "taxable": taxable, "taxes": taxes,
                                "days": days, "lines": lines})
        return {"success": True, "total": sum(a for _n, a in lines) + sum(a for _n, a in taxes)}
    monkeypatch.setattr(tally_service, "post_sales_invoice", post)
    monkeypatch.setattr(tally_service, "find_voucher_by_tag", lambda c, d, tag, host=None, port=None:
                        {"voucher_no": "9", "type": "Sales", "date": "20261101"})
    monkeypatch.setattr(voucher_folders, "vouchers_root", lambda: (tmp_path / "v").mkdir(exist_ok=True) or tmp_path / "v")
    yield state
    tally_gateway.clear_read_cache()


BODY = {"company": "QA_Company_A", "customer": "Asha Traders", "invoice_date": "2026-11-01", "sales_ledger": "Sales", "amount": 1000}


def test_setup_gives_next_number_after_tally(client, superadmin_headers, tally):
    s = client.get("/api/customers/invoice-setup?company=QA_Company_A&invoice_date=2026-11-01", headers=superadmin_headers).json()
    assert s["next_invoice_no"] == "INV/2026-27/005" and s["customer_groups"] == ["Students", "Sundry Debtors"]
    assert s["income_ledgers"] == ["Sales"] and s["gst_rates"] == [5.0, 12.0, 18.0, 28.0]


def test_existing_customer_automatic_number_no_gst(client, superadmin_headers, tally):
    r = client.post("/api/customers/invoices", json=BODY, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    b = r.json()
    assert (b["invoice_no"], b["total"], b["voucher_no"], b["created"]) == ("INV/2026-27/005", 1000.0, "9", [])
    assert tally["masters"] == [] and tally["posted"][-1]["taxes"] == [] and tally["posted"][-1]["days"] == 30
    # the next one continues the series (remembered even before Tally shows it)
    assert client.post("/api/customers/invoices", json=BODY, headers=superadmin_headers).json()["invoice_no"] == "INV/2026-27/006"


def test_new_customer_new_group_new_ledger_with_gst(client, superadmin_headers, tally):
    body = {**BODY, "customer": "  Ravi   Kumar ", "customer_group": "Batch 2026", "sales_ledger": "Course Fees",
            "gst_rate": 18, "gst_kind": "intra", "credit_days": 15, "invoice_no": "FEE-77"}
    r = client.post("/api/customers/invoices", json=body, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert tally["masters"] == [("GROUP", "Batch 2026", "Sundry Debtors", False), ("LEDGER", "Ravi Kumar", "Batch 2026", True),
                                ("LEDGER", "Course Fees", "Sales Accounts", False), ("LEDGER", "Output SGST", "Duties & Taxes", False)]
    p = tally["posted"][-1]
    assert (p["customer"], p["no"], p["sales"], p["days"]) == ("Ravi Kumar", "FEE-77", "Course Fees", 15)
    assert p["taxes"] == [("Output CGST", 90.0), ("Output SGST", 90.0)] and r.json()["total"] == 1180.0
    from src.audit_service import get_audit_logs
    logs = [x["diff_summary"] for x in get_audit_logs(company="QA_Company_A", action="INVOICE_CREATED", limit=50)]
    log = next(x for x in logs if "FEE-77" in x)
    assert "Invoice FEE-77 to Ravi Kumar for Rs. 1,180.00 (incl. GST Rs. 180.00)" in log and "created group Batch 2026" in log


def test_new_customer_in_existing_group(client, superadmin_headers, tally):
    client.post("/api/customers/invoices", json={**BODY, "customer": "Meena", "customer_group": "students"}, headers=superadmin_headers)
    assert tally["masters"] == [("LEDGER", "Meena", "Students", True)]


@pytest.mark.parametrize("change,code,text", [
    ({"invoice_no": "inv/2026-27/004"}, 409, "already in Tally"),
    ({"customer": "Blue Star"}, 409, "under 'Sundry Creditors'"),
    ({"sales_ledger": "Asha Traders"}, 409, "not a sales / income ledger"),
    ({"gst_rate": 150}, 422, "less than or equal to 100"),
    ({"amount": 0}, 422, ""),
])
def test_refusals(client, superadmin_headers, tally, change, code, text):
    r = client.post("/api/customers/invoices", json={**BODY, **change}, headers=superadmin_headers)
    assert r.status_code == code, r.text
    assert text in str(r.json()["detail"]) and tally["posted"] == [] and tally["masters"] == []


def test_permission(client, customer_a_headers, tally, TestingSessionLocal):
    with TestingSessionLocal() as db:
        u = db.query(User).filter(User.username == "qa_customer_a").first()
        old, u.permissions = u.permissions, "receive_payment,customers"
        db.commit()
    try:
        assert client.post("/api/customers/invoices", json=BODY, headers=customer_a_headers).status_code == 403
        with TestingSessionLocal() as db:
            db.query(User).filter(User.username == "qa_customer_a").first().permissions = "add_invoice"
            db.commit()
        assert client.post("/api/customers/invoices", json=BODY, headers=customer_a_headers).status_code == 201
    finally:
        with TestingSessionLocal() as db:
            db.query(User).filter(User.username == "qa_customer_a").first().permissions = old
            db.commit()


def test_a_new_sales_ledger_goes_under_the_chosen_tally_group(client, superadmin_headers, tally):
    body = {**BODY, "sales_ledger": "", "amount": 0, "lines": [{"ledger": "Interest Earned", "group": "Indirect Incomes", "amount": 100}]}
    r = client.post("/api/customers/invoices", json=body, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert tally["masters"] == [("LEDGER", "Interest Earned", "Indirect Incomes", False)]


def test_a_new_sales_ledger_cannot_go_under_a_group_that_is_not_income(client, superadmin_headers, tally):
    body = {**BODY, "sales_ledger": "", "amount": 0, "lines": [{"ledger": "Oddity", "group": "Fixed Assets", "amount": 100}]}
    r = client.post("/api/customers/invoices", json=body, headers=superadmin_headers)
    assert r.status_code == 422 and "not an income group" in r.json()["detail"]
    assert tally["masters"] == [] and tally["posted"] == []


def test_a_new_income_group_is_made_before_its_ledger(client, superadmin_headers, tally):
    body = {**BODY, "sales_ledger": "", "amount": 0,
            "lines": [{"ledger": "Hall Rent", "group": "Hall Income", "group_parent": "Sales Accounts", "amount": 100}]}
    r = client.post("/api/customers/invoices", json=body, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert tally["masters"] == [("GROUP", "Hall Income", "Sales Accounts", False), ("LEDGER", "Hall Rent", "Hall Income", False)]


def test_gst_included_sends_the_exact_gst_so_the_total_matches(client, superadmin_headers, tally):
    # Rs. 1,180 and Rs. 100, both with 18% GST inside
    body = {**BODY, "sales_ledger": "", "amount": 0, "lines": [
        {"ledger": "Sales", "amount": 1000, "gst_rate": 18, "gst_amount": 180},
        {"ledger": "Sales", "amount": 84.75, "gst_rate": 18, "gst_amount": 15.25}]}
    r = client.post("/api/customers/invoices", json=body, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert r.json()["total"] == 1280.0
    assert round(sum(a for _n, a in tally["posted"][-1]["taxes"]), 2) == 195.25
    assert [a for _n, a in tally["posted"][-1]["taxes"]] == [97.63, 97.62]      # 90 + 7.63 and 90 + 7.62, as on screen


def test_a_gst_amount_that_does_not_fit_the_rate_is_refused(client, superadmin_headers, tally):
    body = {**BODY, "sales_ledger": "", "amount": 0, "lines": [{"ledger": "Sales", "amount": 1000, "gst_rate": 18, "gst_amount": 500}]}
    assert client.post("/api/customers/invoices", json=body, headers=superadmin_headers).status_code == 422
    assert tally["posted"] == []


def test_a_copy_of_the_invoice_can_be_attached(client, superadmin_headers, tally, monkeypatch, tmp_path):
    from backend.app.services import attachments
    monkeypatch.setattr(attachments, "attachments_root", lambda: tmp_path)
    up = client.post("/api/attachments", data={"company": "QA_Company_A"}, files={"file": ("inv.pdf", b"%PDF-1.4 test", "application/pdf")},
                     headers=superadmin_headers)
    assert up.status_code == 201, up.text
    r = client.post("/api/customers/invoices", json={**BODY, "attachment_ids": [up.json()["id"]]}, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    files = client.get(f"/api/attachments?company=QA_Company_A&ref={r.json()['invoice_no']}", headers=superadmin_headers).json()
    assert [(f["kind"], f["original_name"] if "original_name" in f else f["name"]) for f in files] == [("invoice", "inv.pdf")]


def test_offline_invoice_links_attachment_to_pending_and_survives_posting(client, superadmin_headers, tally, monkeypatch, tmp_path):
    from backend.app.services import attachments, tally_gateway
    monkeypatch.setattr(attachments, "attachments_root", lambda: tmp_path)
    up = client.post("/api/attachments", data={"company": "QA_Company_A"}, files={"file": ("inv_off.pdf", b"%PDF-1.4 off", "application/pdf")},
                     headers=superadmin_headers)
    assert up.status_code == 201, up.text
    att_id = up.json()["id"]
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda *a, **k: False)
    r = client.post("/api/customers/invoices", json={**BODY, "invoice_no": "INV-OFF-1", "attachment_ids": [att_id]}, headers=superadmin_headers)
    assert r.status_code == 201 and r.json()["queued"] is True
    queued = client.get("/api/attachments?company=QA_Company_A&ref=INV-OFF-1", headers=superadmin_headers).json()
    assert len(queued) == 1 and queued[0]["status"] == "active"
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda *a, **k: True)
    post = client.post("/api/pending/post", json={"ids": [r.json()["pending_id"]]}, headers=superadmin_headers)
    assert post.status_code == 200 and post.json()["posted"] == 1
    files = client.get("/api/attachments?company=QA_Company_A&ref=INV-OFF-1", headers=superadmin_headers).json()
    assert [(f["kind"], f["name"], f["status"]) for f in files] == [("invoice", "inv_off.pdf", "active")]
