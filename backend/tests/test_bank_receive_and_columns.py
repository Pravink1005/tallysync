"""A customer's deposit posted as a Receipt from the bank screen, the reference and way of payment read from a bank line,
and TMB-style column names ('Chq. No.')."""

from __future__ import annotations

from backend.app.services import bank_match as bm
from backend.app.services import bank_reader as br
from backend.app.services import customer_posting
from backend.tests.test_bank_recon import CO, bank, lines_by_date, upload  # noqa: F401  (the `bank` fixture)

TMB = [["Date", "Particulars", "Chq. No.", "Withdrawals", "Deposits", "Balance(INR)"],
       ["", "Opening Balance", "", "", "", 1000],
       ["10-11-2026", "UPI/300498026086/SELVA PRAKASH P/TMBL/Bala dinisha", "", "", 6000, 7000],
       ["12-11-2026", "NEFT/WILSON JEBA/TMBLH26096619095", "2394459", 5000, "", 2000]]


def test_chq_no_with_a_dot_is_the_reference_column():
    _row, cols = br.find_header([r[:6] for r in TMB])
    assert cols["ref"] == 2 and cols["out"] == 3 and cols["in"] == 4 and cols["narration"] == 1
    for name in ("Chq. No.", "CHQ.NO", "chq no", "Chq./Ref.No.", "Cheque No"):
        assert br._match(name, "ref"), name


def test_reference_and_way_of_payment_of_a_bank_line():
    assert bm.reference_of({"narration": "UPI/646923479007/BASKAR MURUGAN/IOBA/UPI", "ref": ""}) == "646923479007"
    assert bm.reference_of({"narration": "NEFT/WILSON JEBA/TMBLH26096619095", "ref": "2394459"}) == "TMBLH26096619095"   # TMB's short serial is not the UTR
    assert bm.reference_of({"narration": "TR/PANDA/KANNIMARI SELVI A", "ref": "2394458"}) == "2394458"                # a cheque keeps its number
    assert bm.reference_of({"narration": "NEFT/WILSON JEBA/TMBLH26096619095", "ref": "ICIN426305123456"}) == "ICIN426305123456"
    assert bm.reference_of({"narration": "NEFT/WILSON JEBA/TMBLH26096619095", "ref": ""}) == "TMBLH26096619095"
    assert bm.reference_of({"narration": "TR/PANDA/KANNIMARI SELVI A", "ref": ""}) == ""
    assert bm.mode_of({"narration": "UPI/646923479007/BASKAR/IOBA/UPI", "ref": ""}) == "UPI"
    assert bm.mode_of({"narration": "IMPS/G GAJALAKSHMI/611717425253/ICIC", "ref": ""}) == "Net Banking (NEFT)"
    assert bm.mode_of({"narration": "TR/PANDA/KANNIMARI SELVI A", "ref": "2394458"}) == "Bank Cheque"


