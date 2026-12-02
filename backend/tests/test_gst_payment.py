"""Paying a month's GST from the GST page: credit used in the order the law sets, the Tally entries, carry forward, undo."""

from __future__ import annotations

import pytest

from backend.app.models import GstPayment
from backend.app.services import gst_payment as gp
from backend.app.services import gst_summary, tally_gateway

CO = "QA_Company_A"
P = lambda **k: {h: int(k.get(h, 0) * 100) for h in ("IGST", "CGST", "SGST")}   # rupees -> paise by head


def rupees(d):
    return {h: v / 100 for h, v in d.items()}


# ------------------------------------------------------------------ the order of using credit

def test_igst_credit_pays_igst_first_then_where_cgst_or_sgst_credit_falls_short():
    uses, cash, carry = gp.set_off(P(IGST=1000, CGST=500, SGST=500), P(IGST=1500, CGST=200))
    assert [(c, l, a / 100) for c, l, a in uses] == [("IGST", "IGST", 1000), ("IGST", "CGST", 300), ("IGST", "SGST", 200), ("CGST", "CGST", 200)]
    assert rupees(cash) == {"IGST": 0, "CGST": 0, "SGST": 300} and rupees(carry) == {"IGST": 0, "CGST": 0, "SGST": 0}


def test_cgst_credit_never_pays_sgst():
    uses, cash, carry = gp.set_off(P(SGST=1000), P(CGST=1000))
    assert uses == [] and rupees(cash)["SGST"] == 1000 and rupees(carry)["CGST"] == 1000


def test_cgst_and_sgst_credit_can_pay_igst_after_their_own_tax():
    uses, cash, carry = gp.set_off(P(IGST=500, CGST=100), P(CGST=800))
    assert [(c, l, a / 100) for c, l, a in uses] == [("CGST", "CGST", 100), ("CGST", "IGST", 500)]
    assert sum(cash.values()) == 0 and rupees(carry)["CGST"] == 200


def test_all_igst_credit_is_used_before_cgst_or_sgst_credit():
    uses, cash, carry = gp.set_off(P(CGST=100, SGST=100), P(IGST=300, CGST=100))
    assert [(c, l, a / 100) for c, l, a in uses] == [("IGST", "SGST", 100), ("IGST", "CGST", 100)]
    assert sum(cash.values()) == 0 and rupees(carry) == {"IGST": 100, "CGST": 100, "SGST": 0}   # CGST credit kept, IGST credit used first


def test_due_date_is_the_20th_of_the_next_month():
    assert gp.due_date("2026-11") == "2026-12-20" and gp.due_date("2026-12") == "2027-01-20"
    assert gp.month_range("2027-02") == ("2027-02-01", "2027-02-28")


# ------------------------------------------------------------------ from Tally's vouchers

SALE = {"date": "2026-11-05", "type": "Sales", "number": "1", "ref": "INV/1", "party": "Asha Stores",
        "lines": [("Asha Stores", -11800.0), ("Sales", 10000.0), ("Output CGST", 900.0), ("Output SGST", 900.0)]}
SALE2 = {"date": "2026-11-09", "type": "Sales", "number": "2", "ref": "INV/2", "party": "Asha Stores",
         "lines": [("Asha Stores", -23600.0), ("Sales", 20000.0), ("Output CGST", 1800.0), ("Output SGST", 1800.0)]}
BILL = {"date": "2026-11-10", "type": "Journal", "number": "7", "ref": "B-1", "party": "",
        "lines": [("Laptop", -10000.0), ("Input IGST", -1800.0), ("Blue Star", 11800.0)]}
OLD_PAYMENT = {"date": "2026-11-20", "type": "Payment", "number": "3", "ref": "CPIN1", "party": "",
               "lines": [("Output CGST", -500.0), ("Canara Bank", 500.0)]}
OLD_SETOFF = {"date": "2026-11-20", "type": "Journal", "number": "8", "ref": "", "party": "",
              "lines": [("Output CGST", -200.0), ("Input CGST", 200.0)]}
PARTIES = ["Asha Stores", "Blue Star"]
TAXES = ["Input CGST", "Input IGST", "Input SGST", "Output CGST", "Output SGST"]


