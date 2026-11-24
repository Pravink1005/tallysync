"""Settings > Where your data is saved (administrators only; fixed folders, never a path from the browser)."""

from __future__ import annotations

import os

from backend.app.routers import settings as settings_router
from src.app_paths import get_data_dir


def test_admin_sees_every_location_with_size(client, superadmin_headers):
    (get_data_dir() / "vouchers" / "QA").mkdir(parents=True, exist_ok=True)
    (get_data_dir() / "vouchers" / "QA" / "x.pdf").write_bytes(b"12345")
    res = client.get("/api/settings/storage", headers=superadmin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["root"] == str(get_data_dir())
    items = {i["key"]: i for i in body["items"]}
    assert list(items) == ["vouchers", "attachments", "excel", "database", "backups", "logs", "updates"]
    assert items["vouchers"]["path"] == str(get_data_dir() / "vouchers")
    assert items["vouchers"]["files"] >= 1 and items["vouchers"]["bytes"] >= 5


def test_users_cannot_see_or_open_locations(client, customer_a_headers):
    assert client.get("/api/settings/storage", headers=customer_a_headers).status_code == 403
    assert client.post("/api/settings/storage/open", json={"key": "logs"}, headers=customer_a_headers).status_code == 403


def test_open_only_known_folders(client, superadmin_headers, monkeypatch):
    opened = []
    monkeypatch.setattr(settings_router.sys, "platform", "win32")
    monkeypatch.setattr(settings_router.os, "startfile", lambda p: opened.append(p), raising=False)
    res = client.post("/api/settings/storage/open", json={"key": "logs"}, headers=superadmin_headers)
    assert res.status_code == 200 and opened == [str((get_data_dir() / "logs").resolve())]
    assert client.post("/api/settings/storage/open", json={"key": "root"}, headers=superadmin_headers).status_code == 200
    assert opened[-1] == str(get_data_dir().resolve())
    for bad in ("C:\\Windows", "../..", "system32"):
        assert client.post("/api/settings/storage/open", json={"key": bad}, headers=superadmin_headers).status_code == 404
    assert len(opened) == 2 and os.path.isdir(opened[0])


def test_voucher_folder_is_no_longer_opened_from_the_success_message(client, superadmin_headers):
    assert client.post("/api/vouchers/TF-00000000/open", headers=superadmin_headers).status_code in (404, 405)