def test_deposit_is_posted_as_a_receipt_with_the_lines_date_utr_and_mode(client, superadmin_headers, bank, monkeypatch):
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["10/11/26", "UPI/300498026086/SELVA PRAKASH P/TMBL/Bala dinisha", "", None, 6000, 36600]]
    rv = upload(client, superadmin_headers, rows).json()
    line = lines_by_date(rv)["2026-11-10"]
    assert line["status"] == "bank_only" and line["pay_ref"] == "300498026086" and line["pay_mode"] == "UPI"
    seen = {}

    def post(db, req, user, tag, replace=None):
        seen["req"] = req
        bank["entries"].append({"date": req.receipt_date, "type": "Receipt", "number": "77", "master_id": "N1", "direction": "in",
                                "amount": req.amount, "refs": [req.instrument_ref], "party": req.customer})
        return {"success": True, "voucher_no": "77", "vch_type": "Receipt", "message": "ok"}
    monkeypatch.setattr(customer_posting, "post_receipt", post)
    r = client.post(f"/api/banking/reconciliations/{rv['id']}/lines/{line['id']}/receive",
                    json={"customer": "Bala Dinisha B", "invoice_ref": "INV6967", "writeoff": 0.01}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    q = seen["req"]
    assert (q.customer, q.invoice_ref, q.receipt_mode, q.receipt_date, q.amount, q.bank_account, q.instrument_ref, q.writeoff_amount) == \
        ("Bala Dinisha B", "INV6967", "UPI", "2026-11-10", 6000.0, "Canara Bank", "300498026086", 0.01)
    assert lines_by_date(r.json())["2026-11-10"]["status"] == "matched"      # the new Receipt pairs with the line by its UTR
    # a line that is already matched, and money out, are refused
    again = client.post(f"/api/banking/reconciliations/{rv['id']}/lines/{line['id']}/receive", json={"customer": "X"}, headers=superadmin_headers)
    assert again.status_code == 409


# ----------------------------------------------------------------------------- a few paise MORE than the invoice (GST rounding)

import xml.etree.ElementTree as ET  # noqa: E402

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from backend.app.services import receipts  # noqa: E402
from src import tally_service  # noqa: E402

RULES = {"writeoff_limit": 100.0, "cash_limit": 200000.0}
INV = {"ref": "INV-1", "amount": 2999.99}


def test_round_off_closes_an_invoice_the_customer_overpaid_by_paise():
    assert receipts.check_amounts(3000, 0, 0, INV, "INV-1", RULES, roundoff=0.01) == 2999.99
    for kw, why in (({"roundoff": 0.01, "inv_ref": ""}, "against an invoice"), ({"roundoff": 500}, "limit"), ({"roundoff": 0.02}, "close the invoice")):
        ref = "" if kw.pop("inv_ref", None) == "" else "INV-1"
        with pytest.raises(HTTPException):
            receipts.check_amounts(3000, 0, 0, None if not ref else INV, ref, RULES, **kw)
    with pytest.raises(HTTPException):                                  # a write-off and a round-off together
        receipts.check_amounts(3000, 0, 0.01, INV, "INV-1", RULES, roundoff=0.01)
    with pytest.raises(HTTPException):                                  # more than the invoice with no round-off: as before
        receipts.check_amounts(3000, 0, 0, INV, "INV-1", RULES)


def test_receipt_voucher_with_round_off_balances(monkeypatch):
    sent = {}
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda body, host=None, port=None, **k: sent.setdefault("xml", body) or b"")
    monkeypatch.setattr(tally_service, "parse_response_status", lambda r: {"success": True, "created": 1, "errors": 0})
    tally_service.post_single_receipt("QA Co", "2026-09-02", "Abdul", 3000, "TMB Bank", invoice_ref="INV-1", roundoff_amount=0.01,
                                      roundoff_ledger="Round Off", instrument_no="632834396780", payment_mode="UPI")
    v = ET.fromstring(sent["xml"]).find(".//VOUCHER")
    rows = {e.findtext("LEDGERNAME"): float(e.findtext("AMOUNT")) for e in v.findall("ALLLEDGERENTRIES.LIST")}
    assert rows == {"Abdul": 2999.99, "TMB Bank": -3000.0, "Round Off": 0.01}
    assert round(sum(rows.values()), 2) == 0                           # debits equal credits
    assert v.find(".//BILLALLOCATIONS.LIST/AMOUNT").text == "2999.99"


# ----------------------------------------------------------------------------- settle many deposits against invoices at once

def _deposits(client, headers):
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["02/11/26", "UPI/300498026001/ABDUL KADHAR/TMBL/UPI", "", None, 1180, 1180],       # exactly INV-A of Abdul Kadhar
            ["03/11/26", "NEFT/BALA DINISHA/TMBLH2609", "", None, 2999.99, 4179.99],            # Bala owes 3,000.00: 1 paisa less
            ["04/11/26", "UPI/300498026003/SOMEONE ELSE/TMBL/UPI", "", None, 5000, 9179.99],    # two invoices of 5,000: not sure
            ["05/11/26", "UPI/300498026004/NEW PERSON/TMBL/UPI", "", None, 777, 9956.99],       # no invoice of 777
            ["06/11/26", "NEFT/ABDUL KADHAR/TMBLH2610", "", None, 100, 10056.99]]               # Abdul pays 100 of nothing open
    return upload(client, headers, rows).json()