def test_a_gst_payment_or_set_off_is_not_counted_as_sales_or_purchase_gst():
    rep = gst_summary.compute(CO, [SALE, BILL, OLD_PAYMENT, OLD_SETOFF], PARTIES, "2026-11-01", "2026-11-30")
    assert rep["totals"]["output"] == 1800 and rep["totals"]["input"] == 1800 and rep["totals"]["vouchers"] == 2
    assert rep["checks"] == [] and [(s["type"], s["number"]) for s in rep["settlements"]] == [("Payment", "3"), ("Journal", "8")]


def test_the_plan_sets_input_igst_off_against_cgst_and_sgst(TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(GstPayment).delete()
        db.commit()
        p = gp.plan(db, CO, "2026-11", [SALE, SALE2, BILL, OLD_PAYMENT, OLD_SETOFF], PARTIES, TAXES)
    heads = {h["head"]: h for h in p["heads"]}
    assert (heads["CGST"]["output"], heads["SGST"]["output"], heads["IGST"]["input"]) == (2700, 2700, 1800)
    assert p["totals"] == {"output": 5400, "credit": 1800, "credit_used": 1800, "cash": 3600, "carry": 0}
    assert p["setoff"] == [{"credit": "IGST", "tax": "CGST", "amount": 1800.0}]          # IGST credit pays CGST first, SGST is paid in cash
    assert (heads["CGST"]["cash"], heads["SGST"]["cash"]) == (900, 2700)
    assert p["journal"] == {"dr": [["Output CGST", 1800.0]], "cr": [["Input IGST", 1800.0]]}
    assert sorted(p["payment"]["dr"]) == [["Output CGST", 900.0], ["Output SGST", 2700.0]]
    assert p["due_date"] == "2026-12-20" and p["paid"] is None and not p["problems"]


# ------------------------------------------------------------------ through the API, with Tally faked

@pytest.fixture
def tally(TestingSessionLocal, monkeypatch):
    state = {"vouchers": {"2026-11": [SALE, SALE2, BILL], "2026-12": [{**SALE, "date": "2026-12-03"}]}, "posted": [], "undone": []}
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda *a, **k: None)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda *a, **k: [CO])
    monkeypatch.setattr(tally_gateway, "fetch_gst_vouchers", lambda company, d_from, d_to: state["vouchers"].get(d_from[:7], []))
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda company: {"vendors": ["Blue Star"], "customers": ["Asha Stores"], "duties_and_taxes": TAXES})

    def post(company, date, sdr, scr, cash, bank, challan, label, user, role):
        state["posted"].append({"date": date, "sdr": sdr, "scr": scr, "cash": cash, "bank": bank, "challan": challan, "label": label})
        n = len(state["posted"])
        return True, "ok", {"success": True, "journal_id": f"J{n}" if sdr else None, "payment_id": f"P{n}" if cash else None}
    monkeypatch.setattr(tally_gateway, "pay_gst_transaction", post)
    monkeypatch.setattr(tally_gateway, "undo_gst_transaction",
                        lambda company, date, jid, pid, label, user, role: state["undone"].append((date, jid, pid)) or (True, "ok"))
    with TestingSessionLocal() as db:
        db.query(GstPayment).delete()
        db.commit()
    yield state
    with TestingSessionLocal() as db:
        db.query(GstPayment).delete()
        db.commit()


PAY = {"company": CO, "month": "2026-11", "bank_account": "Canara Bank", "paid_on": "2026-12-18", "challan_no": "26112600012345"}


