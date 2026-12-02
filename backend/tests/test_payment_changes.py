"""Edit and delete of supplier payments (the Suppliers side of receipts), against a fake Tally that
refuses any delete that does not name the voucher's MasterID."""

from __future__ import annotations

import pytest

from backend.app.routers import vendors as vendors_router
from backend.app.services import tally_gateway, voucher_folders
from src import tally_service
from src.audit_service import get_audit_logs

CO = "QA_Company_A"
SUP = "Blue Star"


def bill(vno, ref, d, amt):
    return {"type": "Journal", "voucher_no": vno, "master_id": f"B{vno}", "ref": ref, "date": d, "bill_amount": amt, "paid_amount": 0.0,
            "is_note": False, "narration": f"Bill {ref}", "item": "Rent", "ledgers": [SUP, "Rent"], "ledger_amounts": [[SUP, amt], ["Rent", -amt]],
            "allocations": [{"name": ref, "type": "New Ref", "amount": amt, "due_date": ""}]}


def pay(vno, ref, d, amt, bank="Canara Bank", mode="UPI", inst="UPI123456789", extra=(), alloc="Agst Ref"):
    total = round(amt + sum(a for _n, a in extra), 2)
    return {"type": "Payment", "voucher_no": vno, "master_id": f"P{vno}", "ref": inst, "date": d, "bill_amount": 0.0, "paid_amount": total,
            "is_note": False, "narration": f"Payment to {SUP} ({mode}) Ref/Inst No: {inst} [Against Bill: {ref}] dated {d} via {bank} [TF-CCCC{vno:0>4}]",
            "item": bank, "ledgers": [SUP, bank] + [n for n, _a in extra], "ledger_amounts": [[SUP, -total], [bank, amt]] + [[n, a] for n, a in extra],
            "allocations": [{"name": ref, "type": alloc, "amount": total, "due_date": ""}]}