INVOICES = [{"customer": "Abdul Kadhar", "ref": "INV-A", "amount": 1180.0, "date": "2026-10-01"},
            {"customer": "Bala Dinisha B", "ref": "INV-B", "amount": 3000.0, "date": "2026-10-02"},
            {"customer": "Rani Stores", "ref": "INV-C", "amount": 5000.0, "date": "2026-10-03"},
            {"customer": "Ganesh Traders", "ref": "INV-D", "amount": 5000.0, "date": "2026-10-04"}]


def test_settle_plan_finds_the_invoice_of_each_deposit_and_says_why_not(client, superadmin_headers, bank, monkeypatch):
    from backend.app.services import tally_gateway
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in INVOICES])
    rv = _deposits(client, superadmin_headers)
    p = client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", headers=superadmin_headers).json()
    ready = {x["date"]: x for x in p["ready"]}
    assert (ready["2026-11-02"]["customer"], ready["2026-11-02"]["invoice_ref"], ready["2026-11-02"]["writeoff"]) == ("Abdul Kadhar", "INV-A", 0.0)
    assert (ready["2026-11-03"]["invoice_ref"], ready["2026-11-03"]["writeoff"], ready["2026-11-03"]["roundoff"]) == ("INV-B", 0.01, 0.0)
    need = {x["date"]: x for x in p["needs_you"]}
    assert "2 open invoices" in need["2026-11-04"]["why"]                       # two invoices of 5,000: the user chooses
    assert need["2026-11-05"]["customer"] == "" and "No open invoice" in need["2026-11-05"]["why"]
    assert need["2026-11-06"]["customer"] == "Abdul Kadhar" and "no other open invoice" in need["2026-11-06"]["why"]


