"""Tally Prime sometimes listens only on IPv6 (::1): 127.0.0.1 is then refused although Tally runs. TallyFlow connects
to a local Tally through "localhost", which reaches it either way."""

from __future__ import annotations

import socket
import threading

import pytest

from src import tally_connection as tc


def test_the_local_default_is_used_as_localhost(monkeypatch):
    monkeypatch.setattr(tc, "_loaded", True)
    monkeypatch.setattr(tc, "_state", {"host": "127.0.0.1", "port": 9000, "user_chosen": False, "exe": ""})
    assert tc.get_active() == ("localhost", 9000)
    monkeypatch.setattr(tc, "_state", {"host": "192.168.1.20", "port": 9001, "user_chosen": True, "exe": ""})
    assert tc.get_active() == ("192.168.1.20", 9001)                                     # another PC stays as chosen


def test_a_tally_listening_only_on_ipv6_is_reached(monkeypatch):
    if not socket.has_ipv6:
        pytest.skip("no IPv6 on this machine")
    srv = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    try:
        srv.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        srv.bind(("::1", 0))
    except OSError:
        pytest.skip("cannot listen on ::1 here")
    srv.listen(1)
    port = srv.getsockname()[1]
    threading.Thread(target=lambda: srv.accept(), daemon=True).start()
    try:
        assert not tc._port_open("127.0.0.1", port, timeout=1)                            # what TallyFlow used to try
        assert tc._port_open("localhost", port, timeout=1)                                # what it uses now
    finally:
        srv.close()