@pytest.fixture
def tally(monkeypatch, tmp_path):
    state = {"tx": [bill("1", "B-1", "20261001", 1000.0), pay("1", "B-1", "20261005", 400.0),
                    bill("2", "B-2", "20261010", 500.0), pay("2", "B-2", "20261012", 500.0, mode="Net Banking", inst="NEFT0000123"),
                    bill("3", "B-3", "20261020", 2000.0), pay("3", "B-3", "20261021", 1800.0, extra=[("TDS Payable", 200.0)]),
                    pay("4", "ADV-1", "20261022", 300.0, alloc="Advance")],
             "deleted": [], "calls": [], "fail_next_post": False}
    tally_gateway.clear_read_cache()
    masters = {"vendors": [SUP], "cash": ["Cash"], "bank_ledgers": ["Canara Bank", "HDFC Bank"], "billwise_off": []}
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: True)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: [CO])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: masters)
    monkeypatch.setattr(tally_gateway, "fetch_supplier_transactions", lambda c, names: {n: [dict(t) for t in state["tx"]] for n in names})
    monkeypatch.setattr(vendors_router, "fetch_vendor_statement", lambda c, v: {"transactions": [dict(t) for t in state["tx"]]})
    monkeypatch.setattr(tally_gateway, "execute_tally_write", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(tally_service, "find_voucher_by_tag", lambda c, d, tag, host=None, port=None: {"voucher_no": "9", "type": "Payment", "date": "20261101"})
    monkeypatch.setattr(voucher_folders, "vouchers_root", lambda: (tmp_path / "v").mkdir(exist_ok=True) or tmp_path / "v")

    def delete(company, vch_date, vch_type, vch_no, host=None, port=None, master_id=""):
        assert master_id, "a Tally voucher must only ever be deleted by its MasterID"
        state["calls"].append(("delete", vch_type, master_id))
        for t in state["tx"]:
            if t["master_id"] == master_id and t["type"] == vch_type:
                state["tx"].remove(t)
                state["deleted"].append(master_id)
                return {"deleted": 1}
        return {"deleted": 0, "line_error": "Voucher does not exist"}

    def post(company, date_str, vendor, amount, payment_mode, ledger, cheque_no="", cheque_date_str="", narration="", linked_bill_ref="",
             narration_tag="", host=None, port=None, **kw):
        state["calls"].append(("post_payment", linked_bill_ref, float(amount), payment_mode, ledger, cheque_no, bool(narration)))
        if state["fail_next_post"]:
            state["fail_next_post"] = False
            return {"success": False, "line_error": "Tally said no"}
        mode = {"Net Banking": "Net Banking"}.get(payment_mode, payment_mode)
        state["tx"].append(pay(str(len(state["tx"]) + 50), linked_bill_ref, date_str.replace("-", ""), float(amount), ledger, mode, cheque_no or "CASH"))
        return {"success": True}

    monkeypatch.setattr(tally_service, "delete_single_voucher", delete)
    monkeypatch.setattr(tally_service, "post_single_payment", post)
    yield state
    tally_gateway.clear_read_cache()


def stmt(client, headers):
    s = client.get(f"/api/vendors/{SUP.replace(' ', '%20')}/statement?company={CO}", headers=headers).json()
    return {i["bill_ref"]: i for i in s["invoices"]}, s["unlinked_payments"]


def body(master_id="P1", **over):
    return {"company": CO, "vendor": SUP, "master_id": master_id, "payment_mode": "Net Banking (NEFT)", "payment_date": "2026-10-06",
            "amount": 600, "bank_account": "HDFC Bank", "instrument_ref": "HDFCN0001234", **over}


def test_statement_says_which_payments_can_be_changed(client, superadmin_headers, tally):
    bills, unlinked = stmt(client, superadmin_headers)
    p1 = bills["B-1"]["payments"][0]
    assert (p1["master_id"], p1["can_delete"], p1["can_edit"]) == ("P1", True, True)
    assert p1["edit"] == {"account": "Canara Bank", "mode": "UPI", "instrument_ref": "UPI123456789", "instrument_date": "2026-10-05", "against": "B-1"}
    assert bills["B-2"]["payments"][0]["edit"]["mode"] == "Net Banking (NEFT)"
    p3 = bills["B-3"]["payments"][0]
    assert (p3["can_delete"], p3["can_edit"]) == (True, False)                         # has a TDS line: delete only
    adv = next(p for p in unlinked if p["master_id"] == "P4")
    assert (adv["can_delete"], adv["can_edit"]) == (True, False)                       # an advance: delete only


def test_delete_payment_by_masterid_reopens_the_bill(client, superadmin_headers, tally):
    r = client.request("DELETE", "/api/payments", json={"company": CO, "vendor": SUP, "master_id": "P2", "reason": "paid twice"}, headers=superadmin_headers)
    assert r.status_code == 200 and "B-2 is unpaid again" in r.json()["message"], r.text
    assert tally["calls"] == [("delete", "Payment", "P2")] and tally["deleted"] == ["P2"]
    bills, _ = stmt(client, superadmin_headers)
    assert bills["B-2"]["balance_amount"] == 500.0 and bills["B-2"]["payments"] == []
    log = get_audit_logs(company=CO, action="PAYMENT_DELETED", limit=1)[0]
    assert "Rs. 500.00" in log["diff_summary"] and "paid twice" in log["diff_summary"]


def test_delete_refuses_anything_that_is_not_a_payment(client, superadmin_headers, tally):
    d = lambda mid: client.request("DELETE", "/api/payments", json={"company": CO, "vendor": SUP, "master_id": mid}, headers=superadmin_headers)  # noqa: E731
    assert d("B1").status_code == 404 and d("NOPE").status_code == 404               # a bill's id is never a payment
    tally["tx"].append({**pay("9", "B-1", "20261015", 5.0), "type": "Debit Note", "is_note": True, "master_id": "N9"})
    assert d("N9").status_code == 409
    assert tally["deleted"] == []


def test_edit_payment_amount_date_mode_bank_and_utr(client, superadmin_headers, tally):
    r = client.put("/api/payments", json=body(reason="wrong UTR"), headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert tally["calls"] == [("delete", "Payment", "P1"), ("post_payment", "B-1", 600.0, "Net Banking", "HDFC Bank", "HDFCN0001234", False)]
    bills, _ = stmt(client, superadmin_headers)
    assert (bills["B-1"]["paid_amount"], bills["B-1"]["balance_amount"]) == (600.0, 400.0)
    log = get_audit_logs(company=CO, action="PAYMENT_EDITED", limit=1)[0]
    assert "Rs. 400.00" in log["diff_summary"] and "Rs. 600.00" in log["diff_summary"] and "wrong UTR" in log["diff_summary"]


def test_edit_cannot_pay_more_than_the_bill(client, superadmin_headers, tally):
    r = client.put("/api/payments", json=body(amount=1000.01), headers=superadmin_headers)
    assert r.status_code == 422 and "only Rs. 1,000.00 to pay" in r.json()["detail"]     # the old 400 does not count against it
    assert client.put("/api/payments", json=body("P2", amount=500, payment_date="2026-10-13"), headers=superadmin_headers).status_code == 200
    assert tally["calls"][0] == ("delete", "Payment", "P2")


@pytest.mark.parametrize("over, text", [({"instrument_ref": "SHORT"}, "at least 8"), ({"payment_mode": "UPI", "instrument_ref": "abc"}, "12 alphanumeric"),
                                         ({"bank_account": ""}, "Bank Account")])
def test_edit_checks_the_utr_and_bank_like_pay_bill(client, superadmin_headers, tally, over, text):
    r = client.put("/api/payments", json=body(**over), headers=superadmin_headers)
    assert r.status_code == 422 and text in r.json()["detail"] and tally["calls"] == []


def test_payments_with_tds_or_advance_are_delete_only(client, superadmin_headers, tally):
    for mid in ("P3", "P4"):
        r = client.put("/api/payments", json=body(mid), headers=superadmin_headers)
        assert r.status_code == 409 and "Delete it and pay the bill again" in r.json()["detail"]
    assert tally["calls"] == []


def test_a_rejected_edit_puts_the_original_back(client, superadmin_headers, tally):
    tally["fail_next_post"] = True
    r = client.put("/api/payments", json=body(), headers=superadmin_headers)
    assert r.status_code == 400 and "original payment was put back" in r.json()["detail"]
    assert tally["calls"][0] == ("delete", "Payment", "P1")
    restored = tally["calls"][2]
    assert restored[:6] == ("post_payment", "B-1", 400.0, "UPI", "Canara Bank", "UPI123456789") and restored[6]   # with its old narration
    bills, _ = stmt(client, superadmin_headers)
    assert bills["B-1"]["paid_amount"] == 400.0


def test_needs_the_pay_bill_permission(client, customer_a_headers, tally):
    assert client.put("/api/payments", json=body(), headers=customer_a_headers).status_code in (401, 403)
    assert client.request("DELETE", "/api/payments", json={"company": CO, "vendor": SUP, "master_id": "P1"}, headers=customer_a_headers).status_code in (401, 403)
    assert tally["calls"] == []
