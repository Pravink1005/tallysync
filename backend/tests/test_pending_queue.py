"""Save when Tally is offline: queue, ordering, no double posting, permissions."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.models import PendingEntry
from backend.app.routers import bills as bills_router
from backend.app.routers import payments as payments_router
from backend.app.services import pending_queue, tally_gateway
from src import tally_connection as tc
from src import tally_service

BILL = {"company": "Acme", "vendor": "Ravi Traders", "ref": "INV-77", "date": "2026-11-17",
        "amount": 5000, "item": "Office chairs", "group": "Fixed Assets"}
PAYMENT = {"company": "Acme", "vendor": "Ravi Traders", "ref": "INV-77", "payment_mode": "Cash",
           "payment_date": "2026-11-18", "amount": 5000}


class FakeTally:
    def __init__(self):
        self.online = False
        self.posted = []          # (kind, ref, tag) in posting order
        self.in_tally = set()     # tags Tally "has"
        self.fail_refs = set()    # refs Tally rejects
        self.drop_after = None    # go offline after this many posts


@pytest.fixture
def tally(monkeypatch, tmp_path, TestingSessionLocal):
    t = FakeTally()
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        db.commit()
    monkeypatch.setattr(tc, "_config_file", lambda: tmp_path / "tally_connection.json")
    monkeypatch.setattr(tc, "_state", {"host": "127.0.0.1", "port": 9000, "user_chosen": False, "exe": ""})
    monkeypatch.setattr(tc, "_loaded", True)

    reachable = lambda: t.online  # noqa: E731
    for mod in (bills_router, payments_router, tally_gateway):
        monkeypatch.setattr(mod, "is_tally_reachable", reachable)

    def _maybe_drop():
        if t.drop_after is not None and len(t.posted) >= t.drop_after:
            t.online = False
            raise HTTPException(status_code=503, detail="Tally Prime is offline")

    def fake_bill(**kw):
        _maybe_drop()
        if kw["ref"] in t.fail_refs:
            return False, "Voucher date is outside the financial year"
        t.posted.append(("bill", kw["ref"], kw.get("narration_tag")))
        t.in_tally.add(kw.get("narration_tag"))
        return True, f"Bill #{kw['ref']} posted"

    def fake_payment(**kw):
        _maybe_drop()
        t.posted.append(("payment", kw["ref"], kw.get("narration_tag")))
        t.in_tally.add(kw.get("narration_tag"))
        return True, "Payment recorded", {}

    def fake_exists(company, date_str, tag, host=None, port=None):
        if not t.online:
            raise ConnectionError("offline")
        return tag in t.in_tally

    monkeypatch.setattr(tally_gateway, "create_bill_transaction", fake_bill)
    monkeypatch.setattr(tally_gateway, "create_payment_transaction", fake_payment)
    monkeypatch.setattr(tally_service, "voucher_with_tag_exists", fake_exists)
    monkeypatch.setattr(tally_gateway, "clear_read_cache", lambda: None)
    monkeypatch.setattr(tally_gateway, "find_existing_bill", lambda c, v, r: None)
    return t


def _open(client, headers):
    return client.get("/api/pending", headers=headers).json()


def test_bill_is_saved_when_tally_offline(client: TestClient, superadmin_headers, tally):
    res = client.post("/api/bills", json=BILL, headers=superadmin_headers)
    assert res.status_code == 201
    body = res.json()
    assert body["queued"] is True and body["pending_id"]
    assert tally.posted == []

    entries = _open(client, superadmin_headers)
    assert [(e["kind"], e["ref"], e["status"]) for e in entries] == [("bill", "INV-77", "waiting")]
    assert entries[0]["tag"] == f"TF-{body['pending_id']}"

    summary = client.get("/api/pending/summary", headers=superadmin_headers).json()
    assert summary["waiting"] == 1 and summary["tally_online"] is False


def test_saved_bill_shows_as_unpaid_and_pending(client, superadmin_headers, tally, monkeypatch):
    monkeypatch.setattr(bills_router, "fetch_unpaid_bills_or_last_known", lambda comps: ([], None))
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    res = client.get("/api/bills/unpaid", params={"company": "Acme"}, headers=superadmin_headers).json()
    assert [(b["ref"], b["pending"]) for b in res["items"]] == [("INV-77", True)]


def test_same_bill_cannot_be_saved_twice(client, superadmin_headers, tally):
    assert client.post("/api/bills", json=BILL, headers=superadmin_headers).status_code == 201
    res = client.post("/api/bills", json=BILL, headers=superadmin_headers)
    assert res.status_code == 409
    tally.online = True  # also blocked when Tally is back but the first one is still waiting
    assert client.post("/api/bills", json=BILL, headers=superadmin_headers).status_code == 409


def test_payment_for_a_waiting_bill_waits_even_when_tally_is_online(client, superadmin_headers, tally):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    tally.online = True
    res = client.post("/api/payments", json=PAYMENT, headers=superadmin_headers)
    assert res.status_code == 201
    assert res.json()["queued"] is True
    assert "not in Tally yet" in res.json()["message"]
    assert tally.posted == []


def test_payment_checks_still_apply_offline(client, superadmin_headers, tally):
    bad = {**PAYMENT, "payment_mode": "UPI", "instrument_ref": "123", "bank_account": "HDFC"}
    res = client.post("/api/payments", json=bad, headers=superadmin_headers)
    assert res.status_code == 422
    assert _open(client, superadmin_headers) == []


def test_post_all_posts_bills_before_payments(client, superadmin_headers, tally):
    # payment saved first, its bill afterwards (different bill): still bills first
    client.post("/api/payments", json={**PAYMENT, "ref": "On Account"}, headers=superadmin_headers)
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    client.post("/api/payments", json=PAYMENT, headers=superadmin_headers)
    tally.online = True

    res = client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["posted"] == 3 and body["remaining"] == 0
    assert [p[0] for p in tally.posted] == ["bill", "payment", "payment"]
    assert all(p[2] and p[2].startswith("TF-") for p in tally.posted)  # tag sent to Tally
    assert _open(client, superadmin_headers) == []


def test_never_posted_twice_after_interrupted_post(client, superadmin_headers, tally, TestingSessionLocal):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    entry_id = _open(client, superadmin_headers)[0]["id"]
    # Simulate: an earlier try reached Tally but TallyFlow never heard back.
    with TestingSessionLocal() as db:
        e = db.get(PendingEntry, entry_id)
        e.attempts, e.status = 1, "posting"
        db.commit()
    tally.in_tally.add(f"TF-{entry_id}")
    tally.online = True

    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 1
    assert tally.posted == []  # found in Tally, not sent again
    assert "Already in Tally" in body["results"][0]["result_message"]


def test_rejected_bill_is_marked_failed_and_its_payment_waits(client, superadmin_headers, tally):
    tally.fail_refs.add("INV-77")
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    client.post("/api/payments", json=PAYMENT, headers=superadmin_headers)
    tally.online = True

    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 0 and body["failed"] == 2
    bill, pay = body["results"]
    assert bill["status"] == "failed" and "financial year" in bill["error"]
    assert pay["status"] == "failed" and "Waiting for its bill" in pay["error"]
    assert tally.posted == []

    # Fix the bill, post again: both go through, in order.
    tally.fail_refs.clear()
    bill_id = bill["id"]
    res =client.put(f"/api/pending/{bill_id}", json={**BILL, "date": "2026-11-01"}, headers=superadmin_headers)
    assert res.status_code == 200 and res.json()["status"] == "waiting"
    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 2
    assert [p[0] for p in tally.posted] == ["bill", "payment"]


def test_tally_going_offline_mid_way_loses_nothing(client, superadmin_headers, tally):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    client.post("/api/bills", json={**BILL, "ref": "INV-78"}, headers=superadmin_headers)
    tally.online = True
    tally.drop_after = 1

    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 1 and body["stopped_offline"] is True and body["remaining"] == 1
    left = _open(client, superadmin_headers)
    assert [(e["ref"], e["status"]) for e in left] == [("INV-78", "waiting")]


def test_post_while_still_offline_says_so(client, superadmin_headers, tally):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    res = client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert res.status_code == 503
    assert _open(client, superadmin_headers)[0]["status"] == "waiting"


def test_entry_is_only_posted_to_the_tally_it_was_saved_for(client, superadmin_headers, tally):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    tc.set_active("127.0.0.1", 9001)
    tally.online = True
    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 0
    assert "localhost:9000" in body["results"][0]["error"] and "localhost:9001" in body["results"][0]["error"]
    assert tally.posted == []


def test_an_entry_saved_by_an_older_version_for_127_0_0_1_is_posted_to_the_same_local_tally(client, superadmin_headers, tally, TestingSessionLocal):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    with TestingSessionLocal() as db:
        db.query(PendingEntry).update({"tally_host": "127.0.0.1"})           # how older versions saved this PC's Tally
        db.commit()
    tally.online = True
    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 1, body


def test_delete_waiting_entry(client, superadmin_headers, tally):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    entry_id = _open(client, superadmin_headers)[0]["id"]
    res = client.delete(f"/api/pending/{entry_id}", headers=superadmin_headers)
    assert res.status_code == 200 and res.json()["status"] == "cancelled"
    assert _open(client, superadmin_headers) == []
    tally.online = True
    client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert tally.posted == []


def test_posted_entry_cannot_be_edited_or_deleted(client, superadmin_headers, tally):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    entry_id = _open(client, superadmin_headers)[0]["id"]
    tally.online = True
    client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert client.delete(f"/api/pending/{entry_id}", headers=superadmin_headers).status_code == 409
    assert client.put(f"/api/pending/{entry_id}", json=BILL, headers=superadmin_headers).status_code == 409


def test_edit_is_validated(client, superadmin_headers, tally):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    entry_id = _open(client, superadmin_headers)[0]["id"]
    res = client.put(f"/api/pending/{entry_id}", json={**BILL, "amount": 0}, headers=superadmin_headers)
    assert res.status_code == 422


def test_users_only_see_their_own_entries(client, superadmin_headers, customer_a_headers, tally, TestingSessionLocal):
    _grant_pending(TestingSessionLocal, "qa_customer_a")
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    own = {**BILL, "company": "QA_Company_A", "ref": "A-1"}
    assert client.post("/api/bills", json=own, headers=customer_a_headers).status_code == 201

    mine = _open(client, customer_a_headers)
    assert [e["ref"] for e in mine] == ["A-1"]
    admin_view = _open(client, superadmin_headers)
    assert sorted(e["ref"] for e in admin_view) == ["A-1", "INV-77"]
    other_id = next(e["id"] for e in admin_view if e["ref"] == "INV-77")
    assert client.delete(f"/api/pending/{other_id}", headers=customer_a_headers).status_code == 404


def test_saving_is_written_to_audit_log(client, superadmin_headers, tally, monkeypatch):
    logged = []
    monkeypatch.setattr(pending_queue, "log_activity", lambda **kw: logged.append(kw))
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    tally.online = True
    client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert [l["action"] for l in logged] == ["OFFLINE_SAVED", "OFFLINE_POSTED"]
    assert "TF-" in logged[0]["diff_summary"]


# --- last-known Tally data ------------------------------------------------

def test_masters_fall_back_to_last_known_when_offline(monkeypatch, tmp_path):
    monkeypatch.setattr(tally_gateway, "_snapshot", None)
    monkeypatch.setattr(tally_gateway, "_snapshot_file", lambda: tmp_path / "snap.json")
    monkeypatch.setattr(tally_gateway, "_tally_host", lambda: "127.0.0.1")
    monkeypatch.setattr(tally_gateway, "_tally_port", lambda: 9000)
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda company: {"vendors": ["Ravi Traders"]})
    data, as_of = tally_gateway.fetch_masters_or_last_known("Acme")
    assert data == {"vendors": ["Ravi Traders"]} and as_of is None

    def offline(company):
        raise HTTPException(status_code=503, detail="offline")
    monkeypatch.setattr(tally_gateway, "fetch_masters", offline)
    monkeypatch.setattr(tally_gateway, "_snapshot", None)  # re-read from disk
    data, as_of = tally_gateway.fetch_masters_or_last_known("Acme")
    assert data == {"vendors": ["Ravi Traders"]} and as_of
    with pytest.raises(HTTPException):
        tally_gateway.fetch_masters_or_last_known("NeverSeen")


# --- Tally XML ------------------------------------------------------------

def test_tag_is_written_into_the_bill_narration(monkeypatch):
    sent = []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: True)
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda *a, **k: None)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda xml, *a, **k: sent.append(xml.decode()) or
                        "<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>")
    tally_service.post_single_bill(company="Acme", date_str="2026-11-17", vendor_name="Ravi Traders",
                                   item_name="Chairs", amount=100, invoice_no="INV-1", narration_tag="TF-ABCD1234")
    assert any("[TF-ABCD1234]</NARRATION>" in x for x in sent)


def test_tag_lookup_reads_tally_vouchers(monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: True)
    reply = ("<ENVELOPE><BODY><DATA><COLLECTION>"
             "<VOUCHER><NARRATION>Bill from X [TF-ABCD1234]</NARRATION></VOUCHER>"
             "</COLLECTION></DATA></BODY></ENVELOPE>")
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda *a, **k: reply)
    assert tally_service.voucher_with_tag_exists("Acme", "2026-11-17", "TF-ABCD1234") is True
    assert tally_service.voucher_with_tag_exists("Acme", "2026-11-17", "TF-00000000") is False

    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: False)
    with pytest.raises(ConnectionError):
        tally_service.voucher_with_tag_exists("Acme", "2026-11-17", "TF-ABCD1234")


def test_saved_bill_already_entered_in_tally_meanwhile_is_not_posted(client, superadmin_headers, tally, monkeypatch):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    tally.online = True
    monkeypatch.setattr(tally_gateway, "find_existing_bill",
                        lambda c, v, r: {"date": "2026-11-17", "amount": 5000.0} if r == "INV-77" else None)
    body = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert body["posted"] == 0 and body["failed"] == 1
    assert "already in Tally" in body["results"][0]["error"]
    assert tally.posted == []


def _grant_pending(TestingSessionLocal, username):
    from backend.app.models import User as _U
    with TestingSessionLocal() as db:
        u = db.query(_U).filter(_U.username == username).first()
        perms = [p for p in (u.permissions or "").split(",") if p]
        if "pending" not in perms:
            u.permissions = ",".join(perms + ["pending"])
            db.commit()


def test_pending_screen_needs_the_pending_permission(client, customer_a_headers, tally, TestingSessionLocal):
    from backend.app.models import User as _U
    with TestingSessionLocal() as db:
        u = db.query(_U).filter(_U.username == "qa_customer_a").first()
        u.permissions = ",".join(p for p in (u.permissions or "").split(",") if p and p != "pending")
        db.commit()
    assert client.get("/api/pending", headers=customer_a_headers).status_code == 403
    assert client.get("/api/pending/summary", headers=customer_a_headers).status_code == 403
    # saving while Tally is offline still works without it
    own = {**BILL, "company": "QA_Company_A", "ref": "A-9"}
    assert client.post("/api/bills", json=own, headers=customer_a_headers).json()["queued"]


def test_pending_permission_granted_once_to_users_who_add_or_pay(TestingSessionLocal):
    from backend.app.main import _grant_pending_permission_once
    from backend.app.models import AppSetting, User as _U
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key == "perm_pending_granted").delete()
        u = db.query(_U).filter(_U.username == "qa_customer_b").first()
        u.permissions = "pay_bill"
        db.commit()
        _grant_pending_permission_once(db)
        assert db.query(_U).filter(_U.username == "qa_customer_b").first().permissions == "pay_bill,pending"
        u = db.query(_U).filter(_U.username == "qa_customer_b").first()
        u.permissions = "pay_bill"
        db.commit()
        _grant_pending_permission_once(db)  # only once
        assert db.query(_U).filter(_U.username == "qa_customer_b").first().permissions == "pay_bill"


@pytest.fixture(autouse=True)
def _payment_rule_off_here(monkeypatch):
    """These tests are about something else (cash limit, queue order, folders); the no-advance rule has its own tests (test_no_advance_payments.py)."""
    from backend.app.routers import payments as _payments
    monkeypatch.setattr(_payments, "require_open_bill", lambda db, req: None)