def test_settle_posts_the_chosen_deposits_and_reports_the_failures(client, superadmin_headers, bank, monkeypatch):
    from backend.app.services import tally_gateway
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in INVOICES])
    rv = _deposits(client, superadmin_headers)
    seen = []

    def post(db, req, user, tag, replace=None):
        if req.invoice_ref == "INV-B":
            raise HTTPException(422, "Tally refused it")
        seen.append((req.customer, req.invoice_ref, req.amount, req.writeoff_amount, req.instrument_ref))
        bank["entries"].append({"date": req.receipt_date, "type": "Receipt", "number": "9", "master_id": f"N{len(seen)}", "direction": "in",
                                "amount": req.amount, "refs": [req.instrument_ref], "party": req.customer})
        return {"success": True, "voucher_no": "9", "vch_type": "Receipt", "message": "ok"}
    monkeypatch.setattr(customer_posting, "post_receipt", post)
    ids = [x["line_id"] for x in client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", headers=superadmin_headers).json()["ready"]]
    r = client.post(f"/api/banking/reconciliations/{rv['id']}/settle", json={"line_ids": ids + [999999]}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    out = r.json()["settled"]
    assert seen == [("Abdul Kadhar", "INV-A", 1180.0, 0.0, "300498026001")]
    assert [d["invoice"] for d in out["done"]] == ["INV-A"]
    assert {f["line_id"]: f["message"] for f in out["failed"]}[ids[1]] == "Tally refused it" and len(out["failed"]) == 2
    assert lines_by_date(r.json())["2026-11-02"]["status"] == "matched"


# ----------------------------------------------------------------------------- a company with no bank ledger: add it from the bank screen

def test_bank_ledger_xml_has_the_opening_balance_as_a_debit(monkeypatch):
    sent = {}
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda body, host=None, port=None, **k: sent.setdefault("xml", body) or b"")
    monkeypatch.setattr(tally_service, "parse_response_status", lambda r: {"success": True, "created": 1, "errors": 0})
    tally_service.create_bank_account("QA Co", 'TMB "Main" Bank', 49882.41)
    led = ET.fromstring(sent["xml"]).find(".//LEDGER")
    assert (led.get("ACTION"), led.findtext("PARENT"), led.findtext("OPENINGBALANCE"), led.get("NAME")) == ("Create", "Bank Accounts", "-49882.41", 'TMB "Main" Bank')
    sent.clear()
    tally_service.create_bank_account("QA Co", "Overdraft", -1500)
    assert ET.fromstring(sent["xml"]).findtext(".//LEDGER/OPENINGBALANCE") == "1500.00"        # an overdraft is a credit
    sent.clear()
    tally_service.create_bank_account("QA Co", "Empty", 0)
    assert ET.fromstring(sent["xml"]).find(".//LEDGER/OPENINGBALANCE") is None


def test_add_a_bank_account_creates_it_once(client, superadmin_headers, bank, monkeypatch):
    made = []
    monkeypatch.setattr(tally_service, "create_bank_account", lambda co, name, opening, h=None, p=None: made.append((co, name, opening)) or {"success": True, "created": 1})
    r = client.post("/api/banking/accounts", json={"company": CO, "name": "  TMB   Bank ", "opening": 49882.41}, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert made == [(CO, "TMB Bank", 49882.41)] and r.json()["bank_ledger"] == "TMB Bank"
    again = client.post("/api/banking/accounts", json={"company": CO, "name": "canara bank"}, headers=superadmin_headers)      # exists already (any case)
    assert again.status_code == 409 and len(made) == 1
    bad = client.post("/api/banking/accounts", json={"company": CO, "name": "   "}, headers=superadmin_headers)
    assert bad.status_code == 422
    monkeypatch.setattr(tally_service, "create_bank_account", lambda *a, **k: {"success": False, "created": 0, "line_error": "Duplicate"})
    refused = client.post("/api/banking/accounts", json={"company": CO, "name": "Other Bank"}, headers=superadmin_headers)
    assert refused.status_code == 400 and "Duplicate" in refused.json()["detail"]


# ----------------------------------------------------------------------------- settle many supplier payments against bills at once

def _payments(client, headers):
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["02/11/26", "UPI/300498026001/KUMAR AND CO/TMBL/UPI", "", 11800, None, 88200],           # Kumar's bill BILL-1
            ["03/11/26", "NEFT/UNKNOWN PAYEE/TMBLH26096619095", "", 5000, None, 83200],               # two bills of 5,000: not sure
            ["04/11/26", "UPI/300498026004/SALARY/TMBL/UPI", "", 9999, None, 73201],                # not a bill at all
            ["05/11/26", "TR/KUMAR AND CO/CASH", "", 2500, None, 70701],                            # Kumar, no bill of 2,500, no UTR
            ["06/11/26", "UPI/300498026006/SUNIL TRADERS/TMBL/UPI", "", 4000, None, 66701]]         # Sunil's only bill is 4,000, UTR ok
    return upload(client, headers, rows).json()


BILLS = [{"vendor": "Kumar And Co", "ref": "BILL-1", "amount": 11800.0, "date": "2026-10-01"},
         {"vendor": "Ravi Steels", "ref": "RS-1", "amount": 5000.0, "date": "2026-10-02"},
         {"vendor": "Ganesh Traders", "ref": "GT-2", "amount": 5000.0, "date": "2026-10-03"},
         {"vendor": "Sunil Traders", "ref": "ST-9", "amount": 4000.0, "date": "2026-10-04"}]


def test_pay_plan_finds_the_bill_of_each_payment_and_counts_the_ones_that_are_not_bills(client, superadmin_headers, bank, monkeypatch):
    from backend.app.services import tally_gateway
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda cos: ([dict(b) for b in BILLS], None))
    rv = _payments(client, superadmin_headers)
    p = client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", params={"direction": "out"}, headers=superadmin_headers).json()
    ready = {x["date"]: x for x in p["ready"]}
    assert (ready["2026-11-02"]["vendor"], ready["2026-11-02"]["bill_ref"], ready["2026-11-02"]["mode"]) == ("Kumar And Co", "BILL-1", "UPI")
    assert ready["2026-11-06"]["bill_ref"] == "ST-9"
    need = {x["date"]: x for x in p["needs_you"]}
    assert "2 open bills have exactly this amount" in need["2026-11-03"]["why"]
    assert need["2026-11-05"]["vendor"] == "Kumar And Co" and "no other open bill" in need["2026-11-05"]["why"]
    assert p["not_bills"] == 1                                                           # the salary: no bill, no supplier name


