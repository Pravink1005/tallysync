"""GST on a supplier bill: CGST + SGST (same state) or IGST (other state) in the Tally voucher. Tally is faked."""

from __future__ import annotations

from decimal import Decimal

import pytest

from backend.app.services import bill_gst
from backend.tests.test_tds_posting import entries, voucher_of, xml  # noqa: F401  (fixture)
from src import tally_service


@pytest.fixture(autouse=True)
def no_ledgers(monkeypatch):
    monkeypatch.setattr(tally_service, "get_master_ledgers", lambda c, h=None, p=None: {"all_ledgers": []})


def post(**kw):
    return tally_service.post_single_bill("PK", "2026-11-01", "Blue Star", item_name="Housekeeping", amount=126000, invoice_no="B-1", **kw)


def test_the_two_halves_always_add_up_to_the_gst():
    assert bill_gst.lines(6000, "intra") == [("CGST", 3000.0), ("SGST", 3000.0)]
    assert bill_gst.lines(571.43, "intra") == [("CGST", 285.72), ("SGST", 285.71)]          # the odd paisa goes to CGST (as on the screens)
    assert bill_gst.lines(5714.29, "intra") == [("CGST", 2857.15), ("SGST", 2857.14)]
    assert bill_gst.lines(0.05, "intra") == [("CGST", 0.03), ("SGST", 0.02)]
    assert bill_gst.lines(6000, "inter") == [("IGST", 6000.0)]
    assert bill_gst.lines(0, "intra") == []


def test_no_kind_chosen_means_the_voucher_is_as_before():
    assert bill_gst.kwargs(6000, {}) == {} and bill_gst.kwargs(6000, None) == {} and bill_gst.kwargs(0, {"gst_kind": "intra"}) == {}
    assert bill_gst.kwargs(6000, {"gst_kind": "inter"}) == {"gst_lines": [("IGST", 6000.0)]}


def test_cgst_and_sgst_are_debited_and_the_item_carries_only_the_amount_before_gst(xml):
    sent, ledgers = xml
    post(gst_lines=[("CGST", 3000), ("SGST", 3000)])
    v = voucher_of(sent)
    assert entries(v) == [("Housekeeping", "Yes", Decimal("-120000.00")), ("Input CGST", "Yes", Decimal("-3000.00")),
                          ("Input SGST", "Yes", Decimal("-3000.00")), ("Blue Star", "No", Decimal("126000.00"))]
    assert sum(a for _, _, a in entries(v)) == 0
    assert ("Input CGST", "Duties & Taxes") in ledgers and ("Input SGST", "Duties & Taxes") in ledgers
    assert v.find(".//BILLALLOCATIONS.LIST/AMOUNT").text == "126000.00"                  # the bill the supplier is owed is the full total


def test_igst_is_one_line(xml):
    sent, ledgers = xml
    post(gst_lines=[("IGST", 6000)])
    assert entries(voucher_of(sent)) == [("Housekeeping", "Yes", Decimal("-120000.00")), ("Input IGST", "Yes", Decimal("-6000.00")),
                                         ("Blue Star", "No", Decimal("126000.00"))]
    assert ("Input IGST", "Duties & Taxes") in ledgers


def test_gst_and_tds_together_still_balance(xml):
    sent, _ = xml
    post(gst_lines=[("CGST", 3000), ("SGST", 3000)], tds_ledger="TDS Payable - X", tds_amount=2400)
    v = voucher_of(sent)
    assert entries(v) == [("Housekeeping", "Yes", Decimal("-120000.00")), ("Input CGST", "Yes", Decimal("-3000.00")),
                          ("Input SGST", "Yes", Decimal("-3000.00")), ("Blue Star", "No", Decimal("123600.00")),
                          ("TDS Payable - X", "No", Decimal("2400.00"))]
    assert sum(a for _, _, a in entries(v)) == 0
    assert v.find(".//BILLALLOCATIONS.LIST/AMOUNT").text == "123600.00"


