"""Multi-line invoices with custom GST, invoice prefix, offline invoices / receipts (Pending),
sorting and Excel downloads, all-customers summary and statement export."""

from __future__ import annotations

import io

import pytest

from backend.app.models import AppSetting, PendingEntry
from backend.app.services import customer_posting as cp
from backend.app.services import invoices, tally_gateway, voucher_folders
from src import tally_service


def _sale(vno, ref, d, amt, cust="Asha Traders"):
    return {"type": "Sales", "voucher_no": vno, "master_id": f"S{vno}", "ref": ref, "date": d, "bill_amount": amt, "paid_amount": 0.0,
            "is_note": False, "narration": "", "item": "Sales", "ledgers": [cust, "Sales"],
            "allocations": [{"name": ref, "type": "New Ref", "amount": amt, "due_date": ""}]}


def _rcpt(vno, ref, d, amt, cust="Asha Traders"):
    return {"type": "Receipt", "voucher_no": vno, "master_id": f"R{vno}", "ref": "", "date": d, "bill_amount": 0.0, "paid_amount": amt,
            "is_note": False, "narration": "", "item": "Canara Bank", "ledgers": [cust, "Canara Bank"],
            "allocations": [{"name": ref, "type": "Agst Ref", "amount": amt, "due_date": ""}]}


