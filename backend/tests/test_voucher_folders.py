"""Voucher folders: <Company>/<YYYY-MM-DD>/<Type>_Vch-<No>/ with details PDF and attachments."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.app.models import Attachment, AppSetting, PendingEntry, VoucherRecord
from backend.app.routers import bills as bills_router
from backend.app.routers import payments as payments_router
from backend.app.services import attachments as att_svc
from backend.app.services import tally_gateway, voucher_folders
from src import tally_connection as tc
from src import tally_service

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
BILL = {"company": "QA_Company_A", "vendor": "Blue Star", "ref": "6489", "date": "2026-11-01",
        "amount": 15000, "item": "Course", "group": "Fixed Assets"}
PAY = {"company": "QA_Company_A", "vendor": "Blue Star", "ref": "6489", "payment_mode": "UPI",
       "payment_date": "2026-11-23", "amount": 15000, "bank_account": "Canara Bank", "instrument_ref": "512345678901"}


class FakeTally:
    def __init__(self):
        self.online = True
        self.vouchers = {}   # tag -> {"voucher_no", "type", "date"}
        self.next = {"Journal": 1, "Payment": 1}


@pytest.fixture
def env(monkeypatch, tmp_path, TestingSessionLocal):
    t = FakeTally()
    with TestingSessionLocal() as db:
        for model in (VoucherRecord, Attachment, PendingEntry, AppSetting):
            db.query(model).delete()
        db.commit()
    root = tmp_path / "vouchers"
    monkeypatch.setattr(voucher_folders, "vouchers_root", lambda: root.mkdir(exist_ok=True) or root)
    monkeypatch.setattr(att_svc, "attachments_root", lambda: (tmp_path / "att").mkdir(exist_ok=True) or tmp_path / "att")
    monkeypatch.setattr(tc, "_config_file", lambda: tmp_path / "tally_connection.json")
    monkeypatch.setattr(tc, "_state", {"host": "127.0.0.1", "port": 9000, "user_chosen": False, "exe": ""})
    monkeypatch.setattr(tc, "_loaded", True)
    reach = lambda: t.online  # noqa: E731
    for mod in (bills_router, payments_router, tally_gateway):
        monkeypatch.setattr(mod, "is_tally_reachable", reach)
    monkeypatch.setattr(bills_router, "find_existing_bill", lambda c, v, r: None)
    monkeypatch.setattr(tally_gateway, "find_existing_bill", lambda c, v, r: None)
    monkeypatch.setattr(tally_gateway, "clear_read_cache", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"cash": ["Cash"]})
    monkeypatch.setattr(tally_gateway, "fetch_vendor_statement", lambda c, v: {"transactions": []})

    def post(kind, kw):
        vtype = "Journal" if kind == "bill" else "Payment"
        t.vouchers[kw["narration_tag"]] = {"voucher_no": str(t.next[vtype]), "type": vtype,
                                           "date": (kw.get("date") or kw.get("payment_date")).replace("-", "")}
        t.next[vtype] += 1

    def fake_bill(**kw):
        post("bill", kw)
        return True, "posted"

    def fake_payment(**kw):
        post("payment", kw)
        return True, "Payment recorded", {"bill_amount_cleared": kw["amount"], "advance_amount": 0}

    monkeypatch.setattr(bills_router, "create_bill_transaction", fake_bill)
    monkeypatch.setattr(tally_gateway, "create_bill_transaction", fake_bill)
    monkeypatch.setattr(payments_router, "create_payment_transaction", fake_payment)
    monkeypatch.setattr(tally_gateway, "create_payment_transaction", fake_payment)

    def find(company, date, tag, host=None, port=None):
        if not t.online:
            raise ConnectionError("offline")
        return t.vouchers.get(tag)
    monkeypatch.setattr(tally_service, "find_voucher_by_tag", find)
    monkeypatch.setattr(tally_service, "voucher_with_tag_exists", lambda c, d, tag, host=None, port=None: find(c, d, tag) is not None)
    t.root = root
    return t


def folders(root):
    return sorted(p.relative_to(root).as_posix() for p in root.glob("*/*/*") if p.is_dir())


def test_bill_gets_journal_folder_with_pdf_and_invoice(client: TestClient, superadmin_headers, env):
    att = client.post("/api/attachments", data={"company": "QA_Company_A"}, files={"file": ("invoice.pdf", PDF)},
                      headers=superadmin_headers).json()
    res = client.post("/api/bills", json={**BILL, "attachment_ids": [att["id"]]}, headers=superadmin_headers).json()
    assert res["voucher_no"] == "1" and res["vch_type"] == "Journal" and res["tally_id"].startswith("TF-")
    assert folders(env.root) == ["QA_Company_A/2026-11-01/Journal_Vch-1"]
    folder = env.root / "QA_Company_A/2026-11-01/Journal_Vch-1"
    names = sorted(p.name for p in folder.iterdir())
    assert "bill_details.pdf" in names and "tallyflow.json" in names
    assert any(n.startswith("invoice_TF-ATT-") and n.endswith(".pdf") for n in names)
    assert (folder / "bill_details.pdf").read_bytes()[:4] == b"%PDF"
    meta = json.loads((folder / "tallyflow.json").read_text())
    assert meta["voucher_no"] == "1" and meta["details"]["vendor"] == "Blue Star"


def test_payment_gets_payment_folder_and_vch_no_in_response(client, superadmin_headers, env):
    res = client.post("/api/payments", json=PAY, headers=superadmin_headers).json()
    assert res["voucher_no"] == "1" and res["vch_type"] == "Payment"
    assert res["folder"].replace("\\", "/").endswith("QA_Company_A/2026-11-23/Payment_Vch-1")
    pdf = env.root / "QA_Company_A/2026-11-23/Payment_Vch-1/payment_details.pdf"
    assert pdf.exists() and pdf.read_bytes()[:4] == b"%PDF"


def test_unpaid_bills_show_tally_vch_no(client, superadmin_headers, env, monkeypatch):
    monkeypatch.setattr(bills_router, "fetch_unpaid_bills_or_last_known",
                        lambda comps: ([{"company": "QA_Company_A", "vendor": "Blue Star", "ref": "6489", "date": "20261101",
                                         "amount": 15000, "item": "Course", "voucher_no": "1"}], None))
    items = client.get("/api/bills/unpaid", params={"company": "QA_Company_A"}, headers=superadmin_headers).json()["items"]
    assert items[0]["voucher_no"] == "1"


def test_offline_entry_gets_pending_folder_renamed_when_posted(client, superadmin_headers, env):
    env.online = False
    body = client.post("/api/payments", json=PAY, headers=superadmin_headers).json()
    assert body["queued"]
    assert folders(env.root) == [f"QA_Company_A/2026-11-23/Pending_TF-{body['pending_id']}"]
    env.online = True
    assert client.post("/api/pending/post", json={}, headers=superadmin_headers).json()["posted"] == 1
    assert folders(env.root) == ["QA_Company_A/2026-11-23/Payment_Vch-1"]


def test_refresh_renames_when_tally_renumbers(client, superadmin_headers, env, monkeypatch):
    logged = []
    monkeypatch.setattr(voucher_folders, "log_activity", lambda **kw: logged.append(kw))
    tag = client.post("/api/payments", json=PAY, headers=superadmin_headers).json()["tally_id"]
    env.vouchers[tag]["voucher_no"] = "7"  # someone deleted / inserted vouchers in Tally
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    res = client.post("/api/vouchers/refresh", json={"company": "QA_Company_A"}, headers=superadmin_headers).json()
    assert len(res["changed"]) == 1
    assert folders(env.root) == ["QA_Company_A/2026-11-23/Payment_Vch-7"]
    assert logged[-1]["action"] == "VOUCHER_RENUMBERED"
    listed = client.get("/api/vouchers", params={"company": "QA_Company_A"}, headers=superadmin_headers).json()
    assert listed[0]["vch_no"] == "7"


def test_refresh_is_admin_only(client, customer_a_headers, env):
    assert client.post("/api/vouchers/refresh", json={"company": "QA_Company_A"}, headers=customer_a_headers).status_code == 403


def test_deleted_bill_folder_is_kept_and_marked(client, superadmin_headers, env, monkeypatch):
    client.post("/api/bills", json=BILL, headers=superadmin_headers)
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: {"ref": "6489"})
    monkeypatch.setattr(bills_router, "delete_bill_transaction", lambda **kw: (True, "deleted"))
    client.request("DELETE", "/api/bills/6489", json={"company": "QA_Company_A", "reason": "entered twice"},
                   headers=superadmin_headers)
    assert folders(env.root) == ["QA_Company_A/2026-11-01/Journal_Vch-1 (deleted)"]


def test_edited_bill_keeps_its_tag_and_folder_follows_new_number(client, superadmin_headers, env, monkeypatch):
    tag = client.post("/api/bills", json=BILL, headers=superadmin_headers).json()["tally_id"]
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: {"ref": "6489"})

    def fake_update(**kw):
        assert kw["narration_tag"] == tag  # the re-posted voucher carries the same tag
        env.vouchers[tag] = {"voucher_no": "2", "type": "Journal", "date": "20261101"}
        return True, "updated"
    monkeypatch.setattr(bills_router, "update_bill_transaction", fake_update)
    res = client.put("/api/bills/6489", json={**BILL, "amount": 16000}, headers=superadmin_headers).json()
    assert res["voucher_no"] == "2"
    assert folders(env.root) == ["QA_Company_A/2026-11-01/Journal_Vch-2"]


def test_vch_no_unknown_gives_unnumbered_folder(client, superadmin_headers, env, monkeypatch):
    monkeypatch.setattr(tally_service, "find_voucher_by_tag", lambda *a, **k: None)
    res = client.post("/api/bills", json=BILL, headers=superadmin_headers).json()
    assert res["voucher_no"] is None
    assert folders(env.root) == [f"QA_Company_A/2026-11-01/Unnumbered_{res['tally_id']}"]


def test_find_voucher_by_tag_reads_tally_xml(monkeypatch):
    reply = ("<ENVELOPE><BODY><DATA><COLLECTION>"
             "<VOUCHER VCHTYPE=\"Payment\"><DATE>20261123</DATE><VOUCHERTYPENAME>Payment</VOUCHERTYPENAME>"
             "<VOUCHERNUMBER>12</VOUCHERNUMBER><NARRATION>Payment to Blue Star [TF-ABCD1234]</NARRATION></VOUCHER>"
             "</COLLECTION></DATA></BODY></ENVELOPE>")
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: True)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda *a, **k: reply)
    assert tally_service.find_voucher_by_tag("PK", "2026-11-23", "TF-ABCD1234") == \
        {"voucher_no": "12", "type": "Payment", "date": "20261123"}
    assert tally_service.find_voucher_by_tag("PK", "2026-11-23", "TF-00000000") is None


@pytest.fixture(autouse=True)
def _payment_rule_off_here(monkeypatch):
    """These tests are about something else (cash limit, queue order, folders); the no-advance rule has its own tests (test_no_advance_payments.py)."""
    from backend.app.routers import payments as _payments
    monkeypatch.setattr(_payments, "require_open_bill", lambda db, req: None)
