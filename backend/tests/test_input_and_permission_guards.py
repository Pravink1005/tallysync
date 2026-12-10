"""A bill needs a real date, and creating a bank / ledger / group in Tally needs a permission."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.deps import require_any_permission
from backend.app.models import User
from backend.app.schemas import BillCreateRequest, BillEditRequest

BILL = {"company": "QA_Company_A", "vendor": "QA Supplier", "ref": "INV-DATE-1", "amount": 100.0}


@pytest.mark.parametrize("bad", ["hello", "31-13-2026", "2026-02-30", "", "2026-1-1x"])
def test_a_bill_with_a_date_that_does_not_exist_is_refused(client: TestClient, superadmin_headers: dict, bad: str):
    res = client.post("/api/bills", json={**BILL, "date": bad}, headers=superadmin_headers)
    assert res.status_code == 422


@pytest.mark.parametrize("good", ["2026-11-12", "20261112", "12-11-2026", "12/11/2026", "12-Nov-2026"])
def test_the_usual_ways_of_writing_a_date_still_work(good: str):
    assert BillCreateRequest(**BILL, date=good).date == good
    assert BillEditRequest(company="C", vendor="V", amount=1, date=good).date == good


@pytest.mark.parametrize("who, company", [("customer_a_headers", "QA_Company_A"), ("customer_b_headers", "QA_Company_B")])
def test_only_an_administrator_can_add_a_bank(client: TestClient, request, who: str, company: str):
    """Not even someone who may pay bills (qa_customer_b): the same rule as Receipt and Bank reconciliation."""
    res = client.post("/api/masters/banks", json={"company": company, "bank_name": "QA Bank"},
                      headers=request.getfixturevalue(who))
    assert res.status_code == 403
    assert "administrator" in res.json()["detail"]


@pytest.mark.parametrize("have, allowed", [("pay_bill", True), ("unpaid_bills", True), ("add_bill", False), ("", False), ("ALL", True)])
def test_either_of_two_permissions_is_enough(have: str, allowed: bool):
    check = require_any_permission("pay_bill", "unpaid_bills")
    user = User(username="qa", role="customer", permissions=have, password_hash="x")
    if allowed:
        assert check(user) is user
    else:
        with pytest.raises(HTTPException) as e:
            check(user)
        assert e.value.status_code == 403
