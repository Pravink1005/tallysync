"""Fixes from the review of the bank-reconciliation changes: names are matched as whole words (no PRIYA inside PRIYADHARSHINI),
a part payment planned against an unticked earlier one is never offered on its own, the local Receipt register keeps the Round Off
credit, ledger postings carry the UTR from the narration and are undoable by the MasterID they returned. Tally is faked."""

from __future__ import annotations

import pytest

from backend.app.models import AppSetting
from backend.app.services import bank_match as bm
from backend.app.services import bank_recon as rc
from backend.app.services import customer_posting as cp
from backend.app.services import tally_gateway
from backend.tests.test_bank_memory_undo_split import HEAD, clean_memory, fake_receipts  # noqa: F401
from backend.tests.test_bank_recon import CO, bank, lines_by_date, upload  # noqa: F401
from backend.tests.test_bank_recon_finish import posting, post_line, url  # noqa: F401
from backend.tests.test_customers_more import tally  # noqa: F401  (the fake Tally with a Receipt and an invoice)


# ----------------------------------------------------------------------------- 1. names: whole words, not pieces of words

@pytest.mark.parametrize("party,narration", [
    ("ANANTHA PRIYA", "UPI/611122/PRIYADHARSHINI/CNRB/UPI"),            # PRIYA is only the start of PRIYADHARSHINI
    ("Hariram Kumar", "UPI/611123/SIVAKUMAR/CNRB/UPI"),                  # KUMAR inside SIVAKUMAR
    ("Hariram Kumar", "UPI/611124/SANKAR KUMAR K/CNRB/UPI"),             # KUMAR alone never names a person
    ("LAKSHMI BHARATHI.P", "UPI/611125/G GAJALAKSHMI/CNRB/UPI"),
    ("Vignesh", "UPI/611126/KEPPANA VIGNESW/CNRB/UPI"),                  # one near word of a one-word name: too weak
    ("VIJAY SELVAM.V", "UPI/611127/SELVA PRAKASH.P/CNRB/UPI"),           # one near word, short, of a longer name
])
def test_a_piece_of_a_name_is_not_the_customer(party, narration):
    assert not bm._name_in(party, narration)
    assert not bm.name_like(party, narration)


@pytest.mark.parametrize("party,narration", [
    ("Abdul Kadhar", "UPI/300498026001/ABDUL KADHAR/TMBL/UPI"),
    ("Ravi Steels Private Limited", "NEFT-TMBLH26096619095-RAVI STEELS"),
    ("Selvam Stores", "UPI/1/SELVAMSTORES/TMBL"),                         # glued to a business word
    ("Kamal Chandar", "UPI/2/KAMAL CHANDAR/TMBL"),
    ("Hariram Kumar", "UPI/3/HARIRAM K/TMBL"),                            # one distinctive word of two
])
def test_the_real_name_is_still_found(party, narration):
    assert bm._name_in(party, narration)


def test_a_spelling_slip_is_still_suggested():
    assert bm.name_like("JOYPHINE SILVYA", "UPI/632357736917/Ms JOPHINE SILV/CNRB/UPI") and not bm._name_in("JOYPHINE SILVYA", "UPI/1/Ms JOPHINE SILV/CNRB")
    assert not bm.name_like("JOYPHINE SILVYA", "UPI/1/RAVI KUMAR/SBIN")


def test_several_invoices_of_one_amount_still_name_the_likely_customer(client, superadmin_headers, bank, monkeypatch):
    invs = [{"customer": c, "ref": f"INV-{n}", "amount": 799.0, "date": "2026-10-0%d" % n}
            for n, c in enumerate(["JOYPHINE SILVYA", "Rani Stores", "Ganesh Traders"], 1)]
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in invs])
    rv = upload(client, superadmin_headers, [HEAD, ["19/11/26", "UPI/632357736917/Ms JOPHINE SILV/CNRB/UPI", "", None, 799, 799]]).json()
    plan = client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()
    assert plan["ready"] == [] and plan["needs_you"][0]["customer"] == "JOYPHINE SILVYA"       # still not posted for you
    assert "3 open invoices" in plan["needs_you"][0]["why"]


