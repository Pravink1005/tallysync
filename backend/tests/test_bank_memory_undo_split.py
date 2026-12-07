"""Bank reconciliation: TallyFlow remembers who pays for which customer and where recurring money goes, one deposit can pay
several invoices, and a whole batch of postings can be undone (every voucher deleted by its MasterID). Tally is faked."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from backend.app.models import AppSetting
from backend.app.services import bank_recon as rc
from backend.app.services import customer_changes, customer_posting, tally_gateway
from backend.tests.test_bank_recon import CO, bank, lines_by_date, upload  # noqa: F401  (the `bank` fixture)
from backend.tests.test_bank_recon_finish import posting, post_line, url  # noqa: F401
from src import tally_service

HEAD = ["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"]


@pytest.fixture(autouse=True)
def clean_memory(TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("bank_alias|%") | AppSetting.key.like("bank_ledger_rules|%") | AppSetting.key.like("bank_batch|%")).delete(synchronize_session=False)
        db.commit()


def fake_receipts(monkeypatch, bank):
    seen = []

    def post(db, req, user, tag, replace=None):
        seen.append((req.customer, req.invoice_ref, req.amount, req.instrument_ref))
        bank["entries"].append({"date": req.receipt_date, "type": "Receipt", "number": f"R{len(seen)}", "master_id": f"M{len(seen)}", "direction": "in",
                                "amount": req.amount, "refs": [req.instrument_ref], "party": req.customer})
        return {"success": True, "voucher_no": f"R{len(seen)}", "vch_type": "Receipt", "message": "ok"}
    monkeypatch.setattr(customer_posting, "post_receipt", post)
    return seen


def test_the_payers_name_is_found_in_the_narration():
    assert rc.payer_of("UPI/300498026001/RAVI STEELS/TMBL/UPI") == "RAVISTEELS"
    assert rc.payer_of("NEFT-TMBLH26096619095-RAVI STEELS") == "RAVISTEELS"
    assert rc.payer_of("MBank/123/Tr by RAVI STEELS") == "RAVISTEELS"
    assert rc.payer_of("TR/PANDA/CASH") == "PANDA"
    assert rc.payer_of("UPI/300498026001") == ""


def test_a_payer_posted_to_another_customer_is_remembered_and_trusted_next_time(client, superadmin_headers, bank, monkeypatch):
    invs = [{"customer": "Rani Stores", "ref": "INV-C", "amount": 5000.0, "date": "2026-10-01"},
            {"customer": "Rani Stores", "ref": "INV-E", "amount": 3000.0, "date": "2026-10-02"},
            {"customer": "Ganesh Traders", "ref": "INV-G", "amount": 3000.0, "date": "2026-10-03"}]
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in invs])
    fake_receipts(monkeypatch, bank)
    rows = [HEAD, ["02/11/26", "UPI/300498026001/KUMAR JR/TMBL/UPI", "", None, 5000, 5000],
            ["03/11/26", "UPI/300498026002/KUMAR JR/TMBL/UPI", "", None, 3000, 8000]]
    rv = upload(client, superadmin_headers, rows).json()
    plan = client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()
    assert [x["date"] for x in plan["ready"]] == ["2026-11-02"] and "2 open invoices" in plan["needs_you"][0]["why"]    # 3,000: Rani or Ganesh?
    first = next(x for x in plan["ready"])
    # the user posts the 5,000 to Rani Stores by hand
    r = client.post(url(rv["id"], f"/lines/{first['line_id']}/receive"), json={"customer": "Rani Stores", "invoice_ref": "INV-C"}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    mem = client.get("/api/banking/remembered", params={"company": CO}, headers=superadmin_headers).json()
    assert mem["payers"]["KUMARJR"]["customer"] == "Rani Stores"
    plan = client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()
    assert plan["needs_you"] == [] and plan["ready"][0]["customer"] == "Rani Stores" and plan["ready"][0]["named"] is True
    assert "remembered" in plan["ready"][0]["how"].lower()
    # forgotten again: back to asking
    d = client.delete("/api/banking/remembered", params={"company": CO, "what": "payer", "key": "KUMARJR"}, headers=superadmin_headers)
    assert d.status_code == 200 and d.json()["payers"] == {}
    assert client.delete("/api/banking/remembered", params={"company": CO, "what": "payer", "key": "KUMARJR"}, headers=superadmin_headers).status_code == 404


def test_a_name_already_in_the_narration_is_not_remembered(client, superadmin_headers, bank, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [{"customer": "Rani Stores", "ref": "INV-C", "amount": 5000.0, "date": "2026-10-01"}])
    fake_receipts(monkeypatch, bank)
    rv = upload(client, superadmin_headers, [HEAD, ["02/11/26", "UPI/300498026001/RANI STORES/TMBL/UPI", "", None, 5000, 5000]]).json()
    lid = rv["lines"][0]["id"]
    assert client.post(url(rv["id"], f"/lines/{lid}/receive"), json={"customer": "Rani Stores", "invoice_ref": "INV-C"}, headers=superadmin_headers).status_code == 200
    assert client.get("/api/banking/remembered", params={"company": CO}, headers=superadmin_headers).json()["payers"] == {}


INVS = [{"customer": "Rani Stores", "ref": "INV-1", "amount": 2000.0, "date": "2026-09-01"},
        {"customer": "Rani Stores", "ref": "INV-2", "amount": 3000.0, "date": "2026-09-15"},
        {"customer": "Rani Stores", "ref": "INV-3", "amount": 4000.0, "date": "2026-10-01"}]


def test_one_deposit_for_several_invoices_is_split_oldest_first(client, superadmin_headers, bank, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in INVS])
    seen = fake_receipts(monkeypatch, bank)
    rows = [HEAD, ["02/11/26", "UPI/300498026001/RANI STORES/TMBL/UPI", "", None, 6000, 6000],        # 2,000 + 3,000 + 1,000 of INV-3
            ["03/11/26", "UPI/300498026002/RANI STORES/TMBL/UPI", "", None, 20000, 26000]]             # more than all three invoices: an advance
    rv = upload(client, superadmin_headers, rows).json()
    plan = client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()
    assert plan["ready"] == [] and plan["part"] == [] and len(plan["split"]) == 1
    s = plan["split"][0]
    assert [(a["invoice_ref"], a["amount"], a["full"]) for a in s["allocations"]] == [("INV-1", 2000.0, True), ("INV-2", 3000.0, True), ("INV-3", 1000.0, False)]
    assert "advance" in plan["needs_you"][0]["why"] and plan["needs_you"][0]["date"] == "2026-11-03"
    r = client.post(url(rv["id"], "/settle"), json={"line_ids": [s["line_id"]]}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    out = r.json()["settled"]
    assert out["failed"] == [] and out["batch"]
    assert seen == [("Rani Stores", "INV-1", 2000.0, "300498026001"), ("Rani Stores", "INV-2", 3000.0, "300498026001"), ("Rani Stores", "INV-3", 1000.0, "300498026001")]
    d = lines_by_date(r.json())["2026-11-02"]
    assert d["status"] == "matched" and [e["master_id"] for e in d["match"]["entries"]] == ["M1", "M2", "M3"]       # one line pairs with all three Receipts


def test_a_split_must_add_up_to_the_deposit(client, superadmin_headers, bank, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in INVS])
    seen = fake_receipts(monkeypatch, bank)
    rv = upload(client, superadmin_headers, [HEAD, ["02/11/26", "UPI/300498026001/RANI STORES/TMBL/UPI", "", None, 6000, 6000]]).json()
    lid = rv["lines"][0]["id"]
    bad = client.post(url(rv["id"], f"/lines/{lid}/receive-split"), json={"customer": "Rani Stores", "allocations": [
        {"invoice_ref": "INV-1", "amount": 2000}, {"invoice_ref": "INV-2", "amount": 3000}]}, headers=superadmin_headers)
    assert bad.status_code == 422 and "add up" in bad.json()["detail"] and seen == []
    ok = client.post(url(rv["id"], f"/lines/{lid}/receive-split"), json={"customer": "Rani Stores", "allocations": [
        {"invoice_ref": "INV-1", "amount": 2000}, {"invoice_ref": "INV-2", "amount": 4000}]}, headers=superadmin_headers)
    assert ok.status_code == 200, ok.text
    assert [(s[1], s[2]) for s in seen] == [("INV-1", 2000.0), ("INV-2", 4000.0)]


def test_a_batch_is_undone_by_masterid_and_the_lines_return_to_not_in_tally(client, superadmin_headers, bank, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [{"customer": "Abdul Kadhar", "ref": "INV-A", "amount": 1180.0, "date": "2026-10-01"},
                                                                           {"customer": "Bala Dinisha B", "ref": "INV-B", "amount": 3000.0, "date": "2026-10-02"}])
    fake_receipts(monkeypatch, bank)
    deleted = []

    def delete(company, raw, vch_type):
        deleted.append((raw["master_id"], vch_type, raw["date"]))
        bank["entries"] = [e for e in bank["entries"] if e["master_id"] != raw["master_id"]]
    monkeypatch.setattr(customer_changes, "delete_voucher", delete)
    rows = [HEAD, ["02/11/26", "UPI/300498026001/ABDUL KADHAR/TMBL/UPI", "", None, 1180, 1180],
            ["03/11/26", "NEFT/BALA DINISHA/TMBLH2609", "", None, 3000, 4180]]
    rv = upload(client, superadmin_headers, rows).json()
    ids = [x["line_id"] for x in client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()["ready"]]
    posted = client.post(url(rv["id"], "/settle"), json={"line_ids": ids}, headers=superadmin_headers).json()
    assert [x["status"] for x in posted["lines"]] == ["matched", "matched"]
    bid = posted["settled"]["batch"]
    listed = client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"]
    assert [(b["id"], b["kind"], len(b["items"]), b["undone"]) for b in listed] == [(bid, "receipts", 2, False)]
    r = client.post(url(rv["id"], f"/batches/{bid}/undo"), headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert sorted(d[0] for d in deleted) == ["M1", "M2"] and {d[1] for d in deleted} == {"Receipt"} and {d[2] for d in deleted} == {"2026-11-02", "2026-11-03"}
    assert [x["status"] for x in r.json()["lines"]] == ["bank_only", "bank_only"]
    assert client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"][0]["undone"] is True
    assert client.post(url(rv["id"], f"/batches/{bid}/undo"), headers=superadmin_headers).status_code == 409        # not twice
    assert client.post(url(rv["id"], "/batches/nope/undo"), headers=superadmin_headers).status_code == 404


def test_undo_reports_what_tally_would_not_delete_and_keeps_that_part_of_the_batch(client, superadmin_headers, bank, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [{"customer": "Abdul Kadhar", "ref": "INV-A", "amount": 1180.0, "date": "2026-10-01"},
                                                                           {"customer": "Bala Dinisha B", "ref": "INV-B", "amount": 3000.0, "date": "2026-10-02"}])
    fake_receipts(monkeypatch, bank)

    def delete(company, raw, vch_type):
        if raw["master_id"] == "M2":
            raise HTTPException(409, "Tally did not delete it")
        bank["entries"] = [e for e in bank["entries"] if e["master_id"] != raw["master_id"]]
    monkeypatch.setattr(customer_changes, "delete_voucher", delete)
    rows = [HEAD, ["02/11/26", "UPI/300498026001/ABDUL KADHAR/TMBL/UPI", "", None, 1180, 1180],
            ["03/11/26", "NEFT/BALA DINISHA/TMBLH2609", "", None, 3000, 4180]]
    rv = upload(client, superadmin_headers, rows).json()
    ids = [x["line_id"] for x in client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()["ready"]]
    bid = client.post(url(rv["id"], "/settle"), json={"line_ids": ids}, headers=superadmin_headers).json()["settled"]["batch"]
    r = client.post(url(rv["id"], f"/batches/{bid}/undo"), headers=superadmin_headers).json()
    assert [f["message"] for f in r["undone"]["failed"]] == ["Tally did not delete it"] and len(r["undone"]["done"]) == 1
    b = client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"][0]
    assert b["undone"] is False and [i["master_ids"] for i in b["items"]] == [["M2"]]                  # only the one still in Tally stays in the batch


def test_a_remembered_ledger_posts_recurring_money_in_one_click(client, superadmin_headers, posting, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda cos: ([], None))
    rows = [HEAD, ["02/11/26", "UPI/300498026001/LANDLORD/TMBL/UPI", "", 15000, None, 85000],
            ["02/12/26", "UPI/300498026009/LANDLORD/TMBL/UPI", "", 15000, None, 70000]]
    rv = upload(client, superadmin_headers, rows, period_to="2026-12-31").json()
    first, second = rv["lines"][0], rv["lines"][1]
    plan = client.get(url(rv["id"], "/settle-plan"), params={"direction": "out"}, headers=superadmin_headers).json()
    assert plan["to_ledger"] == [] and plan["not_bills"] == 2                                           # nothing remembered yet
    assert post_line(client, superadmin_headers, rv["id"], first, kind="other", ledger="Rent").status_code == 200
    mem = client.get("/api/banking/remembered", params={"company": CO}, headers=superadmin_headers).json()
    assert mem["ledgers"]["out|LANDLORD"]["ledger"] == "Rent"
    plan = client.get(url(rv["id"], "/settle-plan"), params={"direction": "out"}, headers=superadmin_headers).json()
    assert [(p["line_id"], p["ledger"]) for p in plan["to_ledger"]] == [(second["id"], "Rent")] and plan["not_bills"] == 0
    r = client.post(url(rv["id"], "/settle-ledgers"), json={"line_ids": [second["id"], 99999], "direction": "out"}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    out = r.json()["settled"]
    assert [d["ledger"] for d in out["done"]] == ["Rent"] and len(out["failed"]) == 1 and out["batch"]
    assert [p["ledger"] for p in posting["posted"]] == ["Rent", "Rent"]
    assert lines_by_date(r.json())["2026-12-02"]["status"] == "matched"
    assert client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"][0]["kind"] == "ledger postings"


def test_a_remembered_ledger_that_is_gone_from_tally_is_not_offered(client, superadmin_headers, posting, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda cos: ([], None))
    rv = upload(client, superadmin_headers, [HEAD, ["02/11/26", "UPI/300498026001/LANDLORD/TMBL/UPI", "", 15000, None, 85000],
                                            ["02/12/26", "UPI/300498026009/LANDLORD/TMBL/UPI", "", 15000, None, 70000]], period_to="2026-12-31").json()
    post_line(client, superadmin_headers, rv["id"], rv["lines"][0], kind="other", ledger="Rent")
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"bank_ledgers": ["Canara Bank"], "bank_balances": {"Canara Bank": 30600.0}, "cash": [],
                                                                  "all_ledgers": ["Canara Bank", "Cash"]})
    plan = client.get(url(rv["id"], "/settle-plan"), params={"direction": "out"}, headers=superadmin_headers).json()
    assert plan["to_ledger"] == []
