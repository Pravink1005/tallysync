"""Cancelled and optional vouchers are not in the accounts: no voucher reader may count them."""
import xml.etree.ElementTree as ET

import pytest

from src import tally_service as ts


def _voucher(num, lines, flags="", vtype="Journal", narration=""):
    body = "".join(f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{n}</LEDGERNAME><AMOUNT>{a}</AMOUNT></ALLLEDGERENTRIES.LIST>"
                   for n, a in lines)
    return (f"<VOUCHER><DATE>20261212</DATE><VOUCHERTYPENAME>{vtype}</VOUCHERTYPENAME><VOUCHERNUMBER>{num}</VOUCHERNUMBER>"
            f"<MASTERID>{num}</MASTERID><NARRATION>{narration}</NARRATION>{flags}{body}</VOUCHER>")


def _reply(*vouchers):
    return f"<ENVELOPE><BODY><DATA><COLLECTION>{''.join(vouchers)}</COLLECTION></DATA></BODY></ENVELOPE>"


NO = "<ISCANCELLED>No</ISCANCELLED><ISOPTIONAL>No</ISOPTIONAL>"
OPTIONAL = "<ISCANCELLED>No</ISCANCELLED><ISOPTIONAL>Yes</ISOPTIONAL>"
CANCELLED = "<ISCANCELLED>Yes</ISCANCELLED><ISOPTIONAL>No</ISOPTIONAL>"


@pytest.fixture
def tally(monkeypatch):
    """Fake Tally answering every collection with `reply`; `sent` keeps the queries."""
    state = {"reply": _reply(), "sent": []}

    def send(xml, *a, **kw):
        state["sent"].append(xml.decode())
        return state["reply"]

    monkeypatch.setattr(ts, "send_tally_xml", send)
    monkeypatch.setattr(ts, "check_tally_online", lambda *a, **kw: True)
    monkeypatch.setattr(ts, "get_open_companies", lambda *a, **kw: ["Demo"])
    return state


def _three(lines, **kw):
    return _reply(_voucher("1", lines, NO, **kw), _voucher("2", lines, OPTIONAL, **kw), _voucher("3", lines, CANCELLED, **kw))


def _assert_flags_fetched(state):
    assert "IsCancelled" in state["sent"][-1] and "IsOptional" in state["sent"][-1]


def test_gst_and_pl_drill_down(tally):
    tally["reply"] = _three([("Travel", "-10.00"), ("Cash", "10.00")])
    assert [v["number"] for v in ts.get_gst_vouchers("Demo", "2026-12-01", "2026-12-31")] == ["1"]
    _assert_flags_fetched(tally)


def test_bank_entries(tally):
    tally["reply"] = _three([("Travel", "-10.00"), ("HDFC", "10.00")], vtype="Payment")
    assert [e["number"] for e in ts.get_bank_entries("Demo", "HDFC", "2026-12-01", "2026-12-31")] == ["1"]
    _assert_flags_fetched(tally)


def test_cash_payments(tally):
    tally["reply"] = _three([("Vendor", "-10.00"), ("Cash", "10.00")], vtype="Payment")
    assert [r["voucher_no"] for r in ts.get_cash_payments("Demo", "20261201", "20261231", {"Cash"})] == ["1"]
    _assert_flags_fetched(tally)


def test_party_bills_and_payments():
    root = ET.fromstring(_three([("Travel", "-10.00"), ("Vendor", "10.00")]))
    assert len(ts._party_transactions(root, {"vendor"})["vendor"]) == 1
    query = ts._vendor_vouchers_query("Demo").decode()
    assert "IsCancelled" in query and "IsOptional" in query


def test_a_voucher_without_the_flags_still_counts(tally):
    tally["reply"] = _reply(_voucher("9", [("Travel", "-10.00"), ("Cash", "10.00")]))
    assert len(ts.get_gst_vouchers("Demo", "2026-12-01", "2026-12-31")) == 1


def test_a_connection_error_is_reported_as_itself_not_as_bad_xml(monkeypatch):
    """urllib says "<urlopen error ...>": unescaped, that made the error reply unreadable."""
    from urllib.error import URLError

    def fail(*a, **kw):
        raise URLError("connection reset & closed")

    monkeypatch.setattr(ts, "urlopen", fail)
    res = ts.parse_response_status(ts.send_tally_xml(b"<ENVELOPE/>", "127.0.0.1", 9))
    assert res["success"] is False
    assert res["line_error"] == "<urlopen error connection reset & closed>"


# ---------- an existing ledger or group is never moved (Tally turns a 'Create' for an existing name into an 'Alter') ----------

def _masters(monkeypatch, ledgers=(), groups=()):
    sent = []

    def send(xml, *a, **kw):
        text = xml.decode()
        for kind, names in (("Ledger", ledgers), ("Group", groups)):
            if f"<TYPE>{kind}</TYPE>" in text:
                return _reply(*(f'<{kind.upper()} NAME="{n}"/>' for n in names))
        sent.append(text)
        return "<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>"

    monkeypatch.setattr(ts, "send_tally_xml", send)
    monkeypatch.setattr(ts, "check_tally_online", lambda *a, **kw: True)
    return sent


def test_an_existing_ledger_is_left_where_it_is(monkeypatch):
    sent = _masters(monkeypatch, ledgers=["Travel", "HDFC OD"])
    for res in (ts.ensure_master_ledger("Demo", "travel", "Indirect Expenses"),
                ts.ensure_master_ledger("Demo", "HDFC OD", "Bank Accounts"),
                ts.create_master_if_new("Demo", "LEDGER", "Travel", "Indirect Expenses")):
        assert res["success"] and res["already_exists"]
    assert sent == []


def test_an_existing_group_is_left_where_it_is(monkeypatch):
    sent = _masters(monkeypatch, groups=["Field Staff"])
    assert ts.ensure_tally_group("Demo", "Field Staff", "Direct Expenses")["already_exists"]
    assert ts.create_master_if_new("Demo", "GROUP", "field staff", "Direct Expenses")["already_exists"]
    assert sent == []
    ts.ensure_master_ledger("Demo", "New Ledger", "Field Staff")          # new ledger in the existing group: the group is not sent
    assert len(sent) == 1 and "<GROUP" not in sent[0]


def test_a_new_ledger_in_a_new_group_creates_both(monkeypatch):
    sent = _masters(monkeypatch)
    ts.ensure_master_ledger("Demo", "Forklift", "Workshop Machinery")
    assert "<GROUP" in sent[0] and "Fixed Assets" in sent[0] and "<LEDGER" in sent[0]


def test_nothing_is_created_when_tallys_names_cannot_be_read(monkeypatch):
    sent = []
    monkeypatch.setattr(ts, "send_tally_xml", lambda xml, *a, **kw: sent.append(xml) or "<RESPONSE><LINEERROR>busy</LINEERROR></RESPONSE>")
    monkeypatch.setattr(ts, "check_tally_online", lambda *a, **kw: True)
    assert ts.ensure_master_ledger("Demo", "X", "Indirect Expenses")["success"] is False
    assert ts.ensure_tally_group("Demo", "Y", "Indirect Expenses")["success"] is False
    assert all(b"Import" not in x for x in sent)
