"""Edit and delete of sales invoices and receipts (Customers side), against a fake Tally that
refuses any delete that does not name the voucher's MasterID."""

from __future__ import annotations

import pytest

from backend.app.models import AppSetting
from backend.app.services import invoices, tally_gateway, unpaid_bills, voucher_folders
from src import tally_service
from src.audit_service import get_audit_logs

CO = "QA_Company_A"
CUST = "Asha Traders"


def sale(vno, ref, d, lines, taxes=(), cust=CUST):
    credits = [(n, a) for n, a in list(lines) + list(taxes)]
    total = round(sum(a for _n, a in credits), 2)
    return {"type": "Sales", "voucher_no": vno, "master_id": f"S{vno}", "ref": ref, "date": d, "bill_amount": total, "paid_amount": 0.0,
            "is_note": False, "narration": f"Invoice {ref} to {cust} [TF-AAAA{vno:0>4}]", "item": lines[0][0],
            "ledgers": [cust] + [n for n, _a in credits], "ledger_amounts": [[cust, -total]] + [[n, a] for n, a in credits],
            "allocations": [{"name": ref, "type": "New Ref", "amount": total, "due_date": "2026-12-01"}]}


def rcpt(vno, ref, d, amt, bank="Canara Bank", extra=(), cust=CUST):
    total = round(amt + sum(a for _n, a in extra), 2)
    return {"type": "Receipt", "voucher_no": vno, "master_id": f"R{vno}", "ref": "", "date": d, "bill_amount": 0.0, "paid_amount": total,
            "is_note": False, "narration": f"Received from {cust} [TF-BBBB{vno:0>4}]", "item": bank,
            "ledgers": [cust, bank] + [n for n, _a in extra], "ledger_amounts": [[cust, total], [bank, -amt]] + [[n, -a] for n, a in extra],
            "allocations": [{"name": ref, "type": "Agst Ref" if ref != "On Account" else "On Account", "amount": total, "due_date": ""}]}


@pytest.fixture
def tally(monkeypatch, tmp_path, TestingSessionLocal):
    state = {"tx": {CUST: [sale("1", "INV-1", "20261001", [("Sales", 10000.0)]),
                           sale("2", "INV-2", "20261101", [("Sales", 3000.0), ("Service Income", 2000.0)], [("Output CGST", 450.0), ("Output SGST", 450.0)]),
                           sale("3", "INV-3", "20261110", [("Sales", 800.0)]), rcpt("1", "INV-3", "20261111", 300.0),
                           sale("4", "INV-4", "20261112", [("Sales", 500.0)]), rcpt("2", "INV-4", "20261113", 500.0),
                           rcpt("3", "INV-1", "20261114", 1000.0, extra=[("TDS Receivable", 100.0)])]},
             "deleted": [], "fail_next_post": False, "calls": []}
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("invoice_%")).delete(synchronize_session=False)
        db.commit()
    tally_gateway.clear_read_cache()
    masters = {"customers": [CUST], "debtor_groups": ["Sundry Debtors"], "income_ledgers": ["Sales", "Service Income"],
               "tax_ledgers": ["Output CGST", "Output SGST", "Output IGST"], "cash": ["Cash"], "bank_ledgers": ["Canara Bank", "HDFC Bank"],
               "all_ledgers": [CUST, "Sales", "Service Income", "Canara Bank", "HDFC Bank", "Cash", "TDS Receivable"],
               "ledger_details": {CUST: {"parent": "Sundry Debtors"}, "Sales": {"parent": "Sales Accounts"}}}
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: True)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: [CO])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: masters)
    monkeypatch.setattr(tally_gateway, "fetch_customer_transactions", lambda c, names: {n: [dict(t) for t in state["tx"].get(n, [])] for n in names})
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices",
                        lambda cs: unpaid_bills.from_transactions(CO, {n: [dict(t) for t in v] for n, v in state["tx"].items()}, groups={}))
    monkeypatch.setattr(tally_gateway, "execute_tally_write", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(tally_service, "create_master_if_new", lambda *a, **k: {"success": True})
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda *a, **k: None)
    monkeypatch.setattr(tally_service, "find_voucher_by_tag", lambda c, d, tag, host=None, port=None: {"voucher_no": "9", "type": "Sales", "date": "20261101"})
    monkeypatch.setattr(voucher_folders, "vouchers_root", lambda: (tmp_path / "v").mkdir(exist_ok=True) or tmp_path / "v")

    def delete(company, vch_date, vch_type, vch_no, host=None, port=None, master_id=""):
        assert master_id, "a Tally voucher must only ever be deleted by its MasterID"
        state["calls"].append(("delete", vch_type, master_id))
        for txs in state["tx"].values():
            for t in txs:
                if t["master_id"] == master_id and t["type"] == vch_type:
                    txs.remove(t)
                    state["deleted"].append(master_id)
                    return {"deleted": 1}
        return {"deleted": 0, "line_error": "Voucher does not exist"}

    def post_inv(company, d, customer, no, sales, taxable, taxes, days, **kw):
        state["calls"].append(("post_invoice", no))
        if state["fail_next_post"]:
            state["fail_next_post"] = False
            return {"success": False, "line_error": "Tally said no"}
        lines = [(n, a) for n, a in kw.get("lines") or [(sales, taxable)]]
        v = sale(str(len(state["tx"][customer]) + 50), no, d.replace("-", ""), lines, [(n, a) for n, a in taxes], customer)
        v["allocations"][0]["due_date"] = "2026-12-01"
        state["tx"][customer].append(v)
        return {"success": True, "date": d.replace("-", ""), "total": v["bill_amount"]}

    def post_rec(company, d, customer, received, account, invoice_ref="", tds_amount=0.0, tds_ledger="", writeoff_amount=0.0,
                 writeoff_ledger="", narration="", narration_tag="", host=None, port=None, billwise=True, **bank):
        state["calls"].append(("post_receipt", invoice_ref or "On Account", received))
        if state["fail_next_post"]:
            state["fail_next_post"] = False
            return {"success": False, "line_error": "Tally said no"}
        extra = [(n, a) for n, a in ((tds_ledger, tds_amount), (writeoff_ledger, writeoff_amount)) if a]
        v = rcpt(str(len(state["tx"][customer]) + 70), invoice_ref or "On Account", d.replace("-", ""), received, account, extra, customer)
        state["tx"][customer].append(v)
        return {"success": True, "date": d.replace("-", ""), "total_settled": v["paid_amount"]}

    monkeypatch.setattr(tally_service, "delete_single_voucher", delete)
    monkeypatch.setattr(tally_service, "post_sales_invoice", post_inv)
    monkeypatch.setattr(tally_service, "post_single_receipt", post_rec)
    yield state
    tally_gateway.clear_read_cache()


