"""Bank lists offer only the bank ledgers that exist in the company's Tally: no made-up bank names (picking one used
to create that bank ledger in Tally by mistake)."""

from __future__ import annotations

from src import tally_service

FAMOUS = {"Axis Bank", "Bank of Baroda", "HDFC Bank", "ICICI Bank", "IndusInd Bank", "Kotak Mahindra Bank",
          "Punjab National Bank", "State Bank of India (SBI)", "Union Bank of India"}

LEDGERS = """<ENVELOPE><BODY><DATA><COLLECTION>
  <LEDGER NAME="Canara Bank"><PARENT>Bank Accounts</PARENT><CLOSINGBALANCE>-5000</CLOSINGBALANCE></LEDGER>
  <LEDGER NAME="Canara OD"><PARENT>Bank OD A/c</PARENT><CLOSINGBALANCE>2000</CLOSINGBALANCE></LEDGER>
  <LEDGER NAME="Blue Star"><PARENT>Sundry Creditors</PARENT><CLOSINGBALANCE>0</CLOSINGBALANCE></LEDGER>
  <LEDGER NAME="Bank Charges"><PARENT>Indirect Expenses</PARENT><CLOSINGBALANCE>0</CLOSINGBALANCE></LEDGER>
</COLLECTION></DATA></BODY></ENVELOPE>"""
GROUPS = "<ENVELOPE><BODY><DATA><COLLECTION></COLLECTION></DATA></BODY></ENVELOPE>"


def test_only_the_companys_own_banks_are_offered(monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)
    monkeypatch.setattr(tally_service, "get_open_companies", lambda h=None, p=None: ["PK"])
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: GROUPS if b"TFGroups" in x else LEDGERS)
    m = tally_service.get_master_ledgers("PK")
    assert m["bank_ledgers"] == ["Canara Bank", "Canara OD"]
    assert set(m["banks"]) <= {"Canara Bank", "Canara OD"} and "Canara Bank" in m["banks"]
    assert not FAMOUS & (set(m["banks"]) | set(m["all_ledgers"]))           # no well-known bank that the company does not have


def test_no_made_up_banks_when_tally_cannot_be_read(monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: True)

    def boom(*a, **k):
        raise ConnectionError("Tally stopped answering")
    monkeypatch.setattr(tally_service, "send_tally_xml", boom)
    m = tally_service.get_master_ledgers("PK")
    assert m["banks"] == [] and m["all_ledgers"] == ["Cash"]


def test_offline_lists_only_banks_really_paid_from_before(monkeypatch):
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None, **k: False)
    monkeypatch.setattr(tally_service, "get_ui_vouchers_log", lambda: [{"type": "Payment", "item_or_bank": "Canara Bank", "vendor": "Blue Star"}])
    m = tally_service.get_master_ledgers("PK")
    assert m["banks"] == ["Canara Bank"] and not FAMOUS & set(m["all_ledgers"])
