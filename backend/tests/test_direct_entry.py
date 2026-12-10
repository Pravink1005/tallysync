"""Money with no invoice / bill, posted straight to a ledger; and a bill with no bill number."""

import pytest
from pydantic import ValidationError

from backend.app.schemas import BillCreateRequest
from backend.app.services import tally_gateway

URL = "/api/banking/direct-entry"
MASTERS = {"all_ledgers": ["Canara Bank", "HDFC Bank", "Cash", "Loan from HDFC", "Rent", "Meena Traders", "Kumar And Co"],
           "bank_ledgers": ["Canara Bank", "HDFC Bank"], "cash": ["Cash"], "customers": ["Meena Traders"], "vendors": ["Kumar And Co"]}


@pytest.fixture
def posted(monkeypatch):
    calls = []

    def write(func, *args, **kwargs):
        calls.append((func.__name__, args, kwargs))
        return {"success": True, "master_id": "501", "vch_type": "Contra" if kwargs.get("contra") else "Receipt" if args[3] == "in" else "Payment"}
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda company: MASTERS)
    monkeypatch.setattr(tally_gateway, "execute_tally_write", write)
    return calls


def _body(**kw):
    return {"company": "QA Co", "direction": "in", "ledger": "loan from hdfc", "amount": 500000, "entry_date": "2026-12-10", "mode": "UPI",
            "bank_account": "Canara Bank", "reference": "612345678901", **kw}


def test_a_loan_received_is_posted_to_its_ledger_with_no_invoice(client, superadmin_headers, posted):
    r = client.post(URL, json=_body(note="Term loan"), headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert r.json()["ledger"] == "Loan from HDFC" and r.json()["vch_type"] == "Receipt" and r.json()["master_id"] == "501"
    name, args, kw = posted[0]
    assert name == "post_bank_entry" and args == ("QA Co", "2026-12-10", "Canara Bank", "in", 500000.0, "Loan from HDFC")
    assert kw["reference"] == "612345678901" and "no invoice" in kw["narration"] and "Term loan" in kw["narration"] and kw["new_ledger_group"] == ""
    assert kw["bank_details"] is True and kw["tag"] == "TF-DIRECT" and kw["contra"] is False


def test_a_cash_expense_and_a_new_ledger_and_a_transfer(client, superadmin_headers, posted):
    r = client.post(URL, json=_body(direction="out", ledger="Rent", mode="Cash", bank_account="", reference="", amount=5000), headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert posted[-1][1][2] == "Cash" and posted[-1][2]["bank_details"] is False
    r = client.post(URL, json=_body(ledger="Loan from SBI", new_group="Loans (Liability)"), headers=superadmin_headers)
    assert r.status_code == 201 and r.json()["new_ledger"] is True and posted[-1][2]["new_ledger_group"] == "Loans (Liability)"
    r = client.post(URL, json=_body(direction="out", ledger="HDFC Bank"), headers=superadmin_headers)
    assert r.status_code == 201 and r.json()["vch_type"] == "Contra"


@pytest.mark.parametrize("change, words", [
    ({"ledger": "Meena Traders"}, "is a customer"),
    ({"direction": "out", "ledger": "Kumar And Co"}, "is a supplier"),
    ({"ledger": "Nothing Like This"}, "is not a ledger"),
    ({"ledger": "Nothing Like This", "new_group": "Sundry Debtors"}, "from the list"),
    ({"reference": ""}, "UTR or cheque number"),
    ({"reference": "123"}, "12 letters"),
    ({"bank_account": "No Such Bank"}, "Choose the bank"),
    ({"ledger": "Canara Bank"}, "are the same"),
    ({"direction": "out", "ledger": "Rent", "mode": "Cash", "reference": "", "amount": 25000}, "cash payment cannot be more than"),
    ({"mode": "Cash", "reference": "", "amount": 200000}, "269ST"),
])
def test_wrong_entries_are_refused_and_nothing_is_posted(client, superadmin_headers, posted, change, words):
    r = client.post(URL, json=_body(**change), headers=superadmin_headers)
    assert r.status_code == 422, r.text
    assert words in r.json()["detail"] and posted == []


def test_without_login_it_is_refused(client, posted):
    assert client.post(URL, json=_body()).status_code == 401 and posted == []


def _bill(**kw):
    return BillCreateRequest(**{"company": "QA Co", "vendor": "Kumar And Co", "ref": "", "date": "2026-12-10", "amount": 1000, **kw})


def test_a_bill_with_no_number_gets_a_reference_only_when_asked_and_never_with_gst():
    a, b = _bill(no_number=True), _bill(no_number=True)
    assert a.ref.startswith("NB-20261210-") and a.ref != b.ref
    assert _bill(ref="K-7", no_number=True).ref == "K-7"
    with pytest.raises(ValidationError):
        _bill()                                                       # blank without saying so is still refused
    with pytest.raises(ValidationError, match="needs the supplier's bill number"):
        _bill(no_number=True, amount=1180, gst_amount=180)


def test_a_new_group_is_made_first_then_the_entry(client, superadmin_headers, posted):
    r = client.post(URL, json=_body(direction="out", ledger="Site Tea", new_group="Site Expenses", new_group_parent="Indirect Expenses"),
                    headers=superadmin_headers)
    assert r.status_code == 201, r.text
    assert [c[0] for c in posted] == ["create_master_if_new", "post_bank_entry"]
    assert posted[0][1][:4] == ("QA Co", "GROUP", "Site Expenses", "Indirect Expenses")
    assert posted[1][2]["new_ledger_group"] == "Site Expenses"


def test_a_new_group_cannot_be_a_money_or_party_group(client, superadmin_headers, posted):
    r = client.post(URL, json=_body(ledger="X Ledger", new_group="Sundry Debtors", new_group_parent="Indirect Expenses"), headers=superadmin_headers)
    assert r.status_code == 422 and posted == []