def test_paying_posts_the_set_off_and_the_cash_and_marks_the_month_paid(client, superadmin_headers, tally):
    r = client.post("/api/reports/gst-pay", json=PAY, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert "3,600.00 paid from Canara Bank" in r.json()["message"] and "1,800.00 set off" in r.json()["message"]
    (sent,) = tally["posted"]
    assert sent["sdr"] == [["Output CGST", 1800.0]] and sent["scr"] == [["Input IGST", 1800.0]]
    assert sorted(sent["cash"]) == [["Output CGST", 900.0], ["Output SGST", 2700.0]]
    assert (sent["bank"], sent["challan"], sent["label"], sent["date"]) == ("Canara Bank", "26112600012345", "Nov 2026", "2026-12-18")
    p = client.get(f"/api/reports/gst-pay?company={CO}&month=2026-11", headers=superadmin_headers).json()
    assert p["paid"]["challan_no"] == "26112600012345" and p["paid"]["journal_id"] == "J1" and p["paid"]["payment_id"] == "P1"
    assert client.get(f"/api/reports/gst-payments?company={CO}", headers=superadmin_headers).json()["months"][0]["month"] == "2026-11"
    again = client.post("/api/reports/gst-pay", json=PAY, headers=superadmin_headers)
    assert again.status_code == 409 and len(tally["posted"]) == 1                            # never twice


@pytest.mark.parametrize("change,text", [({"challan_no": "12"}, "challan number"), ({"bank_account": ""}, "bank"), ({"paid_on": "2026-10-31"}, "cannot be before")])
def test_what_is_checked_before_posting(client, superadmin_headers, tally, change, text):
    r = client.post("/api/reports/gst-pay", json={**PAY, **change}, headers=superadmin_headers)
    assert r.status_code == 422 and text in r.json()["detail"] and not tally["posted"]


def test_unused_credit_is_carried_to_the_next_month(client, superadmin_headers, tally):
    tally["vouchers"]["2026-11"] = [SALE, {**BILL, "lines": [("Laptop", -30000.0), ("Input IGST", -5400.0), ("Blue Star", 35400.0)]}]
    r = client.post("/api/reports/gst-pay", json={**PAY, "challan_no": "", "bank_account": ""}, headers=superadmin_headers)
    assert r.status_code == 200 and "nothing to pay in cash" in r.json()["message"]          # no challan needed when nothing is paid in cash
    assert tally["posted"][0]["cash"] == [] and tally["posted"][0]["scr"] == [["Input IGST", 1800.0]]
    dec = client.get(f"/api/reports/gst-pay?company={CO}&month=2026-12", headers=superadmin_headers).json()
    assert dec["opening"] == {"IGST": 3600.0, "CGST": 0.0, "SGST": 0.0} and dec["opening_from"] == "2026-11"
    assert dec["totals"]["cash"] == 0 and dec["journal"]["cr"] == [["Input IGST", 1800.0]]   # the carried IGST credit pays December
    typed = client.get(f"/api/reports/gst-pay?company={CO}&month=2026-12&opening_igst=0", headers=superadmin_headers).json()
    assert typed["opening_from"] == "typed" and typed["totals"]["cash"] == 1800              # the user may type the credit instead


def test_months_are_paid_and_undone_in_order(client, superadmin_headers, tally):
    assert client.post("/api/reports/gst-pay", json=PAY, headers=superadmin_headers).status_code == 200
    assert client.post("/api/reports/gst-pay", json={**PAY, "month": "2026-12", "paid_on": "2027-01-15"}, headers=superadmin_headers).status_code == 200
    first = client.delete(f"/api/reports/gst-pay?company={CO}&month=2026-11", headers=superadmin_headers)
    assert first.status_code == 409 and "Undo Dec 2026 first" in first.json()["detail"]
    assert client.delete(f"/api/reports/gst-pay?company={CO}&month=2026-12", headers=superadmin_headers).status_code == 200
    r = client.delete(f"/api/reports/gst-pay?company={CO}&month=2026-11", headers=superadmin_headers)
    assert r.status_code == 200 and "removed from Tally" in r.json()["message"]
    assert tally["undone"] == [("2027-01-15", "", "P2"), ("2026-12-18", "J1", "P1")]
    late = client.post("/api/reports/gst-pay", json=PAY, headers=superadmin_headers)
    assert late.status_code == 200                                                            # can be paid again after undo


def test_an_earlier_month_cannot_be_paid_after_a_later_one(client, superadmin_headers, tally):
    assert client.post("/api/reports/gst-pay", json={**PAY, "month": "2026-12", "paid_on": "2027-01-15"}, headers=superadmin_headers).status_code == 200
    r = client.post("/api/reports/gst-pay", json=PAY, headers=superadmin_headers)
    assert r.status_code == 409 and "in order" in r.json()["detail"]


def test_customer_users_cannot_pay_gst(client, customer_a_headers, tally):
    assert client.post("/api/reports/gst-pay", json=PAY, headers=customer_a_headers).status_code == 403