@pytest.fixture
def tally(monkeypatch, tmp_path, TestingSessionLocal):
    state = {"online": True, "posted": [], "receipts": [], "masters": [],
             "tx": {"Asha Traders": [_sale("1", "INV/2026-27/004", "20261101", 5000.0), _rcpt("1", "INV/2026-27/004", "20261102", 1000.0)],
                    "Bala Stores": [_sale("2", "B-9", "20261001", 9000.0, "Bala Stores")]}}
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        db.query(AppSetting).filter(AppSetting.key.like("invoice_%")).delete(synchronize_session=False)
        db.commit()
    tally_gateway.clear_read_cache()
    def ensure():
        if not state["online"]:
            from fastapi import HTTPException
            raise HTTPException(503, "Tally Prime is offline")
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", ensure)
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: state["online"])
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["QA_Company_A"])
    masters = {"customers": ["Asha Traders", "Bala Stores"], "debtor_groups": ["Sundry Debtors"], "income_ledgers": ["Sales", "Service Income"],
               "tax_ledgers": ["Output CGST", "Output SGST"], "cash": ["Cash"], "bank_ledgers": ["Canara Bank"],
               "all_ledgers": ["Asha Traders", "Bala Stores", "Sales", "Canara Bank", "Cash"],
               "ledger_details": {"Asha Traders": {"parent": "Sundry Debtors"}, "Sales": {"parent": "Sales Accounts"}}}
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: masters)
    monkeypatch.setattr(tally_gateway, "fetch_masters_or_last_known", lambda c: (masters, "2026-11-24 10:00"))
    monkeypatch.setattr(tally_gateway, "fetch_customer_transactions", lambda c, names: {n: state["tx"].get(n, []) for n in names})
    monkeypatch.setattr(tally_gateway, "execute_tally_write", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(tally_service, "create_master_if_new", lambda c, kind, name, parent, billwise=False, h=None, p=None:
                        state["masters"].append((kind, name, parent)) or {"success": True})

    def post_inv(company, d, customer, no, sales, taxable, taxes, days, **kw):
        state["posted"].append({"customer": customer, "no": no, "lines": kw.get("lines"), "taxes": taxes, "tag": kw.get("narration_tag")})
        total = sum(a for _n, a in (kw.get("lines") or [])) + sum(a for _n, a in taxes)
        state["tx"].setdefault(customer, []).append(_sale(str(len(state["posted"]) + 10), no, d.replace("-", ""), total, customer))
        tally_gateway.clear_read_cache()
        return {"success": True}

    def post_rec(company, d, customer, received, account, **kw):
        state["receipts"].append({"customer": customer, "invoice": kw.get("invoice_ref"), "amount": received, "tag": kw.get("narration_tag")})
        return {"success": True, "total_settled": received}
    monkeypatch.setattr(tally_service, "post_sales_invoice", post_inv)
    monkeypatch.setattr(tally_service, "post_single_receipt", post_rec)
    monkeypatch.setattr(tally_service, "find_voucher_by_tag", lambda c, d, tag, host=None, port=None: {"voucher_no": "9", "type": "Sales", "date": d})
    monkeypatch.setattr(tally_service, "voucher_with_tag_exists", lambda *a, **k: False)
    monkeypatch.setattr(voucher_folders, "vouchers_root", lambda: (tmp_path / "v").mkdir(exist_ok=True) or tmp_path / "v")
    yield state
    tally_gateway.clear_read_cache()


INV = {"company": "QA_Company_A", "customer": "Asha Traders", "invoice_date": "2026-11-01",
       "lines": [{"ledger": "Sales", "description": "Books", "amount": 1000, "gst_rate": 18},
                 {"ledger": "Service Income", "description": "Coaching", "amount": 2000, "gst_rate": 0.25},
                 {"ledger": "Sales", "description": "Pens", "amount": 500}]}


# ----------------------------------------------------------------------------- lines and GST

def test_invoice_figures_any_gst_rate_per_line():
    f = cp.invoice_figures(cp.InvoiceRequest(**INV))
    assert f["taxable"] == 3500.0
    assert f["taxes"] == [("CGST", 92.5), ("SGST", 92.5)]  # 90 + 2.5 each (18 % of 1000, 0.25 % of 2000)
    assert f["total"] == 3685.0
    inter = cp.invoice_figures(cp.InvoiceRequest(**{**INV, "gst_kind": "inter"}))
    assert inter["taxes"] == [("IGST", 185.0)]


def test_old_one_line_form_still_works():
    r = cp.InvoiceRequest(company="X", customer="A", invoice_date="2026-11-01", sales_ledger="Sales", amount=100, gst_rate=5)
    assert [(ln.ledger, ln.amount, ln.gst_rate) for ln in r.lines] == [("Sales", 100.0, 5.0)]
    with pytest.raises(ValueError):
        cp.InvoiceRequest(company="X", customer="A", invoice_date="2026-11-01")


def test_multi_line_invoice_posts_each_ledger(client, superadmin_headers, tally):
    r = client.post("/api/customers/invoices", json=INV, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    p = tally["posted"][-1]
    assert p["lines"] == [("Sales", 1500.0), ("Service Income", 2000.0)]  # same ledger added up
    assert p["taxes"] == [("Output CGST", 92.5), ("Output SGST", 92.5)] and r.json()["total"] == 3685.0


def test_sales_invoice_xml_has_every_line(monkeypatch):
    import xml.etree.ElementTree as ET
    sent = []
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    res = tally_service.post_sales_invoice("PK", "2026-11-01", "Asha", "I-1", "Sales", 0, [("Output IGST", 30)], 30,
                                           lines=[("Sales", 100), ("Service Income", 200)])
    e = [(x.findtext("LEDGERNAME"), x.findtext("AMOUNT")) for x in ET.fromstring(sent[-1]).findall(".//ALLLEDGERENTRIES.LIST")]
    assert e == [("Asha", "-330.00"), ("Sales", "100.00"), ("Service Income", "200.00"), ("Output IGST", "30.00")]
    assert res["total"] == 330.0


# ----------------------------------------------------------------------------- prefix

def test_invoice_prefix(client, superadmin_headers, customer_a_headers, tally):
    url = "/api/settings/invoice-prefix"
    assert client.get(url + "?company=QA_Company_A", headers=superadmin_headers).json()["prefix"] == "INV"
    assert client.put(url, json={"company": "QA_Company_A", "prefix": "SK"}, headers=customer_a_headers).status_code == 403
    r = client.put(url, json={"company": "QA_Company_A", "prefix": " sk/ "}, headers=superadmin_headers).json()
    assert r["prefix"] == "sk" and r["example"].startswith("sk/")
    assert client.put(url, json={"company": "QA_Company_A", "prefix": "//"}, headers=superadmin_headers).status_code == 422
    s = client.get("/api/customers/invoice-setup?company=QA_Company_A&invoice_date=2026-11-01", headers=superadmin_headers).json()
    assert s["next_invoice_no"] == "sk/2026-27/001"
    assert invoices.highest(["sk/2026-27/007"], "sk/2026-27/") == 7


# ----------------------------------------------------------------------------- offline

def test_invoice_and_receipt_saved_offline_then_posted_in_order(client, superadmin_headers, tally):
    client.get("/api/customers/invoice-setup?company=QA_Company_A&invoice_date=2026-11-01", headers=superadmin_headers)  # sees 004
    tally["online"] = False
    inv = client.post("/api/customers/invoices", json={**INV, "customer": "New Student"}, headers=superadmin_headers).json()
    assert inv["queued"] and inv["invoice_no"] == "INV/2026-27/005"  # number reserved now (Tally had 004)
    inv2 = client.post("/api/customers/invoices", json=INV, headers=superadmin_headers).json()
    assert inv2["invoice_no"] == "INV/2026-27/006"
    rec = client.post("/api/customers/receipts", json={"company": "QA_Company_A", "customer": "Asha Traders", "invoice_ref": "INV/2026-27/006",
                                                       "receipt_mode": "UPI", "receipt_date": "2026-11-02", "amount": 500,
                                                       "bank_account": "Canara Bank", "instrument_ref": "UPI123456789"},
                      headers=superadmin_headers).json()
    assert rec["queued"] and tally["posted"] == [] and tally["receipts"] == []
    # shown in Unpaid Invoices while offline (last copy + saved ones)
    tally_gateway.remember("unpaid_invoices|qa_company_a", [{"company": "QA_Company_A", "vendor": "Asha Traders", "ref": "INV/2026-27/004",
                                                           "date": "20261101", "amount": 4000.0, "original_amount": 5000.0,
                                                           "paid_amount": 1000.0, "voucher_no": "1", "payments": [], "tally_due": ""}])
    u = client.get("/api/customers/unpaid?company=QA_Company_A", headers=superadmin_headers).json()
    assert u["as_of"] and {(i["ref"], i["pending"]) for i in u["items"]} >= {("INV/2026-27/004", False), ("INV/2026-27/005", True)}
    # Tally back: invoices first, then the receipt
    tally["online"] = True
    out = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert out["posted"] == 3, [r.get("error") for r in out["results"]]
    assert [p["no"] for p in tally["posted"]] == ["INV/2026-27/005", "INV/2026-27/006"]
    assert tally["receipts"][-1]["invoice"] == "INV/2026-27/006" and tally["receipts"][-1]["tag"].startswith("TF-")
    assert ("LEDGER", "New Student", "Sundry Debtors") in tally["masters"]


def test_receipt_waits_for_its_offline_invoice(client, superadmin_headers, tally):
    tally["online"] = False
    inv = client.post("/api/customers/invoices", json=INV, headers=superadmin_headers).json()
    client.post("/api/customers/receipts", json={"company": "QA_Company_A", "customer": "Asha Traders", "invoice_ref": inv["invoice_no"],
                                                 "receipt_mode": "Cash", "receipt_date": "2026-11-02", "amount": 100}, headers=superadmin_headers)
    tally["online"] = True
    monkey_fail = tally_service.post_sales_invoice
    tally_service.post_sales_invoice = lambda *a, **k: {"success": False, "line_error": "Voucher date is not valid"}
    try:
        out = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    finally:
        tally_service.post_sales_invoice = monkey_fail
    errors = sorted(r["error"] or "" for r in out["results"])
    assert out["posted"] == 0 and any("Waiting for its invoice" in e for e in errors) and any("EDU" in e for e in errors)


def test_offline_receipt_rules_still_apply(client, superadmin_headers, tally):
    tally["online"] = False
    r = client.post("/api/customers/receipts", json={"company": "QA_Company_A", "customer": "Asha Traders", "receipt_mode": "Cash",
                                                     "receipt_date": "2026-11-02", "amount": 250000}, headers=superadmin_headers)
    assert r.status_code == 409 and "s.269ST" in r.text
    r = client.post("/api/customers/receipts", json={"company": "QA_Company_A", "customer": "Asha Traders", "receipt_mode": "UPI",
                                                     "receipt_date": "2026-11-02", "amount": 100, "bank_account": "Canara Bank",
                                                     "instrument_ref": "1"}, headers=superadmin_headers)
    assert r.status_code == 422


def test_saved_invoice_and_receipt_can_be_edited_in_pending(client, superadmin_headers, tally):
    tally["online"] = False
    q = client.post("/api/customers/invoices", json=INV, headers=superadmin_headers).json()
    pid, no = q["pending_id"], q["invoice_no"]
    # change the lines: the reserved number, the customer and the company stay
    r = client.put(f"/api/pending/{pid}", json={**INV, "invoice_no": "",
                                                "lines": [{"ledger": "Service Income", "amount": 2000, "gst_rate": 0}]}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    row = next(x for x in client.get("/api/pending", headers=superadmin_headers).json() if x["id"] == pid)
    assert (row["kind"], row["amount"], row["ref"]) == ("invoice", 2000.0, no)
    bad = client.put(f"/api/pending/{pid}", json={**INV, "invoice_date": "not a date"}, headers=superadmin_headers)
    assert bad.status_code in (409, 422)
    # a receipt: amount, date and mode can change; who and which invoice cannot
    rq = client.post("/api/customers/receipts", json={"company": "QA_Company_A", "customer": "Asha Traders", "invoice_ref": no, "receipt_mode": "Cash",
                                                      "receipt_date": "2026-11-02", "amount": 100}, headers=superadmin_headers).json()
    r2 = client.put(f"/api/pending/{rq['pending_id']}", json={"customer": "Bala Stores", "invoice_ref": "X", "receipt_mode": "UPI", "amount": 250,
                                                              "bank_account": "Canara Bank", "instrument_ref": "UPI123456789"}, headers=superadmin_headers)
    assert r2.status_code == 200, r2.text
    row2 = next(x for x in client.get("/api/pending", headers=superadmin_headers).json() if x["id"] == rq["pending_id"])
    assert (row2["vendor"], row2["amount"]) == ("Asha Traders", 250.0)
    assert client.put(f"/api/pending/{rq['pending_id']}", json={"receipt_mode": "UPI", "bank_account": "", "instrument_ref": ""},
                      headers=superadmin_headers).status_code == 422            # a UPI receipt still needs its reference
    # Tally back: the edited entries are what gets posted
    tally["online"] = True
    out = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert out["posted"] == 2, [r.get("error") for r in out["results"]]
    assert tally["receipts"][-1]["amount"] == 250 and sum(a for _n, a in tally["posted"][-1]["lines"]) == 2000


# ----------------------------------------------------------------------------- lists, summary, Excel

def test_unpaid_invoices_sort_and_excel(client, superadmin_headers, tally):
    from openpyxl import load_workbook
    url = "/api/customers/unpaid?company=QA_Company_A"
    assert [i["ref"] for i in client.get(url + "&sort=amount_high", headers=superadmin_headers).json()["items"]] == ["B-9", "INV/2026-27/004"]
    assert [i["ref"] for i in client.get(url + "&sort=date_old", headers=superadmin_headers).json()["items"]] == ["B-9", "INV/2026-27/004"]
    x = client.get(url + "&format=xlsx", headers=superadmin_headers)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    rows = [r for r in load_workbook(io.BytesIO(x.content))["Unpaid invoices"].iter_rows(values_only=True)]
    assert rows[-1][0] == "Total" and rows[-1][7] == 13000.0


def test_unpaid_bills_sort_and_excel(client, superadmin_headers, monkeypatch):
    from backend.app.routers import bills as bills_router
    data = [{"company": "QA_Company_A", "vendor": "Zed", "ref": "Z-1", "date": "20261101", "amount": 50.0, "original_amount": 50.0, "tally_due": ""},
            {"company": "QA_Company_A", "vendor": "Amit", "ref": "A-1", "date": "20261001", "amount": 900.0, "original_amount": 900.0, "tally_due": ""}]
    monkeypatch.setattr(bills_router, "fetch_unpaid_bills_or_last_known", lambda c: ([dict(d) for d in data], None))
    url = "/api/bills/unpaid?company=QA_Company_A&page_size=50"
    assert [b["ref"] for b in client.get(url + "&sort=amount_high", headers=superadmin_headers).json()["items"]] == ["A-1", "Z-1"]
    assert [b["ref"] for b in client.get(url + "&sort=name", headers=superadmin_headers).json()["items"]] == ["A-1", "Z-1"]
    items = client.get(url + "&sort=date_new", headers=superadmin_headers).json()["items"]
    assert [b["ref"] for b in items] == ["Z-1", "A-1"] and items[0]["date"] == "20261101"  # date left as it was
    x = client.get(url + "&format=xlsx", headers=superadmin_headers)
    assert x.status_code == 200 and x.content[:2] == b"PK" and "Unpaid_bills_QA_Company_A" in x.headers["content-disposition"]


def test_all_customers_summary_and_statement_excel(client, superadmin_headers, tally):
    from openpyxl import load_workbook
    s = client.get("/api/customers/summary?company=QA_Company_A", headers=superadmin_headers).json()
    assert [(c["customer"], c["invoiced"], c["received"], c["balance"]) for c in s["customers"]] == [
        ("Bala Stores", 9000.0, 0.0, 9000.0), ("Asha Traders", 5000.0, 1000.0, 4000.0)]
    assert s["totals"]["balance"] == 13000.0
    x = client.get("/api/customers/statement-export?company=QA_Company_A", headers=superadmin_headers)
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Customers", "Invoices", "Receipts and notes"]
    one = load_workbook(io.BytesIO(client.get("/api/customers/statement-export?company=QA_Company_A&customer=Asha%20Traders",
                                              headers=superadmin_headers).content))
    assert one.sheetnames == ["Invoices", "Receipts and notes"]
    rec = [r for r in one["Receipts and notes"].iter_rows(values_only=True) if r and r[0] == "02-11-2026"]
    assert rec[0][1:6] == ("Asha Traders", "INV/2026-27/004", "Receipt 1", "Money", 1000.0)
