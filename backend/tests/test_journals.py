"""Tests for Journal (F7) API routes and service rules (mocked Tally gateway)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException, status

from backend.app.models import Attachment, JournalEntry, User
from backend.app.services import journals, tally_gateway
from src import tally_service

CO = "QA_Company_A"


@pytest.fixture
def fake_tally(monkeypatch):
    state = {
        "online": True,
        "books_from": "2026-04-01",
        "masters": {
            "all_ledgers": [
                "Depreciation",
                "Furniture & Fixtures",
                "Salaries",
                "Salary Payable",
                "Audit Fees",
                "Audit Fee Payable",
                "HDFC Bank",
                "Cash",
                "Supplier A",
                "Customer A",
            ],
            "ledger_details": {
                "Depreciation": {"parent": "Indirect Expenses"},
                "Furniture & Fixtures": {"parent": "Fixed Assets"},
                "Salaries": {"parent": "Indirect Expenses"},
                "Salary Payable": {"parent": "Current Liabilities"},
                "Audit Fees": {"parent": "Indirect Expenses"},
                "Audit Fee Payable": {"parent": "Current Liabilities"},
                "HDFC Bank": {"parent": "Bank Accounts"},
                "Cash": {"parent": "Cash-in-Hand"},
                "Supplier A": {"parent": "Sundry Creditors"},
                "Customer A": {"parent": "Sundry Debtors"},
            },
            "entry_groups": ["Indirect Expenses", "Fixed Assets", "Current Liabilities"],
            "groups": [
                "Indirect Expenses",
                "Fixed Assets",
                "Current Liabilities",
                "Bank Accounts",
                "Cash-in-Hand",
                "Sundry Creditors",
                "Sundry Debtors",
            ],
        },
        "calls": [],
        "cache_cleared": [],
        "logs": [],
        "next_id": 1000,
    }

    def ensure_online():
        if not state["online"]:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Tally Prime is offline.")

    def fetch_masters(company: str, *_a, **_kw):
        return dict(state["masters"])

    def fetch_books_from(company: str, *_a, **_kw):
        return state["books_from"]

    def execute_write(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    def create_group(company: str, name: str, parent: str, *_a, **_kw):
        state["calls"].append(("group", company, name, parent))
        state["masters"]["groups"].append(name)
        state["masters"]["entry_groups"].append(name)
        return {"success": True}

    def create_ledger(company: str, name: str, group: str, *_a, **_kw):
        state["calls"].append(("ledger", company, name, group))
        state["masters"]["all_ledgers"].append(name)
        state["masters"]["ledger_details"][name] = {"parent": group}
        return {"success": True}

    def create_journal(company: str, date_str: str, dr, cr, reference="", narration="", **_kw):
        state["next_id"] += 1
        mid = str(state["next_id"])
        state["calls"].append(("journal", company, date_str, dr, cr, reference, narration, mid))
        return {"success": True, "master_id": mid, "created": 1, "errors": 0, "total": float(sum(a for _, a in dr))}

    def delete_voucher(company: str, date_str: str, vch_type: str, vch_no: str = "", master_id: str = "", **_kw):
        state["calls"].append(("delete", company, vch_type, master_id))
        return {"success": True}

    monkeypatch.setattr(tally_gateway, "ensure_tally_online", ensure_online)
    monkeypatch.setattr(tally_gateway, "fetch_masters", fetch_masters)
    monkeypatch.setattr(tally_gateway, "fetch_books_from", fetch_books_from)
    monkeypatch.setattr(tally_gateway, "execute_tally_write", execute_write)
    monkeypatch.setattr(tally_gateway, "forget_company_reads", lambda c: state["cache_cleared"].append(("company", c)))
    monkeypatch.setattr(tally_gateway, "clear_read_cache", lambda: state["cache_cleared"].append(("all", "")))
    monkeypatch.setattr(tally_service, "create_master_if_new", create_group)
    monkeypatch.setattr(tally_service, "ensure_master_ledger", create_ledger)
    monkeypatch.setattr(tally_service, "create_journal_voucher", create_journal)
    monkeypatch.setattr(tally_service, "delete_single_voucher", delete_voucher)
    monkeypatch.setattr(
        journals,
        "log_activity",
        lambda **kwargs: state["logs"].append(kwargs),
    )
    return state


def _payload(**overrides):
    base = {
        "company": CO,
        "date": "2026-11-25",
        "reference": "JV-DEP-01",
        "narration": "Monthly depreciation on furniture",
        "lines": [
            {"side": "Dr", "ledger": "Depreciation", "amount": 15000.0},
            {"side": "Cr", "ledger": "Furniture & Fixtures", "amount": 15000.0},
        ],
        "attachment_ids": [],
    }
    base.update(overrides)
    return base


def test_journal_requires_auth_and_permission_and_company_scope(
    client, superadmin_headers, customer_a_headers, TestingSessionLocal, fake_tally
):
    assert client.get(f"/api/journals?company={CO}").status_code == 401
    assert client.post("/api/journals", json=_payload()).status_code == 401

    # Customer A initially has only unpaid_bills, add_bill -> 403
    assert client.get(f"/api/journals?company={CO}", headers=customer_a_headers).status_code == 403
    assert client.post("/api/journals", json=_payload(), headers=customer_a_headers).status_code == 403

    # Grant 'journal' to Customer A temporarily -> QA_Company_A allowed, QA_Company_B still 403
    db = TestingSessionLocal()
    try:
        user_a = db.query(User).filter(User.username == "qa_customer_a").first()
        orig_perms = user_a.permissions
        user_a.permissions = f"{orig_perms},journal"
        db.commit()
    finally:
        db.close()

    try:
        assert client.get(f"/api/journals?company={CO}", headers=customer_a_headers).status_code == 200
        assert client.get("/api/journals?company=QA_Company_B", headers=customer_a_headers).status_code == 403
        r = client.post("/api/journals", json=_payload(company="QA_Company_B"), headers=customer_a_headers)
        assert r.status_code == 403
    finally:
        db = TestingSessionLocal()
        try:
            user_a = db.query(User).filter(User.username == "qa_customer_a").first()
            user_a.permissions = orig_perms
            db.commit()
        finally:
            db.close()


def test_create_list_and_undo_journal_with_cache_and_audit(client, superadmin_headers, fake_tally, TestingSessionLocal):
    res = client.post("/api/journals", json=_payload(), headers=superadmin_headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["master_id"] == "1001"
    assert body["total"] == 15000.0
    assert body["undone"] is False
    assert ("company", CO) in fake_tally["cache_cleared"]
    assert ("all", "") in fake_tally["cache_cleared"]
    assert any(l["action"] == "JOURNAL_CREATED" for l in fake_tally["logs"])

    listed = client.get(f"/api/journals?company={CO}", headers=superadmin_headers)
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) >= 1 and items[0]["id"] == body["id"]

    fake_tally["cache_cleared"].clear()
    deleted = client.request(
        "DELETE",
        f"/api/journals/{body['id']}",
        json={"company": CO, "reason": "Wrong month posted"},
        headers=superadmin_headers,
    )
    assert deleted.status_code == 200, deleted.text
    assert any(c[0] == "delete" and c[3] == "1001" for c in fake_tally["calls"])
    assert any(l["action"] == "JOURNAL_DELETED" for l in fake_tally["logs"])
    assert ("company", CO) in fake_tally["cache_cleared"]

    # Double undo rejected cleanly
    again = client.request(
        "DELETE",
        f"/api/journals/{body['id']}",
        json={"company": CO, "reason": "Again"},
        headers=superadmin_headers,
    )
    assert again.status_code in (400, 409)

    listed_after = client.get(f"/api/journals?company={CO}", headers=superadmin_headers).json()["items"]
    target = next(i for i in listed_after if i["id"] == body["id"])
    assert target["undone"] is True
    assert target["undo_reason"] == "Wrong month posted"


def test_compound_paise_exact_balance_accepted_and_one_paise_diff_rejected(client, superadmin_headers, fake_tally):
    ok = _payload(
        lines=[
            {"side": "Dr", "ledger": "Salaries", "amount": 1000.33},
            {"side": "Dr", "ledger": "Audit Fees", "amount": 499.67},
            {"side": "Cr", "ledger": "Salary Payable", "amount": 1500.0},
        ]
    )
    assert client.post("/api/journals", json=ok, headers=superadmin_headers).status_code == 201

    bad = _payload(
        lines=[
            {"side": "Dr", "ledger": "Salaries", "amount": 1500.01},
            {"side": "Cr", "ledger": "Salary Payable", "amount": 1500.00},
        ]
    )
    fake_tally["calls"].clear()
    res = client.post("/api/journals", json=bad, headers=superadmin_headers)
    assert res.status_code == 422
    assert fake_tally["calls"] == []


@pytest.mark.parametrize(
    "bad_ledger,msg_fragment",
    [
        ("HDFC Bank", "Payment / Receipt / Bank Reconciliation"),
        ("Cash", "Payment / Receipt / Bank Reconciliation"),
        ("Supplier A", "Payment / Receipt / Bank Reconciliation"),
        ("Customer A", "Payment / Receipt / Bank Reconciliation"),
    ],
)
def test_blocks_bank_cash_supplier_and_customer_ledgers(client, superadmin_headers, fake_tally, bad_ledger, msg_fragment):
    payload = _payload(
        lines=[
            {"side": "Dr", "ledger": "Depreciation", "amount": 500},
            {"side": "Cr", "ledger": bad_ledger, "amount": 500},
        ]
    )
    fake_tally["calls"].clear()
    res = client.post("/api/journals", json=payload, headers=superadmin_headers)
    assert res.status_code == 422, res.text
    assert fake_tally["calls"] == []


def test_blocks_same_ledger_on_dr_and_cr_and_before_books_from(client, superadmin_headers, fake_tally):
    same = _payload(
        lines=[
            {"side": "Dr", "ledger": "Salaries", "amount": 250},
            {"side": "Cr", "ledger": "salaries", "amount": 250},
        ]
    )
    assert client.post("/api/journals", json=same, headers=superadmin_headers).status_code == 422

    early = _payload(date="2026-03-31")
    r_early = client.post("/api/journals", json=early, headers=superadmin_headers)
    assert r_early.status_code == 422
    assert "books begin" in r_early.text.lower() or "2026" in r_early.text
    assert fake_tally["calls"] == []


def test_creates_custom_group_and_new_ledger_in_order_and_blocks_blocked_group(client, superadmin_headers, fake_tally):
    blocked_grp = _payload(
        lines=[
            {"side": "Dr", "ledger": "New Expense", "amount": 100, "new_group": "Bank Accounts"},
            {"side": "Cr", "ledger": "Salary Payable", "amount": 100},
        ]
    )
    assert client.post("/api/journals", json=blocked_grp, headers=superadmin_headers).status_code == 422
    assert fake_tally["calls"] == []

    custom = _payload(
        lines=[
            {
                "side": "Dr",
                "ledger": "Site Tea Expense",
                "amount": 350,
                "new_group": "Site Running Expenses",
                "new_group_parent": "Indirect Expenses",
            },
            {"side": "Cr", "ledger": "Salary Payable", "amount": 350},
        ]
    )
    res = client.post("/api/journals", json=custom, headers=superadmin_headers)
    assert res.status_code == 201, res.text
    kinds = [c[0] for c in fake_tally["calls"]]
    assert kinds == ["group", "ledger", "journal"]


def test_attachment_linked_on_post_and_marked_deleted_on_undo(
    client, superadmin_headers, fake_tally, TestingSessionLocal, tmp_path, monkeypatch
):
    monkeypatch.setenv("TALLYFLOW_ATTACHMENTS_DIR", str(tmp_path))
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    up = client.post(
        "/api/attachments",
        data={"company": CO},
        files={"file": ("working.png", png_bytes, "image/png")},
        headers=superadmin_headers,
    )
    assert up.status_code == 201, up.text
    att_id = up.json()["id"]

    res = client.post("/api/journals", json=_payload(attachment_ids=[att_id]), headers=superadmin_headers)
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["attachments"] == [att_id]

    db = TestingSessionLocal()
    try:
        att = db.get(Attachment, att_id)
        assert att.status == "active"
        assert att.kind == "journal"
        assert att.ref == f"JRN-{created['master_id']}"
    finally:
        db.close()

    client.request(
        "DELETE",
        f"/api/journals/{created['id']}",
        json={"company": CO, "reason": "Cleanup"},
        headers=superadmin_headers,
    )

    db = TestingSessionLocal()
    try:
        att = db.get(Attachment, att_id)
        assert att.status == "bill_deleted"
    finally:
        db.close()


def test_offline_blocks_post_without_saving_journal(client, superadmin_headers, fake_tally, TestingSessionLocal):
    fake_tally["online"] = False
    before = TestingSessionLocal().query(JournalEntry).count()
    res = client.post("/api/journals", json=_payload(), headers=superadmin_headers)
    assert res.status_code == 503
    after = TestingSessionLocal().query(JournalEntry).count()
    assert after == before


def test_blocks_cash_ledgers_key_and_conflicting_same_side_new_groups(client, superadmin_headers, fake_tally):
    fake_tally["masters"]["all_ledgers"].append("Petty Cash Box")
    fake_tally["masters"]["cash_ledgers"] = ["Petty Cash Box"]
    res_cash = client.post(
        "/api/journals",
        json=_payload(
            lines=[
                {"side": "Dr", "ledger": "Depreciation", "amount": 200},
                {"side": "Cr", "ledger": "Petty Cash Box", "amount": 200},
            ]
        ),
        headers=superadmin_headers,
    )
    assert res_cash.status_code == 422

    res_conflict = client.post(
        "/api/journals",
        json=_payload(
            lines=[
                {"side": "Dr", "ledger": "Shared New Exp", "amount": 100, "new_group": "Indirect Expenses"},
                {"side": "Dr", "ledger": "shared new exp", "amount": 50, "new_group": "Direct Expenses"},
                {"side": "Cr", "ledger": "Salary Payable", "amount": 150},
            ]
        ),
        headers=superadmin_headers,
    )
    assert res_conflict.status_code == 422
    assert "Conflicting Tally Groups" in res_conflict.text

    res_reuse = client.post(
        "/api/journals",
        json=_payload(
            lines=[
                {"side": "Dr", "ledger": "Shared New Exp", "amount": 100, "new_group": "Indirect Expenses"},
                {"side": "Dr", "ledger": "shared new exp", "amount": 50},
                {"side": "Cr", "ledger": "Salary Payable", "amount": 150},
            ]
        ),
        headers=superadmin_headers,
    )
    assert res_reuse.status_code == 201, res_reuse.text


def test_non_creator_clerk_cannot_undo_admin_journal(client, superadmin_headers, customer_a_headers, TestingSessionLocal, fake_tally):
    created = client.post("/api/journals", json=_payload(), headers=superadmin_headers).json()
    db = TestingSessionLocal()
    try:
        user_a = db.query(User).filter(User.username == "qa_customer_a").first()
        orig = user_a.permissions
        user_a.permissions = f"{orig},journal"
        db.commit()
    finally:
        db.close()

    try:
        denied = client.request(
            "DELETE",
            f"/api/journals/{created['id']}",
            json={"company": CO, "reason": "Unauthorized undo"},
            headers=customer_a_headers,
        )
        assert denied.status_code == 403
    finally:
        db = TestingSessionLocal()
        try:
            user_a = db.query(User).filter(User.username == "qa_customer_a").first()
            user_a.permissions = orig
            db.commit()
        finally:
            db.close()