def stmt(client, headers):
    return {r["invoice_ref"]: r for r in client.get(f"/api/customers/{CUST.replace(' ', '%20')}/statement?company={CO}", headers=headers).json()["invoices"]}


def inv_body(**over):
    return {"company": CO, "customer": CUST, "original_ref": "INV-1", "invoice_date": "2026-10-05", "credit_days": 15, "gst_kind": "intra",
            "lines": [{"ledger": "Sales", "description": "Fixed", "amount": 12000, "gst_rate": 0}], **over}


def rec_body(master_id="R1", **over):
    return {"company": CO, "customer": CUST, "master_id": master_id, "invoice_ref": "INV-3", "receipt_mode": "UPI", "receipt_date": "2026-11-11",
            "amount": 500, "bank_account": "HDFC Bank", "instrument_ref": "UPI123456789", **over}


# ----------------------------------------------------------------------------- what the statement offers

def test_statement_says_what_can_be_changed(client, superadmin_headers, tally):
    rows = stmt(client, superadmin_headers)
    assert rows["INV-1"]["can_change"] is False and rows["INV-2"]["can_change"] is True and rows["INV-2"]["master_id"] == "S2"
    assert rows["INV-3"]["can_change"] is False                                   # money received against it
    r3 = rows["INV-3"]["receipts"][0]
    assert (r3["master_id"], r3["can_delete"], r3["can_edit"]) == ("R1", True, True)
    assert (r3["account"], r3["against"], r3["mode"]) == ("Canara Bank", "INV-3", "Net Banking (NEFT)")   # what the edit form starts with
    tds = rows["INV-1"]["receipts"][0]
    assert (tds["master_id"], tds["can_delete"], tds["can_edit"]) == ("R3", True, False)   # TDS line: delete only
    u = {i["ref"]: i for i in client.get(f"/api/customers/unpaid?company={CO}", headers=superadmin_headers).json()["items"]}
    assert u["INV-2"]["can_change"] is True and u["INV-3"]["can_change"] is False and u["INV-2"]["master_id"] == "S2"


# ----------------------------------------------------------------------------- 1. delete a receipt