def test_a_payment_without_a_usable_utr_is_not_called_sure(client, superadmin_headers, bank, monkeypatch):
    from backend.app.services import tally_gateway
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda cos: ([dict(b) for b in BILLS], None))
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["02/11/26", "TR/KUMAR AND CO/PAID", "", 11800, None, 88200]]                # the right bill, but the line carries no UTR
    rv = upload(client, superadmin_headers, rows).json()
    p = client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", params={"direction": "out"}, headers=superadmin_headers).json()
    assert p["ready"] == [] and "no UTR or cheque number" in p["needs_you"][0]["why"] and p["needs_you"][0]["vendor"] == "Kumar And Co"


def test_settle_out_posts_payments_with_the_lines_date_utr_and_mode(client, superadmin_headers, bank, monkeypatch):
    from types import SimpleNamespace
    from backend.app.routers import payments
    from backend.app.services import tally_gateway
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda cos: ([dict(b) for b in BILLS], None))
    rv = _payments(client, superadmin_headers)
    seen = []

    def record(req, user, db):
        if req.ref == "ST-9":
            raise HTTPException(422, "Tally refused it")
        seen.append((req.vendor, req.ref, req.amount, req.payment_mode, req.payment_date, req.instrument_ref, req.bank_account))
        bank["entries"].append({"date": req.payment_date, "type": "Payment", "number": "5", "master_id": f"X{len(seen)}", "direction": "out",
                                "amount": req.amount, "refs": [req.instrument_ref], "party": req.vendor})
        return SimpleNamespace(queued=False, vch_type="Payment", voucher_no="5", message="ok")
    monkeypatch.setattr(payments, "record_payment", record)
    ids = [x["line_id"] for x in client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", params={"direction": "out"}, headers=superadmin_headers).json()["ready"]]
    r = client.post(f"/api/banking/reconciliations/{rv['id']}/settle", json={"line_ids": ids, "direction": "out"}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    out = r.json()["settled"]
    assert seen == [("Kumar And Co", "BILL-1", 11800.0, "UPI", "2026-11-02", "300498026001", "Canara Bank")]
    assert [d["bill"] for d in out["done"]] == ["BILL-1"] and out["failed"][0]["message"] == "Tally refused it"
    assert lines_by_date(r.json())["2026-11-02"]["status"] == "matched"             # the new Payment pairs with the line by its UTR


def test_a_user_without_the_pay_bill_permission_cannot_settle_payments(client, superadmin_headers, bank, monkeypatch):
    from types import SimpleNamespace
    from backend.app.routers import banking
    from fastapi import HTTPException as H
    u = SimpleNamespace(role="staff", permissions="bank_reconcile,receive_payment")
    banking._money_perm(u, "in")                                                     # money in is allowed
    try:
        banking._money_perm(u, "out")
        raise AssertionError("should be refused")
    except H as exc:
        assert exc.status_code == 403 and "pay_bill" in exc.detail


def test_an_instalment_is_a_part_payment_of_the_named_customers_oldest_invoice(client, superadmin_headers, bank, monkeypatch):
    from backend.app.services import tally_gateway
    invs = [{"customer": "Bala Dinisha B", "ref": "INV-OLD", "amount": 18000.0, "date": "2026-09-01"},
            {"customer": "Bala Dinisha B", "ref": "INV-NEW", "amount": 500.0, "date": "2026-10-01"},
            {"customer": "Abdul Kadhar", "ref": "INV-A", "amount": 1180.0, "date": "2026-10-01"}]
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in invs])
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["02/11/26", "UPI/300498026001/BALA DINISHA B/TMBL/UPI", "", None, 6000, 7000],
            ["03/11/26", "UPI/300498026002/BALA DINISHA B/TMBL/UPI", "", None, 6000, 13000],
            ["04/11/26", "UPI/300498026003/SOMEBODY ELSE/TMBL/UPI", "", None, 700, 13700]]
    rv = upload(client, superadmin_headers, rows).json()
    p = client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", headers=superadmin_headers).json()
    assert p["ready"] == [] and [x["date"] for x in p["part"]] == ["2026-11-02", "2026-11-03"]
    assert [(x["invoice_ref"], x["left"]) for x in p["part"]] == [("INV-OLD", 12000.0), ("INV-OLD", 6000.0)]     # the second goes against what is left
    assert p["needs_you"][0]["date"] == "2026-11-04"


