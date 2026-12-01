"""No advance payments to suppliers: a payment is made against an unpaid bill, and never for more than is due on it."""

from __future__ import annotations

import json

import pytest

from backend.app.models import PendingEntry
from backend.app.routers import payments as payments_router
from backend.app.services import tally_gateway
from backend.tests.test_voucher_folders import BILL, PAY, env  # noqa: F401  (fixture)

UNPAID = [{"company": "QA_Company_A", "vendor": "Blue Star", "ref": "6489", "amount": 15000.0, "original_amount": 15000.0},
          {"company": "QA_Company_A", "vendor": "Blue Star", "ref": "6490", "amount": 4000.0, "original_amount": 9000.0}]


@pytest.fixture
def tally(env, monkeypatch):  # noqa: F811
    state = {"bills": list(UNPAID)}
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda cos: (state["bills"], None))
    return env


def pay(client, headers, **kw):
    return client.post("/api/payments", json={**PAY, **kw}, headers=headers)


def test_a_payment_with_no_bill_is_refused(client, tally, superadmin_headers):
    for ref in ("On Account", "", "  "):
        r = pay(client, superadmin_headers, ref=ref)
        assert r.status_code == 422 and "Advance payments are not allowed" in r.json()["detail"], r.text


def test_a_bill_that_is_not_unpaid_is_refused(client, tally, superadmin_headers):
    r = pay(client, superadmin_headers, ref="NO-SUCH-BILL")
    assert r.status_code == 422 and "not an unpaid bill" in r.json()["detail"]
    r = pay(client, superadmin_headers, ref="6489", vendor="Someone Else")                # same number, another supplier
    assert r.status_code == 422


def test_more_than_is_due_is_refused_and_exactly_due_is_allowed(client, tally, superadmin_headers):
    r = pay(client, superadmin_headers, ref="6490", amount=4000.01)
    assert r.status_code == 422 and "only Rs. 4,000.00 to pay" in r.json()["detail"]
    ok = pay(client, superadmin_headers, ref="6490", amount=4000)
    assert ok.status_code == 201, ok.text
    assert pay(client, superadmin_headers, ref="6489", amount=15000).status_code == 201     # the whole bill


def test_the_bill_number_may_be_typed_loosely(client, tally, superadmin_headers):
    assert pay(client, superadmin_headers, ref=" #6489 ", amount=100).status_code == 201


def test_a_bill_saved_offline_can_be_paid_up_to_what_is_payable_after_tds(client, tally, superadmin_headers, TestingSessionLocal):
    tally.online = False
    with TestingSessionLocal() as db:
        db.query(PendingEntry).delete()
        db.add(PendingEntry(id="TF-NOADV001", kind="bill", company="QA_Company_A", status="waiting",
                            payload=json.dumps({"vendor": "Blue Star", "ref": "W-1", "date": "2026-11-01", "amount": 10000,
                                                "tds_posting": {"tds_amount": 200}}),
                            tally_host="127.0.0.1", tally_port=9000, created_by="superadmin", created_role="admin"))
        db.commit()
    assert pay(client, superadmin_headers, ref="W-1", amount=9800.01).status_code == 422
    r = pay(client, superadmin_headers, ref="W-1", amount=9800)
    assert r.status_code == 201 and r.json()["queued"]


def test_offline_with_no_copy_of_the_bills_does_not_block(client, tally, superadmin_headers, monkeypatch):
    tally.online = False
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda cos: ([], None))
    r = pay(client, superadmin_headers, ref="6489", amount=100)
    assert r.status_code == 201 and r.json()["queued"]            # nothing can be checked, so it is saved and checked when posted


def test_editing_a_waiting_payment_cannot_go_above_the_bill(client, tally, superadmin_headers):
    tally.online = False
    q = pay(client, superadmin_headers, ref="6490", amount=1000).json()
    assert q["queued"]
    r = client.put(f"/api/pending/{q['pending_id']}", json={**PAY, "ref": "6490", "amount": 4500}, headers=superadmin_headers)
    assert r.status_code == 422 and "only Rs. 4,000.00" in r.json()["detail"]
    assert client.put(f"/api/pending/{q['pending_id']}", json={**PAY, "ref": "6490", "amount": 3000}, headers=superadmin_headers).status_code == 200
