"""Supplier statement: each payment must land on the bill Tally allocated it to."""

from __future__ import annotations

from backend.app.routers import vendors as vendors_router


def _bill(vno, ref, amt):
    return {"type": "Journal", "voucher_no": vno, "ref": ref, "date": "20261101", "bill_amount": amt,
            "paid_amount": 0.0, "narration": f"Bill {ref}", "allocations": [{"name": ref}]}


def _pay(vno, target, amt, inst=""):
    return {"type": "Payment", "voucher_no": vno, "ref": inst, "date": "20261102", "bill_amount": 0.0,
            "paid_amount": amt, "narration": f"Payment (UPI) [Against Bill: {target}]",
            "allocations": [{"name": target}]}


def test_part_payment_goes_to_its_own_bill_not_one_with_a_similar_number(monkeypatch, client, superadmin_headers):
    # Bill QV-3 and bill QV-33585: "against bill: qv-3" is a prefix of "against bill: qv-33585".
    tx = [_bill("3", "QV-3", 1000.0), _bill("5", "QV-33585", 1000.0),
          _pay("4", "QV-33585", 400.0, "111122223333")]
    monkeypatch.setattr(vendors_router, "fetch_vendor_statement",
                        lambda c, v: {"transactions": tx, "total_paid": 400.0, "total_bills": 2000.0})
    monkeypatch.setattr(vendors_router, "fetch_unpaid_bills", lambda *a, **k: [])
    res = client.get("/api/vendors/QA%20Blue%20Star/statement?company=QA_Company_A", headers=superadmin_headers)
    assert res.status_code == 200, res.text
    inv = {i["bill_ref"]: i for i in res.json()["invoices"]}
    assert inv["QV-3"]["paid_amount"] == 0.0
    assert inv["QV-33585"]["paid_amount"] == 400.0
    assert inv["QV-33585"]["balance_amount"] == 600.0
    assert [p["voucher_no"] for p in inv["QV-33585"]["payments"]] == ["4"]