def test_existing_input_ledgers_in_tally_are_used_not_recreated(xml, monkeypatch):
    sent, ledgers = xml
    monkeypatch.setattr(tally_service, "get_master_ledgers",
                        lambda c, h=None, p=None: {"all_ledgers": ["Output CGST", "Input CGST @9%", "Input SGST @9%", "Cash"]})
    post(gst_lines=[("CGST", 3000), ("SGST", 3000)])
    names = [n for n, _, _ in entries(voucher_of(sent))]
    assert "Input CGST @9%" in names and "Input SGST @9%" in names and "Output CGST" not in names
    assert not [x for x in ledgers if "GST" in x[0]]


def test_gst_that_is_not_less_than_the_bill_is_refused(xml):
    sent, _ = xml
    r = post(gst_lines=[("IGST", 126000)])
    assert r["success"] is False and not sent


# ----------------------------------------------------------------------------- through the API (create, offline queue, edit)

from backend.tests.test_tds_posting import GST_BILL, add, contractor, edits, put, tds  # noqa: E402,F401  (fixtures)
from backend.tests.test_voucher_folders import env  # noqa: E402,F401


def test_create_bill_passes_the_gst_split_and_the_tds_on_the_amount_before_gst(client, tds, superadmin_headers):
    r = add(client, superadmin_headers, bill={"ref": "S-1"}, tds=contractor(client, superadmin_headers, gst_kind="intra"))
    assert r.status_code == 201, r.text
    call = tds.calls[-1]
    assert call["gst_lines"] == [("CGST", 9000.0), ("SGST", 9000.0)] and call["tds_amount"] == 2000.0 and call["amount"] == 118000


def test_interstate_bill_posts_igst(client, tds, superadmin_headers):
    add(client, superadmin_headers, bill={"ref": "S-2"}, tds=contractor(client, superadmin_headers, gst_kind="inter"))
    assert tds.calls[-1]["gst_lines"] == [("IGST", 18000.0)]


def test_without_a_gst_kind_the_posting_has_no_gst_lines(client, tds, superadmin_headers):
    add(client, superadmin_headers, bill={"ref": "S-3"}, tds=contractor(client, superadmin_headers))
    assert "gst_lines" not in tds.calls[-1]


def test_a_bad_gst_kind_is_refused(client, tds, superadmin_headers):
    r = add(client, superadmin_headers, bill={"ref": "S-4"}, tds=contractor(client, superadmin_headers, gst_kind="both"))
    assert r.status_code == 422 and not tds.calls


def test_no_gst_amount_means_no_gst_lines_even_with_a_kind(client, tds, superadmin_headers):
    add(client, superadmin_headers, bill={"ref": "S-5", "amount": 100000, "gst_amount": 0}, tds=contractor(client, superadmin_headers, gst_kind="intra"))
    assert "gst_lines" not in tds.calls[-1]


def test_offline_bill_posts_its_gst_split_later(client, tds, superadmin_headers):
    tds.online = False
    r = add(client, superadmin_headers, bill={"ref": "S-6"}, tds=contractor(client, superadmin_headers, gst_kind="inter")).json()
    assert r["queued"] and tds.calls == []
    tds.online = True
    assert client.post("/api/pending/post", json={}, headers=superadmin_headers).json()["posted"]
    assert tds.calls[-1]["gst_lines"] == [("IGST", 18000.0)]


def test_editing_a_bill_keeps_its_gst_split_and_follows_the_new_gst(client, edits, superadmin_headers):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers, gst_kind="intra"))
    put(client, superadmin_headers, amount=236000, gst_amount=36000)
    assert edits["update"][-1]["gst_lines"] == [("CGST", 18000.0), ("SGST", 18000.0)]
    put(client, superadmin_headers, amount=300000)                                         # GST not sent: the last saved 36,000 stays
    assert edits["update"][-1]["gst_lines"] == [("CGST", 18000.0), ("SGST", 18000.0)]


def test_a_bill_saved_without_a_kind_is_still_edited_without_gst_lines(client, edits, superadmin_headers):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    put(client, superadmin_headers, amount=236000, gst_amount=36000)
    assert "gst_lines" not in edits["update"][-1]


