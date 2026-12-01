"""Launch Tally button and the company list refresh."""

from __future__ import annotations

from pathlib import Path

from backend.app.services import tally_gateway
from src import tally_connection, tally_service


def test_launch_starts_tally_only_when_it_is_safe(client, superadmin_headers, monkeypatch):
    started = []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None: False)
    monkeypatch.setattr(tally_connection, "tally_to_launch", lambda: (Path("C:/Tally/tally.exe"), ""))
    monkeypatch.setattr(tally_service, "ensure_tally_running", lambda **kw: started.append(kw) or True)
    r = client.post("/api/tally/launch", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["started"] is True and body["online"] is False and "Starting Tally Prime" in body["message"]
    import time
    for _ in range(50):
        if started:
            break
        time.sleep(0.02)
    assert started and started[0]["timeout"] == 90


def test_launch_says_why_it_will_not_start_tally(client, superadmin_headers, monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None: False)
    monkeypatch.setattr(tally_connection, "tally_to_launch", lambda: (None, "2 Tally Prime installations were found, so TallyFlow will not guess."))
    monkeypatch.setattr(tally_service, "ensure_tally_running", lambda **kw: (_ for _ in ()).throw(AssertionError("must not start")))
    r = client.post("/api/tally/launch", headers=superadmin_headers)
    assert r.status_code == 409 and "will not guess" in r.json()["detail"]


def test_launch_does_nothing_when_tally_is_already_running(client, superadmin_headers, monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None: True)
    monkeypatch.setattr(tally_service, "ensure_tally_running", lambda **kw: (_ for _ in ()).throw(AssertionError("must not start")))
    body = client.post("/api/tally/launch", headers=superadmin_headers).json()
    assert body == {"started": False, "online": True, "message": "Tally Prime is already running."}


def test_launch_needs_a_signed_in_user(client):
    assert client.post("/api/tally/launch").status_code in (401, 403)


def test_company_list_refresh_asks_tally_again(client, superadmin_headers, monkeypatch):
    calls = []
    monkeypatch.setattr(tally_gateway, "clear_read_cache", lambda: calls.append("cleared"))
    import backend.app.routers.companies as companies
    monkeypatch.setattr(companies, "clear_read_cache", lambda: calls.append("cleared"))
    monkeypatch.setattr(companies, "fetch_open_companies_or_last_known", lambda: (["QA Co"], None))
    assert client.get("/api/companies", headers=superadmin_headers).json()["companies"] == ["QA Co"] and calls == []
    assert client.get("/api/companies?refresh=true", headers=superadmin_headers).json()["companies"] == ["QA Co"] and calls == ["cleared"]


def test_the_open_company_list_is_kept_only_a_few_seconds():
    import inspect
    assert "ttl=3.0" in inspect.getsource(tally_gateway.fetch_open_companies)
