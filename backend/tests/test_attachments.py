"""Bill images / PDFs and payment proofs."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from backend.app.models import Attachment, PendingEntry
from backend.app.routers import bills as bills_router
from backend.app.routers import payments as payments_router
from backend.app.services import attachments as svc
from backend.app.services import tally_gateway
from src import tally_connection as tc

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
BILL = {"company": "QA_Company_A", "vendor": "Ravi Traders", "ref": "INV-9", "date": "2026-11-21",
        "amount": 1000, "item": "Office chairs", "group": "Fixed Assets"}


def png_bytes(size=(40, 30)) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def env(monkeypatch, tmp_path, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(Attachment).delete()
        db.query(PendingEntry).delete()
        db.commit()
    monkeypatch.setattr(svc, "attachments_root", lambda: (tmp_path / "att").mkdir(exist_ok=True) or tmp_path / "att")
    monkeypatch.setattr(tc, "_config_file", lambda: tmp_path / "tally_connection.json")
    monkeypatch.setattr(tc, "_state", {"host": "127.0.0.1", "port": 9000, "user_chosen": False, "exe": ""})
    monkeypatch.setattr(tc, "_loaded", True)
    state = {"online": True, "bills": []}
    monkeypatch.setattr(bills_router, "is_tally_reachable", lambda: state["online"])
    monkeypatch.setattr(payments_router, "is_tally_reachable", lambda: state["online"])
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: state["online"])
    monkeypatch.setattr(bills_router, "find_existing_bill", lambda c, v, r: None)
    monkeypatch.setattr(tally_gateway, "find_existing_bill", lambda c, v, r: None)
    monkeypatch.setattr(tally_gateway, "clear_read_cache", lambda: None)

    def fake_bill(**kw):
        state["bills"].append(kw)
        return True, "posted"
    monkeypatch.setattr(bills_router, "create_bill_transaction", fake_bill)
    monkeypatch.setattr(tally_gateway, "create_bill_transaction", fake_bill)
    monkeypatch.setattr(bills_router, "delete_bill_transaction", lambda **kw: (True, "deleted"))
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: {"ref": "INV-9"})
    state["root"] = tmp_path / "att"
    return state


def upload(client, headers, data=PDF, name="invoice.pdf", company="QA_Company_A"):
    return client.post("/api/attachments", data={"company": company}, files={"file": (name, data)}, headers=headers)


def test_pdf_upload_then_bill_links_it(client, customer_a_headers, env):
    res = upload(client, customer_a_headers)
    assert res.status_code == 201
    att = res.json()
    assert att["id"].startswith("TF-ATT-") and att["status"] == "unlinked" and att["mime"] == "application/pdf"

    res = client.post("/api/bills", json={**BILL, "attachment_ids": [att["id"]]}, headers=customer_a_headers)
    assert res.status_code == 201
    assert env["bills"][0]["extra_narration"] == f"[Doc: {att['id']}]"  # reference in the Tally narration

    files = client.get("/api/attachments", params={"company": "QA_Company_A", "ref": "INV-9"}, headers=customer_a_headers).json()
    assert [f["id"] for f in files] == [att["id"]] and files[0]["status"] == "active" and files[0]["kind"] == "bill"
    stored = list(env["root"].rglob("*.pdf"))
    assert len(stored) == 1 and stored[0].name.startswith(f"BILL_INV-9_{att['id']}")
    assert stored[0].parent.parent.parent.name == "QA_Company_A"  # company / year / month


def test_rejects_fake_and_oversized_files(client, customer_a_headers, env):
    assert upload(client, customer_a_headers, data=b"MZ\x90\x00 this is an exe", name="bill.pdf").status_code == 415
    assert upload(client, customer_a_headers, data=b"%PDF-" + b"0" * (10 * 1024 * 1024)).status_code == 413
    assert upload(client, customer_a_headers, data=b"", name="x.pdf").status_code == 422


def test_png_kept_and_large_photo_shrunk(client, customer_a_headers, env, monkeypatch):
    small = upload(client, customer_a_headers, data=png_bytes(), name="photo.png").json()
    assert small["mime"] == "image/png"
    monkeypatch.setattr(svc, "SHRINK_ABOVE_BYTES", 10)  # treat everything as "large"
    big = upload(client, customer_a_headers, data=png_bytes((3000, 2000)), name="phone.png").json()
    assert big["size"] < len(png_bytes((3000, 2000)))


def test_cannot_use_another_users_upload_or_company(client, customer_a_headers, superadmin_headers, env):
    other = upload(client, superadmin_headers).json()  # uploaded by someone else
    res = client.post("/api/bills", json={**BILL, "attachment_ids": [other["id"]]}, headers=customer_a_headers)
    assert res.status_code == 422 and env["bills"] == []
    assert upload(client, customer_a_headers, company="QA_Company_B").status_code == 403


def test_view_needs_company_access_and_is_audited(client, customer_a_headers, customer_b_headers, env, monkeypatch):
    logged = []
    monkeypatch.setattr(svc, "log_activity", lambda **kw: logged.append(kw))
    att = upload(client, customer_a_headers).json()
    client.post("/api/bills", json={**BILL, "attachment_ids": [att["id"]]}, headers=customer_a_headers)
    res = client.get(f"/api/attachments/{att['id']}/file", headers=customer_a_headers)
    assert res.status_code == 200 and res.content == PDF and res.headers["content-type"] == "application/pdf"
    assert client.get(f"/api/attachments/{att['id']}/file", headers=customer_b_headers).status_code == 403
    assert [l["action"] for l in logged] == ["ATTACHMENT_ADDED", "ATTACHMENT_VIEWED"]
    assert att["sha256"][:12] in logged[0]["diff_summary"]


def test_replace_keeps_old_version(client, customer_a_headers, env):
    first = upload(client, customer_a_headers).json()
    client.post("/api/bills", json={**BILL, "attachment_ids": [first["id"]]}, headers=customer_a_headers)
    second = upload(client, customer_a_headers, data=png_bytes(), name="better.png").json()
    res = client.post(f"/api/attachments/{first['id']}/replace", json={"new_id": second["id"]}, headers=customer_a_headers)
    assert res.status_code == 200 and res.json()["replaces"] == first["id"]
    now = client.get("/api/attachments", params={"company": "QA_Company_A", "ref": "INV-9"}, headers=customer_a_headers).json()
    assert [f["id"] for f in now] == [second["id"]]
    old = client.get("/api/attachments", params={"company": "QA_Company_A", "ref": "INV-9", "include_old": True},
                     headers=customer_a_headers).json()
    assert {f["id"]: f["status"] for f in old} == {first["id"]: "replaced", second["id"]: "active"}
    assert len(list(env["root"].rglob("*.*"))) == 2  # nothing deleted


def test_deleting_bill_keeps_files_marked(client, customer_a_headers, env, TestingSessionLocal):
    att = upload(client, customer_a_headers).json()
    client.post("/api/bills", json={**BILL, "attachment_ids": [att["id"]]}, headers=customer_a_headers)
    res = client.request("DELETE", "/api/bills/INV-9", json={"company": "QA_Company_A", "reason": "entered twice"},
                         headers=customer_a_headers)
    assert res.status_code == 200
    with TestingSessionLocal() as db:
        assert db.get(Attachment, att["id"]).status == "bill_deleted"
    assert list(env["root"].rglob("*.pdf"))


def test_offline_bill_keeps_attachment_and_posts_reference_later(client, customer_a_headers, superadmin_headers, env):
    env["online"] = False
    att = upload(client, customer_a_headers).json()
    res = client.post("/api/bills", json={**BILL, "attachment_ids": [att["id"]]}, headers=customer_a_headers)
    assert res.json()["queued"]
    files = client.get("/api/attachments", params={"company": "QA_Company_A", "ref": "INV-9"}, headers=customer_a_headers).json()
    assert files[0]["status"] == "active"
    env["online"] = True
    monkey_tag = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert monkey_tag["posted"] == 1
    assert env["bills"][0]["extra_narration"] == f"[Doc: {att['id']}]"


def test_add_more_files_to_existing_bill(client, customer_a_headers, env):
    att = upload(client, customer_a_headers).json()
    res = client.post("/api/attachments/link", json={"company": "QA_Company_A", "kind": "bill", "ref": "INV-5",
                                                     "vendor": "Ravi Traders", "ids": [att["id"]]}, headers=customer_a_headers)
    assert res.status_code == 200 and res.json()[0]["ref"] == "INV-5"
