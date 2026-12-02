"""Bills of several lines (items / GST rates): the Tally voucher, Add Bill, the offline queue and edits. Tally is faked."""

from __future__ import annotations

from decimal import Decimal

import pytest

from backend.app.schemas import BillCreateRequest
from backend.app.services import bill_gst
from backend.tests.test_bill_gst import PLAIN, plain  # noqa: F401  (fixture)
from backend.tests.test_tds_posting import CO, GST_BILL, contractor, edits, entries, tds, voucher_of, xml  # noqa: F401  (fixtures)
from backend.tests.test_voucher_folders import env  # noqa: F401
from src import tally_service

LINES = [{"item": "Steel rods", "group": "Purchase Accounts", "amount": 60000, "gst_rate": 18},
         {"item": "Cement", "group": "Purchase Accounts", "amount": 20000, "gst_rate": 28},
         {"item": "Freight", "group": "Direct Expenses", "amount": 20000, "gst_rate": 5}]
# before GST 100,000; GST 10,800 + 5,600 + 1,000 = 17,400; total 117,400


@pytest.fixture(autouse=True)
def no_ledgers(monkeypatch):
    monkeypatch.setattr(tally_service, "get_master_ledgers", lambda c, h=None, p=None: {"all_ledgers": []})


def test_the_bill_total_gst_and_first_item_come_from_the_lines():
    r = BillCreateRequest.model_validate({**GST_BILL, "amount": 1, "gst_amount": 0, "lines": LINES})
    assert (r.amount, r.gst_amount, r.item, r.group, r.gst_kind) == (117400.0, 17400.0, "Steel rods", "Purchase Accounts", "intra")
    r = BillCreateRequest.model_validate({**GST_BILL, "lines": [{"item": "Rice", "amount": 500, "gst_amount": 25.01}, {"item": "Bags", "amount": 10}]})
    assert (r.amount, r.gst_amount) == (535.01, 25.01)                                   # the GST as printed on the bill is kept
    assert bill_gst.item_lines(r.lines) == [("Rice", "Fixed Assets", 500.0), ("Bags", "Fixed Assets", 10.0)]
    assert bill_gst.item_lines(r.lines[:1]) is None                                      # one line: the voucher is as before


@pytest.mark.parametrize("bad", [[{"item": "X", "amount": 10}], [{"item": "Steel", "amount": 0}], [{"item": "Steel", "amount": 10, "gst_rate": 101}]])
def test_bad_lines_are_refused(bad):
    with pytest.raises(ValueError):
        BillCreateRequest.model_validate({**GST_BILL, "lines": bad})


def test_the_voucher_debits_each_line_and_still_balances(xml):
    sent, ledgers = xml
    r = tally_service.post_single_bill("PK", "2026-11-01", "Blue Star", item_name="Steel rods", amount=117400, invoice_no="B-9",
                                       gst_lines=[("CGST", 8700), ("SGST", 8700)], tds_ledger="TDS Payable - X", tds_amount=2000,
                                       item_lines=[("Steel rods", "Purchase Accounts", 60000), ("Cement", "Purchase Accounts", 20000),
                                                   ("Freight", "Direct Expenses", 20000)])
    assert r["success"], r
    v = voucher_of(sent)
    assert entries(v) == [("Steel rods", "Yes", Decimal("-60000.00")), ("Cement", "Yes", Decimal("-20000.00")),
                          ("Freight", "Yes", Decimal("-20000.00")), ("Input CGST", "Yes", Decimal("-8700.00")),
                          ("Input SGST", "Yes", Decimal("-8700.00")), ("Blue Star", "No", Decimal("115400.00")),
                          ("TDS Payable - X", "No", Decimal("2000.00"))]
    assert sum(a for _, _, a in entries(v)) == 0
    assert ("Freight", "Direct Expenses") in ledgers and "Steel rods + 2 more" in v.findtext(".//NARRATION")


def test_lines_that_do_not_add_up_are_refused_before_tally(xml):
    sent, _ = xml
    r = tally_service.post_single_bill("PK", "2026-11-01", "Blue Star", item_name="A", amount=1000, invoice_no="B-9",
                                       item_lines=[("A", "Fixed Assets", 600), ("B", "Fixed Assets", 300)])
    assert not r["success"] and "do not add up" in r["message"] and not [x for x in sent if b"<VOUCHER" in x]


def test_add_bill_with_lines_posts_them_and_tds_is_on_the_amount_before_gst(client, tds, superadmin_headers):  # noqa: F811
    r = client.post("/api/bills", json={**GST_BILL, "ref": "M-1", "lines": LINES, "tds": contractor(client, superadmin_headers)}, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    c = tds.calls[-1]
    assert c["amount"] == 117400 and c["gst_lines"] == [("CGST", 8700.0), ("SGST", 8700.0)] and c["tds_amount"] == 2000.0
    assert c["item_lines"] == [("Steel rods", "Purchase Accounts", 60000.0), ("Cement", "Purchase Accounts", 20000.0), ("Freight", "Direct Expenses", 20000.0)]


def test_an_offline_bill_keeps_its_lines_until_it_is_posted(client, tds, superadmin_headers):  # noqa: F811
    tds.online = False
    r = client.post("/api/bills", json={**GST_BILL, "ref": "M-2", "lines": LINES, "tds": contractor(client, superadmin_headers)}, headers=superadmin_headers).json()
    assert r["queued"] and tds.calls == []
    tds.online = True
    assert client.post("/api/pending/post", json={}, headers=superadmin_headers).json()["posted"]
    assert len(tds.calls[-1]["item_lines"]) == 3 and tds.calls[-1]["amount"] == 117400


def test_editing_a_bill_of_several_lines_keeps_them_or_asks_to_enter_it_again(client, plain, superadmin_headers):  # noqa: F811
    assert client.post("/api/bills", json={**PLAIN, "lines": LINES}, headers=superadmin_headers).status_code == 201
    body = {"company": PLAIN["company"], "vendor": "Blue Star", "date": "2026-11-05", "item": "Steel rods", "group": "Purchase Accounts", "amount": 117400}
    r = client.put("/api/bills/N-1", json=body, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    u = plain.calls["update"][-1]
    assert len(u["item_lines"]) == 3 and u["gst_lines"] == [("CGST", 8700.0), ("SGST", 8700.0)] and u["date"] == "2026-11-05"
    r = client.put("/api/bills/N-1", json={**body, "amount": 120000}, headers=superadmin_headers)
    assert r.status_code == 409 and "has 3 lines" in r.json()["detail"]
    r = client.put("/api/bills/N-1", json={**body, "lines": LINES[:2]}, headers=superadmin_headers)   # new lines can be sent
    assert r.status_code == 200 and len(plain.calls["update"][-1]["item_lines"]) == 2 and plain.calls["update"][-1]["amount"] == 96400