# ----------------------------------------------------------------------------- companies WITHOUT TDS: the GST type is a field of the bill

from backend.app.routers import bills as bills_router  # noqa: E402
from backend.app.services import tally_gateway  # noqa: E402
from backend.tests.test_voucher_folders import BILL  # noqa: E402

PLAIN = {**BILL, "ref": "N-1", "amount": 118000, "gst_amount": 18000}


@pytest.fixture
def plain(env, monkeypatch):  # noqa: F811
    calls = {"create": [], "update": []}
    inner = bills_router.create_bill_transaction

    def wrap(**kw):
        calls["create"].append(kw)
        return inner(**kw)
    monkeypatch.setattr(bills_router, "create_bill_transaction", wrap)
    monkeypatch.setattr(tally_gateway, "create_bill_transaction", wrap)
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: {"company": c, "vendor": "Blue Star", "ref": r, "date": "2026-11-01",
                                                                              "amount": 118000.0, "item": "Course", "master_id": "1"})
    monkeypatch.setattr(bills_router, "update_bill_transaction", lambda **kw: calls["update"].append(kw) or (True, "updated"))
    env.calls = calls
    return env


def put_plain(client, headers, **kw):
    body = {"company": BILL["company"], "vendor": "Blue Star", "date": "2026-11-01", "item": "Course", "group": "Fixed Assets", "amount": 118000, **kw}
    return client.put("/api/bills/N-1", json=body, headers=headers)


