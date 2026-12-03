"""Choosing between several Tally Prime instances (ports) on one PC."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src import tally_connection as tc
from src import tally_service


@pytest.fixture(autouse=True)
def fresh_connection(monkeypatch, tmp_path):
    """Each test starts with no remembered Tally (port 9000 default)."""
    monkeypatch.setattr(tc, "_config_file", lambda: tmp_path / "tally_connection.json")
    monkeypatch.setattr(tc, "_state", {"host": "127.0.0.1", "port": 9000, "user_chosen": False})
    monkeypatch.setattr(tc, "_loaded", True)
    yield


def _found(*ports):
    return {"instances": [{"port": p, "pid": 1000 + p, "exe": r"C:\TallyPrime\tally.exe", "companies": [f"Co{p}"]}
                          for p in ports], "blocked": []}


def test_one_tally_on_other_port_is_used_automatically():
    result = tc.auto_select(_found(9001))
    assert (result["host"], result["port"]) == ("localhost", 9001)          # this PC's Tally, reached on IPv4 or IPv6
    assert result["needs_choice"] is False
    assert tc.is_user_chosen() is False


def test_two_tallys_without_a_choice_asks_user():
    result = tc.auto_select(_found(9000, 9001))
    assert result["needs_choice"] is True
    assert result["port"] == 9000  # unchanged until the user picks


def test_remembered_choice_is_kept_when_running():
    tc.set_active("127.0.0.1", 9001, user_chosen=True)
    result = tc.auto_select(_found(9000, 9001))
    assert result["needs_choice"] is False
    assert result["port"] == 9001


def test_asks_again_when_remembered_tally_is_not_running():
    tc.set_active("127.0.0.1", 9005, user_chosen=True)
    assert tc.auto_select(_found(9000, 9001))["needs_choice"] is True


def test_remote_tally_is_never_overridden():
    tc.set_active("192.168.1.50", 9000, user_chosen=True)
    result = tc.auto_select(_found(9001))
    assert (result["host"], result["port"]) == ("192.168.1.50", 9000)
    assert result["needs_choice"] is False


def test_choice_is_saved_to_disk(tmp_path):
    tc.set_active("127.0.0.1", 9002, user_chosen=True)
    assert '"port": 9002' in (tmp_path / "tally_connection.json").read_text(encoding="utf-8")


def test_tally_calls_without_port_use_active_connection(monkeypatch):
    tc.set_active("127.0.0.1", 9003, user_chosen=True)
    seen = {}

    def fake_create_connection(address, timeout=None):
        seen["address"] = address
        raise OSError("closed")

    monkeypatch.setattr(tally_service.socket, "create_connection", fake_create_connection)
    assert tally_service.check_tally_online() is False
    assert seen["address"] == ("localhost", 9003)


def test_api_lists_instances_and_switches(client: TestClient, superadmin_headers: dict, monkeypatch):
    monkeypatch.setattr(tc, "discover_local_instances", lambda: _found(9000, 9001))
    monkeypatch.setattr(tc, "_port_open", lambda host, port, timeout=0.5: port in (9000, 9001))

    res = client.get("/api/tally/connection", headers=superadmin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["needs_choice"] is True
    assert [i["port"] for i in body["instances"]] == [9000, 9001]

    res = client.put("/api/tally/connection", json={"host": "127.0.0.1", "port": 9001}, headers=superadmin_headers)
    assert res.status_code == 200
    assert res.json()["port"] == 9001
    assert res.json()["needs_choice"] is False

    health = client.get("/api/health").json()
    assert health["tally_port"] == 9001


def test_api_refuses_port_with_no_tally(client: TestClient, superadmin_headers: dict, monkeypatch):
    monkeypatch.setattr(tc, "_port_open", lambda host, port, timeout=0.5: False)
    res = client.put("/api/tally/connection", json={"host": "127.0.0.1", "port": 9009}, headers=superadmin_headers)
    assert res.status_code == 400
    assert tc.get_active() == ("localhost", 9000)


def test_api_requires_login(client: TestClient):
    assert client.get("/api/tally/connection").status_code == 401


# --- Starting Tally when the chosen one is closed --------------------------

def test_open_companies_is_empty_when_tally_offline(monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: False)
    assert tally_service.get_open_companies() == []  # never a fake "Demo"


def test_open_companies_is_empty_on_bad_reply(monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: True)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda *a, **k: "<RESPONSE>not a company list")
    assert tally_service.get_open_companies() == []


def _installs(monkeypatch, *paths):
    from src import tally_sync
    monkeypatch.setattr(tally_sync, "find_tally_installs", lambda: [tc.Path(p) for p in paths])


def test_launch_uses_remembered_install(monkeypatch, tmp_path):
    exe = tmp_path / "TallyPrime2" / "tally.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    monkeypatch.setattr(tc, "_tally_processes", lambda: [])
    _installs(monkeypatch, r"C:\TallyPrime\tally.exe", str(exe))
    tc.set_active("127.0.0.1", 9001, user_chosen=True, exe=str(exe))
    assert tc.tally_to_launch() == (exe, "")


def test_launch_uses_only_install(monkeypatch):
    monkeypatch.setattr(tc, "_tally_processes", lambda: [])
    _installs(monkeypatch, r"C:\TallyPrime\tally.exe")
    exe, reason = tc.tally_to_launch()
    assert str(exe) == r"C:\TallyPrime\tally.exe" and reason == ""


def test_launch_does_not_guess_between_installs(monkeypatch):
    monkeypatch.setattr(tc, "_tally_processes", lambda: [])
    _installs(monkeypatch, r"C:\TallyPrime\tally.exe", r"D:\TallyPrime\tally.exe")
    exe, reason = tc.tally_to_launch()
    assert exe is None and "2 Tally Prime installations" in reason


def test_launch_nothing_while_another_tally_is_open(monkeypatch):
    monkeypatch.setattr(tc, "_tally_processes", lambda: [{"pid": 5, "exe": r"D:\TallyPrime\tally.exe", "ports": [9005]}])
    _installs(monkeypatch, r"C:\TallyPrime\tally.exe")
    exe, reason = tc.tally_to_launch()
    assert exe is None and reason.startswith("Another Tally")


def test_launch_nothing_for_remote_tally(monkeypatch):
    _installs(monkeypatch, r"C:\TallyPrime\tally.exe")
    tc.set_active("192.168.1.20", 9000)
    exe, reason = tc.tally_to_launch()
    assert exe is None and "another computer" in reason


def test_switching_port_forgets_old_install():
    tc.set_active("127.0.0.1", 9000, exe=r"C:\TallyPrime\tally.exe")
    tc.set_active("127.0.0.1", 9001)
    assert tc.remembered_exe() == ""


def test_auto_select_remembers_install_of_active_tally():
    tc.auto_select(_found(9001))
    assert tc.remembered_exe() == r"C:\TallyPrime\tally.exe"


def test_send_xml_starts_tally_once_not_per_call(monkeypatch):
    launched = []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: False)
    monkeypatch.setattr(tc, "tally_to_launch", lambda: (tc.Path(r"C:\TallyPrime\tally.exe"), ""))
    monkeypatch.setattr(tally_service, "launch_tally", lambda exe, **k: launched.append(exe))
    monkeypatch.setattr(tally_service, "_last_launch", {"at": 0.0, "exe": ""})
    monkeypatch.setattr(tally_service.time, "sleep", lambda s: None)
    t = iter(range(0, 10_000, 30))  # each time.time() call moves the clock on 30 s
    monkeypatch.setattr(tally_service.time, "time", lambda: next(t))
    assert tally_service.ensure_tally_running() is False
    assert tally_service.ensure_tally_running(timeout=1) is False
    assert len(launched) == 1


def test_never_starts_tally_for_a_port_that_is_not_chosen(monkeypatch):
    launched = []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda *a, **k: False)
    monkeypatch.setattr(tally_service, "launch_tally", lambda exe, **k: launched.append(exe))
    assert tally_service.ensure_tally_running("127.0.0.1", 9007) is False
    assert launched == []


def test_reading_from_tally_never_starts_it(monkeypatch):
    started = []
    monkeypatch.setattr(tally_service, "ensure_tally_running", lambda *a, **k: started.append(1))
    monkeypatch.setattr(tally_service, "launch_tally", lambda *a, **k: started.append(1))
    reply = tally_service.send_tally_xml(b"<ENVELOPE/>", "127.0.0.1", 9)  # nothing listens on port 9
    assert started == []
    assert "<STATUS>Failed</STATUS>" in reply