def test_delete_receipt_by_masterid_reopens_the_invoice(client, superadmin_headers, tally):
    assert "INV-3" in {i["ref"]: i for i in client.get(f"/api/customers/unpaid?company={CO}", headers=superadmin_headers).json()["items"]}
    r = client.request("DELETE", "/api/customers/receipts", json={"company": CO, "customer": CUST, "master_id": "R1", "reason": "wrong bank"}, headers=superadmin_headers)
    assert r.status_code == 200 and "INV-3 is open again" in r.json()["message"], r.text
    assert tally["calls"][-1] == ("delete", "Receipt", "R1") and tally["deleted"] == ["R1"]
    row = stmt(client, superadmin_headers)["INV-3"]
    assert (row["balance"], row["receipts"], row["can_change"]) == (800.0, [], True)          # nothing received any more
    log = get_audit_logs(company=CO, action="RECEIPT_DELETED", limit=1)[0]
    assert "Rs. 300.00" in log["diff_summary"] and "wrong bank" in log["diff_summary"]


def test_delete_receipt_with_tds_and_settled_invoice(client, superadmin_headers, tally):
    r = client.request("DELETE", "/api/customers/receipts", json={"company": CO, "customer": CUST, "master_id": "R3"}, headers=superadmin_headers)
    assert r.status_code == 200 and tally["deleted"] == ["R3"]                      # the whole voucher goes, TDS line included
    r = client.request("DELETE", "/api/customers/receipts", json={"company": CO, "customer": CUST, "master_id": "R2"}, headers=superadmin_headers)
    assert r.status_code == 200 and stmt(client, superadmin_headers)["INV-4"]["balance"] == 500.0


def test_delete_receipt_refuses_other_vouchers(client, superadmin_headers, tally):
    d = lambda mid: client.request("DELETE", "/api/customers/receipts", json={"company": CO, "customer": CUST, "master_id": mid}, headers=superadmin_headers)  # noqa: E731
    assert d("S2").status_code == 404 and d("NOPE").status_code == 404               # an invoice id is never a receipt
    assert tally["deleted"] == [] and not any(c[0] == "delete" for c in tally["calls"])
    tally["tx"][CUST].append({**rcpt("9", "On Account", "20261115", 5.0), "type": "Credit Note", "is_note": True, "master_id": "N9"})
    assert d("N9").status_code == 404 or d("N9").status_code == 409                   # a credit note is not a receipt
    assert "N9" not in tally["deleted"]


# ----------------------------------------------------------------------------- 2. delete an invoice