# ----------------------------------------------------------------------------- 2. an unticked part payment changes nothing for other lines

INVS = [{"customer": "SANKAR KUMAR", "ref": "INV-S", "amount": 5000.01, "date": "2026-05-01"},
        {"customer": "Rani Stores", "ref": "INV-R1", "amount": 4000.0, "date": "2026-05-02"},
        {"customer": "Rani Stores", "ref": "INV-R2", "amount": 3000.0, "date": "2026-05-03"}]


def test_a_split_or_part_payment_does_not_make_a_later_line_a_sure_match(client, superadmin_headers, bank, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(i) for i in INVS])
    seen = fake_receipts(monkeypatch, bank)
    rows = [HEAD, ["02/11/26", "UPI/611111111111/SANKAR KUMAR/CNRB/UPI", "", None, 2000, 2000],      # part payment of INV-S
            ["03/11/26", "UPI/611111111112/SANKAR KUMAR/CNRB/UPI", "", None, 3000.01, 5000.01],      # the rest: planned against what is left
            ["04/11/26", "UPI/611111111113/SOMEBODY ELSE/CNRB/UPI", "", None, 3000, 8000.01]]        # a stranger's 3,000: Rani's INV-R2 only by amount
    rv = upload(client, superadmin_headers, rows).json()
    plan = client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()
    assert [(p["date"], p["invoice_ref"], p["amount"], p["after"]) for p in plan["part"]][0] == ("2026-11-02", "INV-S", 2000.0, [])
    first, second = plan["part"][0], None
    # the second line (3,000.01) is the rest of INV-S: it depends on the first one, which is not ticked for you
    dep = [p for p in plan["part"] + plan["ready"] if p["date"] == "2026-11-03"]
    assert dep and dep[0]["after"] == [first["line_id"]] and dep[0]["invoice_balance"] == 3000.01
    # the stranger's 3,000 matches Rani's INV-R2 by amount alone (not ticked: unnamed), exactly as before; INV-S is not touched by it
    stranger = [p for p in plan["ready"] if p["date"] == "2026-11-04"]
    assert stranger and stranger[0]["customer"] == "Rani Stores" and stranger[0]["named"] is False
    # posting only the dependent line is refused: nothing is sent to Tally
    r = client.post(url(rv["id"], "/settle"), json={"line_ids": [dep[0]["line_id"]]}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    out = r.json()["settled"]
    assert out["done"] == [] and "earlier part payment" in out["failed"][0]["message"] and seen == []
    # both, in any order: the earlier one is posted first
    r = client.post(url(rv["id"], "/settle"), json={"line_ids": [dep[0]["line_id"], first["line_id"]]}, headers=superadmin_headers)
    out = r.json()["settled"]
    assert out["failed"] == [] and [(s[1], s[2]) for s in seen] == [("INV-S", 2000.0), ("INV-S", 3000.01)]


def test_a_failed_first_instalment_stops_the_one_after_it(client, superadmin_headers, bank, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_invoices", lambda cos: [dict(INVS[0])])
    seen = fake_receipts(monkeypatch, bank)
    real = cp.post_receipt

    def refuse_first(db, req, user, tag, replace=None):
        if not seen and req.amount == 2000:
            from fastapi import HTTPException
            raise HTTPException(400, "Tally said no")
        return {"success": True, "voucher_no": "R9", "vch_type": "Receipt", "message": "ok"}
    monkeypatch.setattr(cp, "post_receipt", refuse_first)
    rows = [HEAD, ["02/11/26", "UPI/611111111111/SANKAR KUMAR/CNRB/UPI", "", None, 2000, 2000],
            ["03/11/26", "UPI/611111111112/SANKAR KUMAR/CNRB/UPI", "", None, 3000.01, 5000.01]]
    rv = upload(client, superadmin_headers, rows).json()
    plan = client.get(url(rv["id"], "/settle-plan"), headers=superadmin_headers).json()
    ids = [p["line_id"] for p in plan["part"]]
    assert len(ids) == 2
    out = client.post(url(rv["id"], "/settle"), json={"line_ids": ids}, headers=superadmin_headers).json()["settled"]
    assert out["done"] == [] and len(out["failed"]) == 2 and "Tally said no" in out["failed"][0]["message"] and "earlier part payment" in out["failed"][1]["message"]
    assert real is not None


# ----------------------------------------------------------------------------- 3. the Receipt register keeps the Round Off credit

def test_the_receipt_register_balances_when_there_is_a_round_off(client, superadmin_headers, tally, monkeypatch):
    rows = []
    monkeypatch.setattr(cp, "_register", lambda company, kind, d, lines: rows.append((kind, lines)))
    # INV/2026-27/004 is 5,000 less a receipt of 1,000: 4,000 open. 4,000.01 paid: 0.01 goes to Round Off
    r = client.post("/api/customers/receipts", json={"company": "QA_Company_A", "customer": "Asha Traders", "invoice_ref": "INV/2026-27/004",
                                                     "receipt_mode": "Cash", "receipt_date": "2026-11-02", "amount": 4000.01, "roundoff_amount": 0.01},
                    headers=superadmin_headers)
    assert r.status_code in (200, 201), r.text
    kind, lines = rows[-1]
    assert kind == "receipt"
    debit = round(sum(d or 0 for _n, d, _c in lines), 2)
    credit = round(sum(c or 0 for _n, _d, c in lines), 2)
    assert debit == credit == 4000.01 and any(n.lower().startswith("round") and c == 0.01 for n, _d, c in lines)


# ----------------------------------------------------------------------------- 4 + 5. ledger postings: the UTR, and undo by the MasterID returned

def test_a_ledger_posting_carries_the_utr_and_is_undone_by_the_masterid_it_returned(client, superadmin_headers, posting, monkeypatch):
    from backend.app.services import customer_changes
    rows = [HEAD, ["02/11/26", "NEFT/TMBLH26096619095/CITY LANDLORD/TMBL", "2394459", 15000, None, 85000]]      # TMB's short serial in the reference column
    rv = upload(client, superadmin_headers, rows).json()
    r = post_line(client, superadmin_headers, rv["id"], rv["lines"][0], kind="other", ledger="Rent")
    assert r.status_code == 200, r.text
    assert posting["posted"][0]["ref"] == "TMBLH26096619095"             # the UTR of the narration, not the 7-digit serial
    # settle-ledgers: the second payment is posted through the remembered ledger and recorded in a batch with its MasterID
    rows2 = [HEAD, ["03/11/26", "NEFT/TMBLH26096619096/CITY LANDLORD/TMBL", "2394460", 15000, None, 70000]]
    rv2 = upload(client, superadmin_headers, rows2).json()
    plan = client.get(url(rv2["id"], "/settle-plan?direction=out"), headers=superadmin_headers).json()
    assert [p["ledger"] for p in plan["to_ledger"]] == ["Rent"]
    done = client.post(url(rv2["id"], "/settle-ledgers"), json={"line_ids": [plan["to_ledger"][0]["line_id"]], "direction": "out"}, headers=superadmin_headers)
    assert done.status_code == 200, done.text
    bid = done.json()["settled"]["batch"]
    assert bid
    batch = client.get(url(rv2["id"], "/batches"), headers=superadmin_headers).json()["batches"][0]
    assert batch["items"][0]["master_ids"] == [posting["posted"] and "N2"]
    gone = []
    monkeypatch.setattr(customer_changes, "delete_voucher", lambda company, raw, t: gone.append(raw["master_id"]))
    assert client.post(url(rv2["id"], f"/batches/{bid}/undo"), headers=superadmin_headers).status_code == 200
    assert gone == ["N2"]
