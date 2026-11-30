"""Customers (debtors): reading invoices / receipts, Receive Payment rules and posting."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from fastapi import HTTPException

from backend.app.models import AppSetting, User
from backend.app.services import receipts, tally_gateway, voucher_folders
from src import tally_service

RULES = {"writeoff_limit": 100.0, "cash_limit": 200000.0}


# ----------------------------------------------------------------------------- Tally layer

def test_customer_side_reads_sales_as_invoices_and_receipts_as_received():
    xml = """<ENVELOPE><BODY><DATA><COLLECTION>
      <VOUCHER><DATE>20261101</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><VOUCHERNUMBER>1</VOUCHERNUMBER><MASTERID>30</MASTERID>
        <REFERENCE>INV-1</REFERENCE>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Asha Traders</LEDGERNAME><AMOUNT>-11800.00</AMOUNT>
          <BILLALLOCATIONS.LIST><NAME>INV-1</NAME><BILLTYPE>New Ref</BILLTYPE>
            <BILLCREDITPERIOD JD="46326" P="30 Days">30 Days</BILLCREDITPERIOD><AMOUNT>-11800.00</AMOUNT></BILLALLOCATIONS.LIST>
        </ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales</LEDGERNAME><AMOUNT>11800.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
      <VOUCHER><DATE>20261102</DATE><VOUCHERTYPENAME>Receipt</VOUCHERTYPENAME><VOUCHERNUMBER>4</VOUCHERNUMBER><MASTERID>31</MASTERID>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Asha Traders</LEDGERNAME><AMOUNT>5000.00</AMOUNT>
          <BILLALLOCATIONS.LIST><NAME>INV-1</NAME><BILLTYPE>Agst Ref</BILLTYPE><AMOUNT>5000.00</AMOUNT></BILLALLOCATIONS.LIST>
        </ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Cash</LEDGERNAME><AMOUNT>-5000.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
    </COLLECTION></DATA></BODY></ENVELOPE>"""
    out = tally_service._party_transactions(ET.fromstring(xml), {"asha traders"}, side="customer")["asha traders"]
    inv, rec = out
    assert (inv["type"], inv["bill_amount"], inv["paid_amount"], inv["master_id"]) == ("Sales", 11800.0, 0.0, "30")
    assert inv["allocations"][0]["due_date"] == "2026-12-01"
    assert (rec["type"], rec["bill_amount"], rec["paid_amount"], rec["ledgers"]) == ("Receipt", 0.0, 5000.0, ["Asha Traders", "Cash"])


@pytest.fixture
def sent(monkeypatch):
    box = []
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: box.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    return box


def _entries(xml):
    v = ET.fromstring(xml).find(".//VOUCHER")
    return v, [(e.findtext("LEDGERNAME"), e.findtext("ISDEEMEDPOSITIVE"), e.findtext("AMOUNT"),
                [(a.findtext("NAME"), a.findtext("BILLTYPE"), a.findtext("AMOUNT")) for a in e.findall("BILLALLOCATIONS.LIST")])
               for e in v.findall("ALLLEDGERENTRIES.LIST")]


def test_receipt_xml_with_tds_and_writeoff(sent):
    res = tally_service.post_single_receipt("PK", "2026-11-02", "Asha Traders", 10600, "Canara Bank", invoice_ref="INV-1",
                                            tds_amount=1180, tds_ledger="TDS Receivable", writeoff_amount=20,
                                            writeoff_ledger="Discount Allowed", narration_tag="TF-1")
    v, e = _entries(sent[-1])
    assert v.attrib["VCHTYPE"] == "Receipt" and v.findtext("DATE") == "20261102" and "[TF-1]" in v.findtext("NARRATION")
    # the format a real TallyPrime accepted: customer credited 11,800 against INV-1, three debits
    assert e == [("Asha Traders", "No", "11800.00", [("INV-1", "Agst Ref", "11800.00")]),
                 ("Canara Bank", "Yes", "-10600.00", []), ("TDS Receivable", "Yes", "-1180.00", []),
                 ("Discount Allowed", "Yes", "-20.00", [])]
    assert res["success"] and res["total_settled"] == 11800.0


def test_receipt_without_invoice_is_on_account(sent):
    tally_service.post_single_receipt("PK", "2026-11-02", "Asha Traders", 2500, "Cash")
    _v, e = _entries(sent[-1])
    assert e == [("Asha Traders", "No", "2500.00", [("On Account", "On Account", "2500.00")]), ("Cash", "Yes", "-2500.00", [])]


# ----------------------------------------------------------------------------- rules

INVOICE = {"ref": "INV-1", "amount": 11800.0}


@pytest.mark.parametrize("rec,tds,wo,inv,ref,msg", [
    (12000, 0, 0, INVOICE, "INV-1", "more than the invoice balance"),
    (11500, 0, 300, INVOICE, "INV-1", "Only up to ₹100.00 can be written off"),
    (10000, 0, 50, INVOICE, "INV-1", "write-off can only clear the last small difference"),
    (500, 0, 10, None, "", "only be written off against an invoice"),
])
def test_amount_rules(rec, tds, wo, inv, ref, msg):
    with pytest.raises(HTTPException) as e:
        receipts.check_amounts(rec, tds, wo, inv, ref, RULES)
    assert e.value.status_code == 422 and msg in e.value.detail


def test_amounts_that_fit():
    assert receipts.check_amounts(10600, 1180, 20, INVOICE, "INV-1", RULES) == 11800.0
    assert receipts.check_amounts(5000, 0, 0, INVOICE, "INV-1", RULES) == 5000.0     # part
    assert receipts.check_amounts(50000, 0, 0, None, "", RULES) == 50000.0           # advance


def test_cash_rule_269st():
    receipts.check_cash(199999, 0, "Asha", "02-11-2026")
    for amount, today in ((200000, 0), (150000, 50000), (1, 199999)):
        with pytest.raises(HTTPException) as e:
            receipts.check_cash(amount, today, "Asha", "02-11-2026")
        assert e.value.status_code == 409 and e.value.detail["code"] == "cash_receipt_limit"
        assert "s.269ST" in e.value.detail["message"]


def test_cash_received_on_one_day():
    txs = [{"date": "20261102", "paid_amount": 60000.0, "ledgers": ["Asha", "Cash"]},
           {"date": "20261102", "paid_amount": 9000.0, "ledgers": ["Asha", "Canara Bank"]},
           {"date": "20261101", "paid_amount": 7000.0, "ledgers": ["Asha", "Cash"]},
           {"date": "20261102", "bill_amount": 5.0, "paid_amount": 0.0, "ledgers": ["Asha", "Sales"]}]
    assert receipts.cash_received_on(txs, "2026-11-02", {"cash"}) == 60000.0


# ----------------------------------------------------------------------------- API

def _sale(vno, ref, d, amt, due=""):
    return {"type": "Sales", "voucher_no": vno, "master_id": f"S{vno}", "ref": ref, "date": d, "bill_amount": amt,
            "paid_amount": 0.0, "narration": "", "item": "Sales", "ledgers": ["Asha Traders", "Sales"],
            "allocations": [{"name": ref, "type": "New Ref", "amount": amt, "due_date": due}]}


def _rcpt(vno, ref, d, amt, cash=False):
    return {"type": "Receipt", "voucher_no": vno, "master_id": f"R{vno}", "ref": "", "date": d, "bill_amount": 0.0,
            "paid_amount": amt, "narration": "", "item": "Cash" if cash else "Canara Bank",
            "ledgers": ["Asha Traders", "Cash" if cash else "Canara Bank"],
            "allocations": [{"name": ref, "type": "Agst Ref", "amount": amt, "due_date": ""}]}


@pytest.fixture
def tally(monkeypatch, tmp_path, TestingSessionLocal):
    state = {"tx": {"Asha Traders": [_sale("1", "INV-1", "20261001", 11800.0), _sale("2", "INV-2", "20261101", 50000.0, "2026-11-26"),
                                     _rcpt("1", "INV-1", "20261102", 5000.0), _rcpt("2", "On Account", "20261124", 150000.0, cash=True)]},
             "posted": [], "ledgers_created": []}
    tally_gateway.clear_read_cache()
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("credit_days%")).delete(synchronize_session=False)
        db.query(AppSetting).filter(AppSetting.key == "receipt_rules").delete()
        db.commit()
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: True)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["QA_Company_A"])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {
        "customers": ["Asha Traders"], "vendors": [], "cash": ["Cash"],
        "all_ledgers": ["Asha Traders", "Cash", "Canara Bank", "Sales", "TDS Receivable"], "bank_ledgers": ["Canara Bank"]})
    monkeypatch.setattr(tally_gateway, "fetch_customer_transactions",
                        lambda c, names: {n: state["tx"].get(n, []) for n in names})
    monkeypatch.setattr(tally_gateway, "execute_tally_write", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda c, name, group, h=None, p=None: state["ledgers_created"].append((name, group)))

    def post(company, date, customer, received, account, **kw):
        kw.pop("billwise", None)
        state["posted"].append({"date": date, "customer": customer, "received": received, "account": account, **kw})
        return {"success": True, "total_settled": received + kw.get("tds_amount", 0) + kw.get("writeoff_amount", 0)}
    monkeypatch.setattr(tally_service, "post_single_receipt", post)
    monkeypatch.setattr(tally_service, "find_voucher_by_tag", lambda c, d, tag, host=None, port=None:
                        {"voucher_no": "9", "type": "Receipt", "date": "20261102"})
    monkeypatch.setattr(voucher_folders, "vouchers_root", lambda: (tmp_path / "v").mkdir(exist_ok=True) or tmp_path / "v")
    yield state
    tally_gateway.clear_read_cache()


BODY = {"company": "QA_Company_A", "customer": "Asha Traders", "invoice_ref": "INV-1", "receipt_mode": "UPI",
        "receipt_date": "2026-11-02", "amount": 6000, "bank_account": "Canara Bank", "instrument_ref": "123456789012"}


def test_unpaid_invoices_with_due_dates_and_late_filter(client, superadmin_headers, tally):
    from backend.app.services import unpaid_bills
    real = unpaid_bills.add_due
    unpaid_bills.add_due = lambda rows, terms, today=None: real(rows, terms, today or "2026-11-20")  # fixed 'today'
    try:
        _unpaid_invoices_checks(client, superadmin_headers, tally)
    finally:
        unpaid_bills.add_due = real


def _unpaid_invoices_checks(client, superadmin_headers, tally):
    url = "/api/customers/unpaid?company=QA_Company_A"
    body = client.get(url, headers=superadmin_headers).json()
    inv = {i["ref"]: i for i in body["items"]}
    assert (inv["INV-1"]["amount"], inv["INV-1"]["paid_amount"], inv["INV-1"]["due_date"]) == (6800.0, 5000.0, "2026-10-31")
    assert inv["INV-2"]["due_date"] == "2026-11-26"  # Tally's own due date
    late = client.get(url + "&due=late", headers=superadmin_headers).json()
    assert [i["ref"] for i in late["items"]] == ["INV-1"] and late["late_total"] == 6800.0


def test_customer_statement(client, superadmin_headers, tally):
    st = client.get("/api/customers/Asha%20Traders/statement?company=QA_Company_A", headers=superadmin_headers).json()
    rows = {r["invoice_ref"]: r for r in st["invoices"]}
    assert (rows["INV-1"]["status"], rows["INV-1"]["received"], rows["INV-1"]["balance"]) == ("Partly received", 5000.0, 6800.0)
    assert rows["INV-1"]["receipts"] == [{"vch_no": "1", "date": "2026-11-02", "amount": 5000.0, "ref": "", "type": "Receipt", "is_note": False, "master_id": "R1", "can_delete": True, "can_edit": False}]
    assert rows["INV-2"]["status"] == "Not received" and rows["INV-2"]["due_date"] == "2026-11-26"
    assert [a["amount"] for a in st["advances"]] == [150000.0]  # on account
    assert (st["total_invoiced"], st["total_received"], st["balance"]) == (61800.0, 155000.0, -93200.0)
    assert st["last_received"] == "2026-11-02" or st["last_received"] > "2026-11-02"   # newest money received, advances included
    assert st["oldest_late_days"] >= 0 and st["avg_pay_days"] is None                    # nothing fully paid yet


def test_receive_against_invoice_with_tds_and_writeoff(client, superadmin_headers, tally):
    res = client.post("/api/customers/receipts", json={**BODY, "amount": 6100, "tds_amount": 680, "writeoff_amount": 20},
                      headers=superadmin_headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["voucher_no"] == "9" and body["settled"] == 6800.0 and body["invoice_balance_after"] == 0.0
    p = tally["posted"][-1]
    assert (p["invoice_ref"], p["account"], p["tds_ledger"], p["writeoff_ledger"]) == ("INV-1", "Canara Bank", "TDS Receivable", "Discount Allowed")
    assert tally["ledgers_created"] == [("Discount Allowed", "Indirect Expenses")]  # existing TDS ledger left alone
    assert "Ref/Inst No: 123456789012" in p["narration"] and "[Against Invoice: INV-1]" in p["narration"]
    from src.audit_service import get_audit_logs
    assert "Received Rs. 6,100.00 from Asha Traders" in get_audit_logs(company="QA_Company_A", action="RECEIPT_POSTED", limit=1)[0]["diff_summary"]


def test_receive_on_account(client, superadmin_headers, tally):
    res = client.post("/api/customers/receipts", json={**BODY, "invoice_ref": "", "amount": 25000}, headers=superadmin_headers)
    assert res.status_code == 201 and tally["posted"][-1]["invoice_ref"] == "" and res.json()["invoice_balance_after"] is None


@pytest.mark.parametrize("change,code,text", [
    ({"amount": 7000}, 422, "more than the invoice balance"),
    ({"invoice_ref": "INV-9"}, 409, "is not open in Tally"),
    ({"customer": "Nobody"}, 422, "is not a customer"),
    ({"instrument_ref": "12"}, 422, "UPI Reference must be exactly 12"),
    ({"bank_account": "HDFC Bank"}, 422, "'HDFC Bank' is not a bank ledger"),
    ({"receipt_mode": "Cash", "invoice_ref": "", "amount": 200000, "bank_account": None, "instrument_ref": None}, 409, "s.269ST"),
])
def test_receipt_refusals(client, superadmin_headers, tally, change, code, text):
    res = client.post("/api/customers/receipts", json={**BODY, **change}, headers=superadmin_headers)
    assert res.status_code == code, res.text
    detail = res.json()["detail"]
    assert text in (detail["message"] if isinstance(detail, dict) else detail)
    assert tally["posted"] == []


def test_cash_same_day_total_counts_tally(client, superadmin_headers, tally):
    # 1,50,000 cash already received on 24-11 (in Tally); 50,000 more the same day would reach 2 lakh
    body = {**BODY, "receipt_mode": "Cash", "invoice_ref": "", "receipt_date": "2026-11-24", "amount": 50000,
            "bank_account": None, "instrument_ref": None}
    res = client.post("/api/customers/receipts", json=body, headers=superadmin_headers)
    assert res.status_code == 409 and "already paid ₹1,50,000.00" not in res.text and "150,000.00" in res.text
    ok = client.post("/api/customers/receipts", json={**body, "amount": 49999}, headers=superadmin_headers)
    assert ok.status_code == 201 and tally["posted"][-1]["account"] == "Cash"


def _perms(TestingSessionLocal, perms):
    with TestingSessionLocal() as db:
        u = db.query(User).filter(User.username == "qa_customer_a").first()
        old, u.permissions = u.permissions, perms
        db.commit()
        return old


def test_permissions(client, customer_a_headers, tally, TestingSessionLocal):
    old = _perms(TestingSessionLocal, "add_bill")
    try:
        assert client.get("/api/customers/unpaid?company=QA_Company_A", headers=customer_a_headers).status_code == 403
        assert client.post("/api/customers/receipts", json=BODY, headers=customer_a_headers).status_code == 403
        _perms(TestingSessionLocal, "customers")
        assert client.get("/api/customers/unpaid?company=QA_Company_A", headers=customer_a_headers).status_code == 200
        assert client.post("/api/customers/receipts", json=BODY, headers=customer_a_headers).status_code == 403
        _perms(TestingSessionLocal, "customers,receive_payment")
        assert client.post("/api/customers/receipts", json=BODY, headers=customer_a_headers).status_code == 201
        assert client.get("/api/customers/unpaid?company=QA_Company_B", headers=customer_a_headers).status_code == 403
    finally:
        _perms(TestingSessionLocal, old)


def test_writeoff_limit_setting(client, superadmin_headers, customer_a_headers, tally):
    assert client.get("/api/settings/receipt-rules", headers=customer_a_headers).json()["writeoff_limit"] == 100.0
    assert client.put("/api/settings/receipt-rules", json={"writeoff_limit": 500}, headers=customer_a_headers).status_code == 403
    assert client.put("/api/settings/receipt-rules", json={"writeoff_limit": 500}, headers=superadmin_headers).json()["writeoff_limit"] == 500.0
    res = client.post("/api/customers/receipts", json={**BODY, "amount": 6400, "writeoff_amount": 400}, headers=superadmin_headers)
    assert res.status_code == 201


def test_unpaid_bills_late_filter(client, superadmin_headers, monkeypatch, TestingSessionLocal):
    from backend.app.routers import bills as bills_router
    rows = [{"company": "QA_Company_A", "vendor": "Blue Star", "ref": "B-1", "date": "20261001", "amount": 100.0,
             "original_amount": 100.0, "voucher_no": "1", "tally_due": ""},
            {"company": "QA_Company_A", "vendor": "Blue Star", "ref": "B-2", "date": "20991101", "amount": 50.0,
             "original_amount": 50.0, "voucher_no": "2", "tally_due": ""}]
    monkeypatch.setattr(bills_router, "fetch_unpaid_bills_or_last_known", lambda comps: ([dict(r) for r in rows], None))
    body = client.get("/api/bills/unpaid?company=QA_Company_A&page_size=50", headers=superadmin_headers).json()
    b1 = next(i for i in body["items"] if i["ref"] == "B-1")
    assert b1["due_date"] == "2026-10-31" and b1["overdue_days"] and b1["overdue_days"] > 0
    late = client.get("/api/bills/unpaid?company=QA_Company_A&due=late", headers=superadmin_headers).json()
    assert [i["ref"] for i in late["items"]] == ["B-1"] and late["total_amount"] == 100.0


def test_customers_and_suppliers_inside_sub_groups(monkeypatch):
    """'Student' under group 'Students' (inside Sundry Debtors) is a customer (seen on a real company)."""
    parents = {"students": "sundry debtors", "school students": "students", "sundry debtors": "current assets",
               "local suppliers": "sundry creditors", "sundry creditors": "current liabilities"}
    assert tally_service._is_under("School Students", "sundry debtors", parents)
    assert tally_service._is_under("Sundry Debtors", "sundry debtors", parents)
    assert not tally_service._is_under("Local Suppliers", "sundry debtors", parents)
    assert not tally_service._is_under("", "sundry debtors", parents)
    assert not tally_service._is_under("a", "x", {"a": "b", "b": "a"})  # a loop never hangs

    ledgers = """<ENVELOPE><BODY><DATA><COLLECTION>
      <LEDGER NAME="Student"><PARENT>Students</PARENT><CLOSINGBALANCE>-15000</CLOSINGBALANCE></LEDGER>
      <LEDGER NAME="Asha Traders"><PARENT>Sundry Debtors</PARENT><CLOSINGBALANCE>0</CLOSINGBALANCE></LEDGER>
      <LEDGER NAME="Ravi Stores"><PARENT>Local Suppliers</PARENT><CLOSINGBALANCE>0</CLOSINGBALANCE></LEDGER>
      <LEDGER NAME="SBI Current"><PARENT>Bank Accounts</PARENT><CLOSINGBALANCE>0</CLOSINGBALANCE></LEDGER>
    </COLLECTION></DATA></BODY></ENVELOPE>"""
    groups = """<ENVELOPE><BODY><DATA><COLLECTION>
      <GROUP NAME="Students"><PARENT>Sundry Debtors</PARENT></GROUP>
      <GROUP NAME="Local Suppliers"><PARENT>Sundry Creditors</PARENT></GROUP>
    </COLLECTION></DATA></BODY></ENVELOPE>"""
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)
    monkeypatch.setattr(tally_service, "get_open_companies", lambda h=None, p=None: ["SK LLP"])
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: groups if b"TFGroups" in x else ledgers)
    m = tally_service.get_master_ledgers("SK LLP")
    assert m["customers"] == ["Asha Traders", "Student"]
    assert "Ravi Stores" in m["vendors"] and "Student" not in m["vendors"]
    assert m["bank_ledgers"] == ["SBI Current"]