def test_delete_invoice_without_receipts(client, superadmin_headers, tally):
    r = client.request("DELETE", "/api/customers/invoices", json={"company": CO, "customer": CUST, "ref": "INV-2", "reason": "duplicate"}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert tally["calls"][-1] == ("delete", "Sales", "S2") and "INV-2" not in stmt(client, superadmin_headers)
    assert "INV-2" in get_audit_logs(company=CO, action="INVOICE_DELETED", limit=1)[0]["diff_summary"]


def test_a_deleted_invoice_number_is_not_given_out_again(client, superadmin_headers, tally, TestingSessionLocal):
    SessionLocal = TestingSessionLocal
    tally["tx"][CUST].append(sale("20", "INV/2026-27/007", "20261105", [("Sales", 90.0)]))
    with SessionLocal() as db:
        assert invoices.next_number(db, CO, "2026-11-05", ["INV/2026-27/007"]) == "INV/2026-27/008"
    r = client.request("DELETE", "/api/customers/invoices", json={"company": CO, "customer": CUST, "ref": "INV/2026-27/007"}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    with SessionLocal() as db:   # Tally no longer has 007, but 008 is still the next one
        assert invoices.next_number(db, CO, "2026-11-05", []) == "INV/2026-27/008"


def test_delete_invoice_is_refused_when_money_was_received(client, superadmin_headers, tally):
    r = client.request("DELETE", "/api/customers/invoices", json={"company": CO, "customer": CUST, "ref": "INV-3"}, headers=superadmin_headers)
    assert r.status_code == 409 and "1 receipt" in r.text and "Delete or change it first" in r.text
    r = client.request("DELETE", "/api/customers/invoices", json={"company": CO, "customer": CUST, "ref": "INV-4"}, headers=superadmin_headers)
    assert r.status_code == 409                                                       # settled in full: still has a receipt
    assert client.request("DELETE", "/api/customers/invoices", json={"company": CO, "customer": CUST, "ref": "NOPE"}, headers=superadmin_headers).status_code == 404
    assert tally["deleted"] == []
    # after the receipt is deleted the invoice can go
    client.request("DELETE", "/api/customers/receipts", json={"company": CO, "customer": CUST, "master_id": "R1"}, headers=superadmin_headers)
    assert client.request("DELETE", "/api/customers/invoices", json={"company": CO, "customer": CUST, "ref": "INV-3"}, headers=superadmin_headers).status_code == 200


def test_delete_invoice_refuses_non_sales_and_opening(client, superadmin_headers, tally):
    tally["tx"][CUST].append({**sale("8", "OB-1", "20260401", [("Sales", 70.0)]), "is_opening": True, "master_id": ""})
    tally["tx"][CUST].append({**sale("9", "JV-1", "20261120", [("Sales", 60.0)]), "type": "Journal", "master_id": "J9"})
    d = lambda ref: client.request("DELETE", "/api/customers/invoices", json={"company": CO, "customer": CUST, "ref": ref}, headers=superadmin_headers)  # noqa: E731
    assert d("OB-1").status_code == 409 and "opening balance" in d("OB-1").text
    assert d("JV-1").status_code == 409 and "not a Sales invoice" in d("JV-1").text


# ----------------------------------------------------------------------------- 3. edit an invoice

def test_edit_invoice_keeps_number_and_customer(client, superadmin_headers, tally):
    r = client.put("/api/customers/invoices", json=inv_body(original_ref="INV-2", invoice_date="2026-11-02", gst_kind="inter",
                                                            lines=[{"ledger": "Service Income", "description": "Fees", "amount": 4000, "gst_rate": 18}]),
                   headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert tally["calls"][-2:] == [("delete", "Sales", "S2"), ("post_invoice", "INV-2")]   # old by MasterID first, same number again
    row = stmt(client, superadmin_headers)["INV-2"]
    assert (row["amount"], row["date"], row["can_change"]) == (4720.0, "2026-11-02", True)
    assert r.json()["invoice_no"] == "INV-2" and r.json()["total"] == 4720.0
    log = get_audit_logs(company=CO, action="INVOICE_EDITED", limit=1)[0]
    assert "Edited invoice INV-2" in log["diff_summary"]


def test_edit_invoice_failure_puts_the_original_back(client, superadmin_headers, tally):
    before = stmt(client, superadmin_headers)["INV-2"]
    tally["fail_next_post"] = True
    r = client.put("/api/customers/invoices", json=inv_body(original_ref="INV-2"), headers=superadmin_headers)
    assert r.status_code == 400 and "Tally said no" in r.text and "original invoice was put back unchanged" in r.text
    after = stmt(client, superadmin_headers)["INV-2"]
    assert (after["amount"], after["date"]) == (before["amount"], before["date"]) == (5900.0, "2026-11-01")
    assert [c[0] for c in tally["calls"][-3:]] == ["delete", "post_invoice", "post_invoice"]
    # the restored voucher has the same ledgers (sales lines and GST)
    restored = next(t for t in tally["tx"][CUST] if t["ref"] == "INV-2")
    assert {n for n, a in restored["ledger_amounts"] if a > 0} == {"Sales", "Service Income", "Output CGST", "Output SGST"}


def test_edit_invoice_rules(client, superadmin_headers, tally):
    put = lambda **o: client.put("/api/customers/invoices", json=inv_body(**o), headers=superadmin_headers)  # noqa: E731
    assert put(original_ref="INV-3").status_code == 409 and not tally["deleted"]       # money received
    assert put(original_ref="INV-2", customer="Bala Stores").status_code in (409, 422)  # the customer stays
    assert put(original_ref="NOPE").status_code == 404
    assert put(original_ref="INV-2", lines=[{"ledger": "Sales", "amount": 0, "gst_rate": 0}]).status_code == 422
    assert tally["deleted"] == [] and not any(c[0] == "post_invoice" for c in tally["calls"])   # nothing touched in Tally
    assert client.put("/api/customers/invoices", json=inv_body(original_ref="INV-2"), headers={}).status_code == 401


def test_invoice_detail_prefills_the_edit_screen(client, superadmin_headers, tally):
    d = client.get(f"/api/customers/invoices/detail?company={CO}&customer=Asha%20Traders&ref=INV-2", headers=superadmin_headers).json()
    assert d["invoice_no"] == "INV-2" and d["invoice_date"] == "2026-11-01" and d["gst_kind"] == "intra"
    assert [(l["ledger"], l["amount"]) for l in d["lines"]] == [("Sales", 3000.0), ("Service Income", 2000.0)]
    assert d["gst_rate_guess"] == 18.0 and d["credit_days"] == 30
    assert client.get(f"/api/customers/invoices/detail?company={CO}&customer=Asha%20Traders&ref=INV-3", headers=superadmin_headers).status_code == 409


# ----------------------------------------------------------------------------- 4. edit a receipt

def test_edit_receipt_amount_date_mode_and_bank(client, superadmin_headers, tally):
    r = client.put("/api/customers/receipts", json=rec_body(), headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert tally["calls"][-2:] == [("delete", "Receipt", "R1"), ("post_receipt", "INV-3", 500)]
    row = stmt(client, superadmin_headers)["INV-3"]
    assert (row["received"], row["balance"]) == (500.0, 300.0)
    new = row["receipts"][0]
    assert new["amount"] == 500.0 and new["date"] == "2026-11-11" and new["can_edit"] is True
    assert "Edited receipt" in get_audit_logs(company=CO, action="RECEIPT_EDITED", limit=1)[0]["diff_summary"]


def test_edit_receipt_that_settled_the_invoice_in_full(client, superadmin_headers, tally):
    # INV-4 is fully received (500): it is not in the open list, yet the receipt can be changed down or kept at 500
    ok = client.put("/api/customers/receipts", json=rec_body("R2", invoice_ref="INV-4", amount=200), headers=superadmin_headers)
    assert ok.status_code == 200, ok.text
    assert stmt(client, superadmin_headers)["INV-4"]["balance"] == 300.0
    too_much = client.put("/api/customers/receipts", json=rec_body(tally["tx"][CUST][-1]["master_id"], invoice_ref="INV-4", amount=501), headers=superadmin_headers)
    assert too_much.status_code == 422 and "more than the invoice balance" in too_much.text
    assert stmt(client, superadmin_headers)["INV-4"]["received"] == 200.0             # the refused edit changed nothing


def test_edit_receipt_failure_puts_it_back(client, superadmin_headers, tally):
    tally["fail_next_post"] = True
    r = client.put("/api/customers/receipts", json=rec_body(), headers=superadmin_headers)
    assert r.status_code == 400 and "original receipt was put back unchanged" in r.text
    row = stmt(client, superadmin_headers)["INV-3"]
    assert (row["received"], row["balance"]) == (300.0, 500.0)


def test_edit_receipt_rules(client, superadmin_headers, tally):
    put = lambda mid="R1", **o: client.put("/api/customers/receipts", json=rec_body(mid, **o), headers=superadmin_headers)  # noqa: E731
    assert put("R3", invoice_ref="INV-1").status_code == 409                          # TDS line: delete and enter again
    assert put(invoice_ref="INV-1").status_code == 422                                # the invoice stays
    assert put(customer="Bala Stores").status_code in (409, 422)
    assert put(tds_amount=10).status_code == 422 and put(writeoff_amount=10).status_code == 422
    assert put("S2").status_code == 404 and put("NOPE").status_code == 404
    assert put(receipt_mode="UPI", bank_account="", instrument_ref="").status_code == 422   # a UPI receipt needs its reference
    assert tally["deleted"] == []                                                      # every refusal happened before Tally was touched


def test_edit_receipt_cash_limit_ignores_the_receipt_being_replaced(client, superadmin_headers, tally):
    tally["tx"][CUST].append(rcpt("30", "On Account", "20261120", 150000.0, bank="Cash"))
    ok = client.put("/api/customers/receipts", json=rec_body("R30", invoice_ref="", receipt_mode="Cash", receipt_date="2026-11-20", amount=190000,
                                                             bank_account=None, instrument_ref=None), headers=superadmin_headers)
    assert ok.status_code == 200, ok.text                                              # 150,000 -> 190,000 the same day: still under 2 lakh
    bad = client.put("/api/customers/receipts", json=rec_body(tally["tx"][CUST][-1]["master_id"], invoice_ref="", receipt_mode="Cash", receipt_date="2026-11-20",
                                                              amount=200000, bank_account=None, instrument_ref=None), headers=superadmin_headers)
    assert bad.status_code == 409


# ----------------------------------------------------------------------------- permissions

def test_changes_need_their_permission(client, tally):
    for method, url, body in (("DELETE", "/api/customers/invoices", {"company": CO, "customer": CUST, "ref": "INV-2"}),
                              ("DELETE", "/api/customers/receipts", {"company": CO, "customer": CUST, "master_id": "R1"}),
                              ("PUT", "/api/customers/invoices", inv_body()), ("PUT", "/api/customers/receipts", rec_body())):
        assert client.request(method, url, json=body).status_code == 401
    assert tally["deleted"] == []