def test_a_spelling_slip_in_the_name_still_finds_the_customer(client, superadmin_headers, bank, monkeypatch):
    from backend.app.services import tally_gateway
    assert bm.name_like("JOYPHINE SILVYA", "UPI/632357736917/Ms JOPHINE SILV/CNRB/UPI") and not bm.name_like("JOYPHINE SILVYA", "UPI/1/RAVI KUMAR/SBIN")
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [{"customer": "JOYPHINE SILVYA", "ref": "INV-J", "amount": 3500.0, "date": "2026-10-01"}])
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["19/11/26", "UPI/632357736917/Ms JOPHINE SILV/CNRB/UPI", "", None, 399, 1399]]
    rv = upload(client, superadmin_headers, rows).json()
    p = client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", headers=superadmin_headers).json()
    assert p["ready"] == [] and p["needs_you"] == []                                    # never "sure": a person ticks it
    assert p["part"][0]["customer"] == "JOYPHINE SILVYA" and "spelt a little differently" in p["part"][0]["how"]


def test_a_statement_suggests_the_opening_balance_of_a_new_bank(client, superadmin_headers, bank):
    from backend.tests.test_bank_recon import xlsx
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["", "Opening Balance", "", "", "", 49882.41],
            ["06/04/26", "UPI/300498026086/SELVA/TMBL/UPI", "", None, 6000, 55882.41]]
    r = client.post("/api/banking/statement-opening", data={"company": CO}, files={"file": ("s.xlsx", xlsx(rows), "application/octet-stream")}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["opening"], d["first_date"], d["closing"], d["lines"]) == (49882.41, "2026-04-06", 55882.41, 1)
    bad = client.post("/api/banking/statement-opening", data={"company": CO}, files={"file": ("s.xlsx", xlsx([["nothing useful here"]]), "application/octet-stream")}, headers=superadmin_headers)
    assert bad.status_code == 422


def test_named_customer_part_payment_beats_unrelated_exact_amount_matches(client, superadmin_headers, bank, monkeypatch):
    from backend.app.services import tally_gateway
    invs = [{"customer": "Vignesh", "ref": "INV-V", "amount": 3000.74, "date": "2026-06-06"},
            {"customer": "Rani Stores", "ref": "INV-R", "amount": 2000.0, "date": "2026-06-01"},
            {"customer": "Ganesh Traders", "ref": "INV-G", "amount": 2000.0, "date": "2026-06-02"}]
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in invs])
    rows = [["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["01/11/26", "UPI/615256892102/VIGNESH M/UBIN/UPI", "", None, 2000, 3000]]
    rv = upload(client, superadmin_headers, rows).json()
    p = client.get(f"/api/banking/reconciliations/{rv['id']}/settle-plan", headers=superadmin_headers).json()
    assert p["ready"] == [] and p["needs_you"] == []
    assert [(x["customer"], x["invoice_ref"], x["left"]) for x in p["part"]] == [("Vignesh", "INV-V", 1000.74)]
