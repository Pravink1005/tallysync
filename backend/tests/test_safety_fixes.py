"""v2.0.12 safety fixes:
1. never show / post another company's data when the chosen company is not open in Tally;
2. unpaid bills from ONE Tally read per company (was 2+ requests per supplier);
3. edit / delete refused when Tally has a payment against the bill (also one entered in Tally by hand).
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from backend.app.services import tally_gateway, unpaid_bills
from src import tally_service


def _bill(vno, ref, d, amt):
    return {"type": "Journal", "voucher_no": vno, "master_id": f"M{vno}", "ref": ref, "date": d, "bill_amount": amt, "paid_amount": 0.0,
            "narration": f"Bill {ref}", "item": "Course", "ledgers": ["Course", "X"],
            "allocations": [{"name": ref, "type": "New Ref", "amount": amt, "due_date": ""}]}


def _pay(vno, target, d, amt):
    return {"type": "Payment", "voucher_no": vno, "ref": "UTR", "date": d, "bill_amount": 0.0, "paid_amount": amt,
            "narration": "Payment entered in Tally", "item": "Canara Bank", "ledgers": ["X", "Canara Bank"],
            "allocations": [{"name": target, "type": "Agst Ref", "amount": amt, "due_date": ""}]}


# A payment entered in Tally by hand (TallyFlow's own log knows nothing about it).
DATA = {
    "Blue Star": [_bill("1", "BS-1", "20261101", 1000.0), _bill("2", "BS-2", "20261101", 500.0),
                  _bill("3", "BS-3", "20261101", 300.0),
                  _pay("4", "BS-1", "20261102", 400.0), _pay("5", "BS-3", "20261102", 300.0)],
    "Kokila": [_bill("7", "K-1", "20261101", 250.0)],
}


# ----------------------------------------------------------------------------- 1. wrong company

@pytest.fixture
def tally_with(monkeypatch):
    sent = []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or "<ENVELOPE/>")

    def opened(*companies):
        monkeypatch.setattr(tally_service, "get_open_companies", lambda h=None, p=None: list(companies))
        return sent
    return opened


def test_statement_and_ledgers_never_read_another_company(tally_with):
    sent = tally_with("PK", "TF Test Co 3")
    with pytest.raises(LookupError, match="'TF QA Co' is not open"):
        tally_service.get_vendor_statement("TF QA Co", "Blue Star")
    with pytest.raises(LookupError, match="'TF QA Co' is not open"):
        tally_service.get_master_ledgers("TF QA Co")
    assert sent == []  # nothing was asked of PK instead


def test_statement_screen_says_company_is_not_open(client, superadmin_headers, tally_with, monkeypatch):
    tally_with("PK")
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: True)
    tally_gateway.clear_read_cache()
    res = client.get("/api/vendors/Blue%20Star/statement?company=QA_Company_A", headers=superadmin_headers)
    assert res.status_code == 409 and "'QA_Company_A' is not open in Tally Prime" in res.json()["detail"]
    m = client.get("/api/masters?company=QA_Company_A", headers=superadmin_headers)
    assert m.status_code != 200 or not m.json().get("vendors")  # never PK's suppliers


def test_bill_is_never_posted_into_a_similarly_named_company(monkeypatch):
    posted = []
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["TF Test Co 3", "PK"])
    monkeypatch.setattr(tally_gateway, "post_single_bill", lambda **kw: posted.append(kw) or {"success": True})
    ok, msg = tally_gateway.create_bill_transaction(company="TF Test Co", vendor="V", ref="R", date="2026-11-01",
                                                    amount=10, item="Course", username="u")
    assert not ok and "not currently loaded" in msg and posted == []
    ok, _ = tally_gateway.create_bill_transaction(company="tf test co 3", vendor="V", ref="R", date="2026-11-01",
                                                  amount=10, item="Course", username="u")
    assert posted and posted[0]["company"] == "TF Test Co 3"  # same name, other case: fine


# ----------------------------------------------------------------------------- 2. one read

def test_unpaid_rows_from_one_read():
    rows = unpaid_bills.from_transactions("PK", DATA, groups={"bs-2": "Indirect Expenses"})
    by = {r["ref"]: r for r in rows}
    assert set(by) == {"BS-1", "BS-2", "K-1"}  # BS-3 fully paid
    bs1 = by["BS-1"]
    assert (bs1["amount"], bs1["original_amount"], bs1["paid_amount"], bs1["voucher_no"]) == (600.0, 1000.0, 400.0, "1")
    assert bs1["payments"] == [{"voucher_no": "4", "date": "20261102", "amount": 400.0, "type": "Payment", "is_note": False}]
    assert bs1["label"] == "Bill #BS-1 (20261101) — ₹600.00 (Partially Paid: ₹600.00 of ₹1,000.00)"
    assert by["BS-2"]["group"] == "Indirect Expenses" and by["K-1"]["group"] == "Fixed Assets"
    assert [r["ref"] for r in rows][:2] == ["BS-2", "BS-1"]  # per supplier, newest voucher first


@pytest.fixture
def fake_reads(monkeypatch):
    reads = []
    tally_gateway.clear_read_cache()
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["PK"])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"vendors": list(DATA)})
    monkeypatch.setattr(unpaid_bills, "_groups", lambda c: {})

    def tx(company, vendors):
        reads.append((company, tuple(vendors)))
        return {v: DATA[v] for v in vendors}
    monkeypatch.setattr(tally_gateway, "fetch_supplier_transactions", tx)
    yield reads
    tally_gateway.clear_read_cache()


def test_unpaid_list_is_one_tally_read_per_company(fake_reads):
    rows = tally_gateway.fetch_unpaid_bills(["PK"])
    assert len(rows) == 3 and len(fake_reads) == 1 and fake_reads[0] == ("PK", ("Blue Star", "Kokila"))
    with pytest.raises(HTTPException) as e:
        tally_gateway.fetch_unpaid_bills(["TF QA Co"])
    assert e.value.status_code == 409


# ----------------------------------------------------------------------------- 3. paid bills

def test_bill_paid_in_tally_by_hand_cannot_be_edited_or_deleted(fake_reads):
    with pytest.raises(HTTPException) as e:
        tally_gateway.open_bill_for_change("PK", "BS-1", "edited")
    assert e.value.status_code == 409
    assert "Tally has payments against it (₹400.00 of ₹1,000.00 settled: Payment 4)" in e.value.detail
    with pytest.raises(HTTPException) as e:
        tally_gateway.open_bill_for_change("PK", "bs-3", "deleted")  # fully paid
    assert "already paid or settled" in e.value.detail
    assert tally_gateway.open_bill_for_change("PK", "BS-2", "edited")["voucher_no"] == "2"


def test_check_always_reads_tally_fresh(fake_reads):
    tally_gateway.fetch_unpaid_bills(["PK"])
    tally_gateway.open_bill_for_change("PK", "K-1", "edited")
    assert len(fake_reads) == 2  # the cached list was not trusted


def test_gateway_edit_and_delete_refuse_paid_bills_and_use_tallys_voucher_number(fake_reads, monkeypatch):
    deleted, updated = [], []
    monkeypatch.setattr(tally_gateway, "delete_bill_record", lambda **kw: deleted.append(kw) or (True, "deleted"))
    monkeypatch.setattr(tally_gateway, "update_bill_record", lambda **kw: updated.append(kw) or (True, "updated"))
    monkeypatch.setattr(tally_gateway, "log_activity", lambda **kw: None)
    ok, msg = tally_gateway.delete_bill_transaction(company="PK", ref="BS-1", reason="dup", username="u")
    assert not ok and "Payment 4" in msg and deleted == []
    ok, msg = tally_gateway.update_bill_transaction(company="PK", orig_ref="BS-1", vendor="Blue Star", date="2026-11-01",
                                                    amount=5, item="Course", username="u")
    assert not ok and "Payment 4" in msg and updated == []
    assert tally_gateway.delete_bill_transaction(company="PK", ref="K-1", reason="dup", username="u")[0]
    assert deleted[0]["master_id"] == "M7" and deleted[0]["vch_date"] == "20261101"


def test_api_edit_of_bill_paid_in_tally_is_refused(client, superadmin_headers, fake_reads, monkeypatch):
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["QA_Company_A"])
    res = client.put("/api/bills/BS-1", json={"company": "QA_Company_A", "vendor": "Blue Star", "item": "Course",
                                              "amount": 900, "date": "2026-11-01"}, headers=superadmin_headers)
    assert res.status_code == 409 and "Payment 4" in res.json()["detail"]
    res = client.request("DELETE", "/api/bills/BS-1", json={"company": "QA_Company_A", "reason": "Entered twice"},
                         headers=superadmin_headers)
    assert res.status_code == 409 and "Payment 4" in res.json()["detail"]


# ----------------------------------------------------------------------------- src details

def test_delete_never_retries_with_the_bill_number_as_voucher_number(monkeypatch):
    calls = []
    monkeypatch.setattr(tally_service, "delete_single_voucher", lambda **kw: calls.append(kw) or {"deleted": 0})
    ok, _ = tally_service.delete_bill_record(company="PK", bill_ref="5", vch_date="20261101", vch_no="12")
    assert not ok and [c["vch_no"] for c in calls] == ["12"]  # never Journal 5 (another bill)


def test_posting_no_longer_rewrites_the_offline_snapshot(monkeypatch):
    captured = []
    monkeypatch.setattr(tally_service, "capture_tally_snapshot", lambda *a, **k: captured.append(a))
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda *a, **k: None)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k:
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    monkeypatch.setattr(tally_service, "append_bill_to_excel", lambda **k: None, raising=False)
    res = tally_service.post_single_bill("PK", "2026-11-01", "Blue Star", item_name="Course", amount=10, invoice_no="X-1")
    assert res["success"] and captured == []


def test_delete_is_by_masterid_never_by_number(monkeypatch):
    """Tally ignores the voucher type when deleting by date + number: on a real TallyPrime
    'Receipt 1 of 02-11' deleted Payment 1 of 02-11. TallyFlow deletes by MasterID."""
    import xml.etree.ElementTree as ET
    sent = []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><DELETED>1</DELETED></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    tally_service.delete_bill_record(company="PK", bill_ref="B-1", vch_date="20261102", vch_no="3", master_id="36")
    v = ET.fromstring(sent[-1]).find(".//VOUCHER")
    assert v.attrib["TAGNAME"] == "MasterID" and v.attrib["TAGVALUE"] == "36" and v.attrib["VCHTYPE"] == "Journal"
    assert ET.fromstring(sent[-1]).find(".//HEADER/ID").text == "Vouchers"


def test_edit_delete_refused_without_an_exact_tally_id(fake_reads, monkeypatch):
    deleted = []
    monkeypatch.setattr(tally_gateway, "delete_bill_record", lambda **kw: deleted.append(kw) or (True, "deleted"))
    for txs in DATA.values():
        for t in txs:
            t.pop("master_id", None)
    try:
        ok, msg = tally_gateway.delete_bill_transaction(company="PK", ref="K-1", reason="dup", username="u")
        assert not ok and "Could not identify bill 'K-1' exactly" in msg and deleted == []
    finally:
        for txs in DATA.values():
            for t in txs:
                if t["type"] == "Journal":
                    t["master_id"] = f"M{t['voucher_no']}"


# ----------------------------------------------------------------------------- the same bill number for two suppliers

def test_edit_and_delete_find_the_bill_by_number_and_supplier(monkeypatch, client, superadmin_headers):
    rows = [{"company": "PK", "vendor": "Blue Star", "ref": "INV-1", "date": "20261101", "voucher_no": "1", "master_id": "M-BS",
             "amount": 100.0, "original_amount": 100.0, "settled_amount": 0, "payments": []},
            {"company": "PK", "vendor": "Kokila", "ref": "INV-1", "date": "20261102", "voucher_no": "2", "master_id": "M-KO",
             "amount": 200.0, "original_amount": 200.0, "settled_amount": 0, "payments": []}]
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills", lambda cs: [dict(r) for r in rows])
    assert tally_gateway.open_bill_for_change("PK", "INV-1", "deleted", "Kokila")["master_id"] == "M-KO"
    assert tally_gateway.open_bill_for_change("PK", "inv-1", "edited", " blue star ")["master_id"] == "M-BS"
    with pytest.raises(HTTPException) as e:                                  # no supplier given: refused, never guessed
        tally_gateway.open_bill_for_change("PK", "INV-1", "deleted")
    assert e.value.status_code == 409 and "more than one supplier" in e.value.detail and "Kokila" in e.value.detail
    with pytest.raises(HTTPException):                                       # that supplier has no open bill INV-1
        tally_gateway.open_bill_for_change("PK", "INV-1", "deleted", "Ravi")

    deleted = []
    from src import tally_service
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "delete_bill_record", lambda **kw: deleted.append(kw["master_id"]) or (True, "deleted"), raising=False)
    monkeypatch.setattr(tally_service, "delete_bill_record", lambda **kw: deleted.append(kw["master_id"]) or (True, "deleted"))
    r = client.request("DELETE", "/api/bills/INV-1", json={"company": "PK", "vendor": "Kokila", "reason": "duplicate"}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert deleted == ["M-KO"]                                               # Kokila's bill, not Blue Star's