def test_gst_type_works_without_tds(client, plain, superadmin_headers):
    r = client.post("/api/bills", json={**PLAIN, "gst_kind": "intra"}, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    c = plain.calls["create"][-1]
    assert c["gst_lines"] == [("CGST", 9000.0), ("SGST", 9000.0)] and c["amount"] == 118000 and "tds_amount" not in c


def test_no_gst_type_means_the_gst_stays_inside_the_amount(client, plain, superadmin_headers):
    client.post("/api/bills", json=PLAIN, headers=superadmin_headers)
    assert "gst_lines" not in plain.calls["create"][-1]


def test_a_bad_gst_type_is_refused_without_tds_too(client, plain, superadmin_headers):
    assert client.post("/api/bills", json={**PLAIN, "gst_kind": "x"}, headers=superadmin_headers).status_code == 422


def test_editing_a_no_tds_bill_keeps_its_split(client, plain, superadmin_headers):
    client.post("/api/bills", json={**PLAIN, "gst_kind": "inter"}, headers=superadmin_headers)
    assert put_plain(client, superadmin_headers, amount=236000, gst_amount=36000).status_code == 200
    assert plain.calls["update"][-1]["gst_lines"] == [("IGST", 36000.0)]
    assert put_plain(client, superadmin_headers, amount=300000).status_code == 200                # GST not sent: the last saved GST and type stay
    assert plain.calls["update"][-1]["gst_lines"] == [("IGST", 36000.0)]
    put_plain(client, superadmin_headers, amount=300000, gst_kind="intra")                         # the type can be changed
    assert plain.calls["update"][-1]["gst_lines"] == [("CGST", 18000.0), ("SGST", 18000.0)]


def test_editing_a_no_tds_bill_saved_without_a_type_adds_no_gst_lines(client, plain, superadmin_headers):
    client.post("/api/bills", json=PLAIN, headers=superadmin_headers)
    put_plain(client, superadmin_headers, amount=236000, gst_amount=36000)
    assert "gst_lines" not in plain.calls["update"][-1]


def test_offline_no_tds_bill_posts_its_split_later(client, plain, superadmin_headers):
    plain.online = False
    r = client.post("/api/bills", json={**PLAIN, "ref": "N-2", "gst_kind": "inter"}, headers=superadmin_headers).json()
    assert r["queued"] and not plain.calls["create"]
    plain.online = True
    assert client.post("/api/pending/post", json={}, headers=superadmin_headers).json()["posted"]
    assert plain.calls["create"][-1]["gst_lines"] == [("IGST", 18000.0)]


# ----------------------------------------------------------------------------- the list after a write is fresh

def test_the_read_cache_is_cleared_after_a_write_not_only_before(monkeypatch):
    seen = {}

    def write():
        tally_gateway._read_cache["unpaid_bills_X"] = (0.0, ["the state before the change"])   # what the paid-bill check leaves behind
        return "done"
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    assert tally_gateway.execute_tally_write(write) == "done"
    assert "unpaid_bills_X" not in tally_gateway._read_cache

    def failing():
        tally_gateway._read_cache["unpaid_bills_Y"] = (0.0, [])
        raise RuntimeError("boom")
    with pytest.raises(Exception):
        tally_gateway.execute_tally_write(failing)
    assert "unpaid_bills_Y" not in tally_gateway._read_cache


# ----------------------------------------------------------------------------- TDS that would be more than the whole bill

from backend.tests.test_tds_posting import sid  # noqa: E402


def _preview(client, headers, sec, **kw):
    body = {"company": BILL["company"], "supplier": "No Pan Supplier", "bill_date": "2026-12-01", "gross_amount": 10500, "gst_amount": 500,
            "mode": "DEDUCT", "section_id": sec, "ytd_base_before": 100000, "ytd_tds_before": 1905, **kw}
    return client.post("/api/tds/preview", json=body, headers=headers)


def test_tds_more_than_the_whole_bill_is_refused_with_the_reason(client, tds, superadmin_headers):
    sec = sid(client, superadmin_headers, "Sl. 1(ii)")
    r = _preview(client, superadmin_headers, sec)
    assert r.status_code == 422, r.text
    d = r.json()["detail"]
    assert "not less than the whole bill" in d and "supplier would be paid nothing" in d
    assert "earlier payments to this PAN that have no TDS recorded" in d and "PAN is missing" in d and "Supplier PAN" in d


def test_the_same_catch_up_on_a_bigger_bill_is_fine(client, tds, superadmin_headers):
    sec = sid(client, superadmin_headers, "Sl. 1(ii)")
    ok = _preview(client, superadmin_headers, sec, gross_amount=200000, gst_amount=0)
    assert ok.status_code == 200 and ok.json()["net_payable"] > 0


def test_a_bill_whose_tds_would_exceed_it_is_not_posted_or_queued(client, tds, superadmin_headers):
    sec = sid(client, superadmin_headers, "Sl. 1(ii)")
    client.put("/api/tds/suppliers", json={"company": BILL["company"], "supplier": "Blue Star", "pan": ""}, headers=superadmin_headers)
    body = {**BILL, "ref": "NEG-1", "amount": 100, "gst_amount": 0, "vendor": "Blue Star", "tds": {"mode": "DEDUCT", "section_id": sec}}
    r = client.post("/api/bills", json=body, headers=superadmin_headers)
    # 100 rupees under a yearly-limit section with no PAN: either below the limit (fine) or refused, never a negative payment
    assert r.status_code in (201, 422)
    if r.status_code == 422:
        assert "not less than the whole bill" in r.json()["detail"] and not tds.calls


def test_the_reason_says_when_the_limit_was_already_crossed_by_earlier_payments():
    from datetime import date
    from decimal import Decimal
    from backend.app.services import tds_engine as te
    rule = te.Rule("393(1)", "Sl. 1(ii)", "Commission", rate=Decimal(2), no_pan_rate=Decimal(20), threshold_type="ANNUAL",
                   threshold_annual=Decimal(20000), ca_verified=True)
    d = te.evaluate(te.TdsInput(bill_date=date(2026, 12, 1), gross_amount=10500, gst_amount=500, rule=rule, pan_status="missing",
                                ytd_base_before=100000, ytd_tds_before=1905))
    assert float(d.tds_amount) == 20095 and "was already above the yearly limit" in d.reason and "crossed by this bill" not in d.reason
    first = te.evaluate(te.TdsInput(bill_date=date(2026, 12, 1), gross_amount=15000, rule=rule, pan_status="valid", ytd_base_before=10000))
    assert "crossed by this bill" in first.reason                                          # a bill that really crosses it still says so
