"""Create Company in Tally Prime (window input mocked: nothing is sent to a real Tally)."""

import itertools
from unittest.mock import patch

import pytest

import src.tally_rpa as rpa
from src.tally_rpa import INDIAN_STATES, create_company_via_rpa


def test_indian_states_list():
    assert "Tamil Nadu" in INDIAN_STATES
    assert "Karnataka" in INDIAN_STATES
    assert "Maharashtra" in INDIAN_STATES
    assert len(INDIAN_STATES) >= 28


def test_create_company_empty_name():
    success, msg = create_company_via_rpa("   ")
    assert success is False
    assert "cannot be empty" in msg


@pytest.fixture
def local_tally(monkeypatch):
    """Chosen Tally = this PC, port 9001; records every key 'sent' to its window."""
    sent = []
    monkeypatch.setattr("src.tally_connection.get_active", lambda: ("127.0.0.1", 9001))
    monkeypatch.setattr(rpa, "check_tally_online", lambda host=None, port=None: True)
    monkeypatch.setattr(rpa, "find_tally_window", lambda port: 4242 if port == 9001 else None)
    monkeypatch.setattr(rpa, "post_key", lambda h, vk, pause=0: sent.append(("key", h, vk)))
    monkeypatch.setattr(rpa, "post_text", lambda h, text, pause=0: sent.append(("text", h, text)))
    monkeypatch.setattr(rpa, "post_combo", lambda h, mod, letter, pause=0: sent.append(("combo", h, mod, letter)))
    monkeypatch.setattr(rpa, "sync_tally_ini_companies", lambda *a, **k: [])  # never touch the real tally.ini
    monkeypatch.setattr(rpa.time, "sleep", lambda s: None)
    monkeypatch.setattr(rpa, "_is_elevated", lambda pid=None: False)
    monkeypatch.setattr(rpa, "_window_pid", lambda h: 77)
    monkeypatch.setattr(rpa, "_show_without_focus", lambda h: None)
    monkeypatch.setattr(rpa, "_capture", lambda h: None)          # unknown picture = "changed"
    monkeypatch.setattr(rpa, "_save_failure_picture", lambda h, name: " [picture saved]")
    return sent


def test_create_company_tally_offline(local_tally, monkeypatch):
    monkeypatch.setattr(rpa, "check_tally_online", lambda host=None, port=None: False)
    success, msg = create_company_via_rpa("Test Co")
    assert success is False
    assert "not running on port 9001" in msg
    assert local_tally == []


def test_create_company_refuses_remote_tally(local_tally, monkeypatch):
    monkeypatch.setattr("src.tally_connection.get_active", lambda: ("192.168.1.50", 9000))
    success, msg = create_company_via_rpa("Test Co")
    assert success is False and "another computer" in msg
    assert local_tally == []


def test_create_company_refuses_existing_name(local_tally):
    with patch("src.tally_service.get_open_companies", return_value=["Demo", "Test Co"]):
        success, msg = create_company_via_rpa("test co")
    assert success is False and "already open" in msg
    assert local_tally == []


def test_create_company_no_window(local_tally, monkeypatch):
    monkeypatch.setattr(rpa, "find_tally_window", lambda port: None)
    with patch("src.tally_service.get_open_companies", return_value=["Demo"]):
        success, msg = create_company_via_rpa("Test Co")
    assert success is False and "window" in msg
    assert local_tally == []


def test_create_company_sends_tally_keys_only_to_tally_window(local_tally):
    answers = iter([["Demo"], ["Demo"], ["Demo", "NewCo Pvt Ltd"]])
    with patch("src.tally_service.get_open_companies", side_effect=lambda *a, **k: next(answers)):
        success, msg = create_company_via_rpa("NewCo Pvt Ltd", state="Tamil Nadu", pincode="600001",
                                               address="123 Anna Salai\nChennai")
    assert success is True and "successfully created" in msg
    assert {s[1] for s in local_tally} == {4242}  # every key went to that Tally window
    steps = [s[2:] for s in local_tally]
    assert steps[:2] == [("alt", "K"), ("C",)]
    assert ("NewCo Pvt Ltd",) in steps and ("123 Anna Salai",) in steps and ("Chennai",) in steps
    assert steps.index(("Tamil Nadu",)) < steps.index(("600001",)) < steps.index(("ctrl", "A"))
    # after saving: leave the Company Features screen (Esc, Esc, Y)
    assert steps[-3:] == [(rpa.VK_ESCAPE,), (rpa.VK_ESCAPE,), ("y",)]


def test_create_company_not_confirmed_leaves_tally_alone(local_tally):
    with patch("src.tally_service.get_open_companies", return_value=["Demo"]):
        success, msg = create_company_via_rpa("Ghost Co", state="Tamil Nadu")
    assert success is False and "did not confirm" in msg
    assert ("y",) not in [s[2:] for s in local_tally]  # no blind "Quit? Yes" when unsure


def test_create_company_tally_run_as_admin(local_tally, monkeypatch):
    monkeypatch.setattr(rpa, "_is_elevated", lambda pid=None: pid == 77)  # Tally elevated, TallyFlow not
    with patch("src.tally_service.get_open_companies", return_value=["Demo"]):
        success, msg = create_company_via_rpa("Test Co")
    assert success is False and "administrator" in msg
    assert local_tally == []


def test_create_company_stops_if_tally_does_not_react(local_tally, monkeypatch):
    monkeypatch.setattr(rpa, "_changed", lambda a, b: False)
    with patch("src.tally_service.get_open_companies", return_value=["Demo"]):
        success, msg = create_company_via_rpa("Test Co")
    assert success is False and "did not react" in msg and "picture saved" in msg
    # tried twice (Alt+K, then Esc to close whatever opened), and nothing was typed
    assert [s[2:] for s in local_tally] == [("alt", "K"), (rpa.VK_ESCAPE,)] * 2


def test_create_company_stops_if_creation_screen_does_not_open(local_tally, monkeypatch):
    calls = itertools.cycle([True, False])   # the menu opens, the Company Creation screen never does
    monkeypatch.setattr(rpa, "_changed", lambda a, b: next(calls))
    with patch("src.tally_service.get_open_companies", return_value=["Demo"]):
        success, msg = create_company_via_rpa("Test Co")
    assert success is False and "Company Creation screen" in msg
    # tried twice; each time the menu is closed again and nothing but "C" was typed
    assert [s[2:] for s in local_tally] == [("alt", "K"), ("C",), (rpa.VK_ESCAPE,), (rpa.VK_ESCAPE,)] * 2
