"""TDS year totals (phase 4): a PAN's totals from Tally's vouchers together with the register, and the fallback to the
register alone when Tally cannot be read."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date

import pytest
from fastapi import HTTPException

from backend.app.models import TdsEntry, User, VendorTaxProfile
from backend.app.services import tally_gateway, tds_master, tds_register, tds_totals
from backend.tests.test_tds_posting import GST_BILL, add, contractor, env, live, sid, tds  # noqa: F401  (fixtures + helpers)
from src import tally_service

CO = "QA_Company_A"
ORIGINAL_FETCH = tally_gateway.fetch_supplier_vouchers_for_tds          # the real one, before the test-wide offline stub
TODAY = date(2026, 11, 26)


def tx(ref, d, amount, *, name="Blue Star", tag=None, tds_amt=0.0, narration=None, **flags):
    """A supplier voucher as tally_service._party_transactions returns it."""
    narr = narration if narration is not None else (f"Bill from {name} [{tag}]" if tag else "Entered in Tally")
    ledgers = [["Housekeeping", -(amount + tds_amt)], [name, amount]] + ([["TDS Payable - X", tds_amt]] if tds_amt else [])
    return {"is_note": False, "is_opening": False, "date": d, "type": "Journal", "voucher_no": "9", "ref": ref, "ledgers": [n for n, _ in ledgers],
            "ledger_amounts": ledgers, "narration": narr, "bill_amount": amount, "paid_amount": 0.0,
            "allocations": [{"name": ref, "type": "New Ref", "amount": amount}], **flags}


@pytest.fixture
def tally(monkeypatch):
    """Tally returns what the test puts in `.vouchers` (supplier name -> vouchers); `.asked` records the names requested."""
    box = type("Box", (), {"vouchers": {}, "asked": [], "fail": None})()

    def fetch(company, names):
        box.asked.append((company, list(names)))
        if box.fail:
            raise box.fail
        return {n: list(box.vouchers.get(n, [])) for n in names}
    monkeypatch.setattr(tally_gateway, "fetch_supplier_vouchers_for_tds", fetch)
    return box


def preview(client, headers, **kw):
    body = {"company": CO, "supplier": "Blue Star", "bill_date": "2026-11-26", "gross_amount": 40000, "gst_amount": 0,
            "section_id": kw.pop("section_id"), **kw}
    r = client.post("/api/tds/preview", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ----------------------------------------------------------------------------- bills entered directly in Tally

def test_bills_entered_directly_in_tally_count_toward_the_year(client, tds, tally, superadmin_headers):
    tally.vouchers["Blue Star"] = [tx("A-1", "20260515", 20000), tx("A-2", "20260920", 60000)]
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 80000 and d["tds_amount"] == 2400 and d["catch_up_amount"] == 1600           # 2% of 1,20,000, none deducted yet
    assert d["incomplete_check"] is False and d["ytd_detail"]["source"] == "tally+register" and d["ytd_detail"]["tally_read"] is True
    assert [x["ref"] for x in d["ytd_detail"]["external"]] == ["A-1", "A-2"]
    assert any("2 bill(s) of this PAN" in w and "entered directly in Tally" in w and "GST" in w for w in d["warnings"])
    assert not any("could not be read" in w or "only bills entered through TallyFlow" in w for w in d["warnings"])


def test_tds_already_credited_in_a_tally_voucher_is_counted_as_deducted(client, tds, tally, superadmin_headers):
    tally.vouchers["Blue Star"] = [tx("B-1", "20260601", 49000, tds_amt=1000)]                             # base 50,000, 1,000 deducted
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"), gross_amount=60000)
    assert d["ytd_before"] == 50000 and d["tds_amount"] == 1200                                            # 2% of 1,10,000 = 2,200, less 1,000
    assert d["ytd_detail"]["external"][0]["tds"] == 1000 and d["ytd_detail"]["external"][0]["amount"] == 50000


def test_only_vouchers_of_this_tax_year_that_are_bills_count(client, tds, tally, superadmin_headers):
    tally.vouchers["Blue Star"] = [
        tx("OLD", "20260331", 90000), tx("NEXT", "20270401", 90000),                                       # the day before / after the year
        tx("FIRST", "20260401", 1000), tx("LAST", "20270331", 2000),                                       # both ends are in
        tx("OPEN", "20260101", 50000, is_opening=True), tx("NOTE", "20260801", 7000, is_note=True),
        {**tx("PAY", "20260801", 0), "bill_amount": 0.0, "paid_amount": 5000.0},                           # a payment is not a bill
        tx("BADDATE", "", 9000), tx("BADDATE2", "2026-08-01", 9000),
    ]
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 3000 and sorted(x["ref"] for x in d["ytd_detail"]["external"]) == ["FIRST", "LAST"]


def test_tax_year_follows_the_bill_date(client, tds, tally, superadmin_headers):
    tally.vouchers["Blue Star"] = [tx("Y1", "20260215", 40000), tx("Y2", "20260615", 25000)]
    sec = sid(client, superadmin_headers, "Sl. 6(i)(b)")
    assert preview(client, superadmin_headers, section_id=sec, bill_date="2026-03-10")["ytd_before"] == 40000       # tax year 2025-26
    assert preview(client, superadmin_headers, section_id=sec, bill_date="2026-04-10")["ytd_before"] == 25000       # tax year 2026-27


# ----------------------------------------------------------------------------- matching with TallyFlow's own records

def post_bill(client, headers, ref, amount, gst=0, **kw):
    r = add(client, headers, bill={"ref": ref, "amount": amount, "gst_amount": gst, **kw.pop("bill", {})}, tds=contractor(client, headers, **kw))
    assert r.status_code == 201, r.text
    return r.json()


def test_a_tallyflow_bill_is_counted_once_from_its_record_not_twice(client, tds, tally, superadmin_headers):
    r = post_bill(client, superadmin_headers, "M-1", 118000, 18000)                                         # record: base 1,00,000, TDS 2,000
    tally.vouchers["Blue Star"] = [tx("M-1", "20261101", 116000, tag=r["tally_id"])]                        # Tally: supplier credited net
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"), gross_amount=50000)
    assert d["ytd_before"] == 100000 and d["ytd_detail"]["external"] == [] and d["ytd_detail"]["register_counted"] == 1
    assert d["tds_amount"] == 1000 and d["incomplete_check"] is False                                      # 2% of 1,50,000 = 3,000, less 2,000


def test_a_voucher_without_its_tag_is_matched_by_supplier_and_bill_number(client, tds, tally, superadmin_headers):
    post_bill(client, superadmin_headers, "M-2", 118000, 18000)
    tally.vouchers["Blue Star"] = [tx("m-2 ", "20261101", 116000, narration="narration edited in Tally")]   # case and spaces ignored
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 100000 and d["ytd_detail"]["external"] == []


def test_a_record_whose_bill_was_deleted_in_tally_is_not_counted(client, tds, tally, superadmin_headers):
    post_bill(client, superadmin_headers, "M-3", 118000, 18000)
    tally.vouchers["Blue Star"] = []                                                                        # gone from Tally
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 0 and d["ytd_detail"]["missing"] == [{"ref": "M-3", "amount": 100000}]
    assert any("no matching bill in Tally" in w and "#M-3" in w for w in d["warnings"])


def test_a_bill_saved_offline_counts_even_though_tally_does_not_have_it_yet(client, tds, tally, superadmin_headers):
    tds.online = False
    post_bill(client, superadmin_headers, "Q-1", 70000)
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 70000 and d["ytd_detail"]["missing"] == [] and d["ytd_detail"]["register_counted"] == 1


def test_the_bill_being_edited_is_not_counted_against_itself(client, tds, tally, superadmin_headers, TestingSessionLocal):
    r = post_bill(client, superadmin_headers, "E-1", 70000)
    tally.vouchers["Blue Star"] = [tx("E-1", "20261101", 68600, tag=r["tally_id"], tds_amt=0)]
    entry_id = live(TestingSessionLocal)[0]["id"]
    sec = sid(client, superadmin_headers, "Sl. 6(i)(b)")
    assert preview(client, superadmin_headers, section_id=sec)["ytd_before"] == 70000
    d = preview(client, superadmin_headers, section_id=sec, exclude_entry_ids=[entry_id])
    assert d["ytd_before"] == 0 and d["ytd_detail"]["external"] == []                                       # its voucher is not "an outside bill" either


def test_a_bill_under_another_section_counts_toward_neither_totals_nor_outside_bills(client, tds, tally, superadmin_headers):
    prof = {"mode": "DEDUCT", "section_id": sid(client, superadmin_headers, "Sl. 6(iii)(b)")}
    r = add(client, superadmin_headers, bill={"ref": "S-1", "amount": 80000, "gst_amount": 0}, tds=prof).json()
    tally.vouchers["Blue Star"] = [tx("S-1", "20261101", 72000, tag=r["tally_id"])]
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))     # contractor now
    assert d["ytd_before"] == 0 and d["ytd_detail"]["external"] == [] and d["ytd_detail"]["register_counted"] == 0


def test_exempt_records_do_not_count_but_their_vouchers_are_not_outside_bills(client, tds, tally, superadmin_headers):
    ex = {"mode": "EXEMPT", "section_id": sid(client, superadmin_headers, "393(4) Sl. 9", "EXEMPT")}
    r = add(client, superadmin_headers, bill={"ref": "X-1", "amount": 90000, "gst_amount": 0}, tds=ex).json()
    tally.vouchers["Blue Star"] = [tx("X-1", "20261101", 90000, tag=r["tally_id"])]
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 0 and d["ytd_detail"]["external"] == []


def test_a_tagged_bill_with_no_tds_record_counts_as_an_outside_bill(client, tds, tally, superadmin_headers):
    tally.vouchers["Blue Star"] = [tx("L-1", "20260901", 50000, tag="TF-DEADBEEF")]                         # posted before TDS was switched on
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 50000 and len(d["ytd_detail"]["external"]) == 1


# ----------------------------------------------------------------------------- one PAN, several names

def test_every_supplier_name_with_the_same_pan_is_read_and_added_together(client, tds, tally, superadmin_headers):
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star Old", "pan": "AAACB1234C"}, headers=superadmin_headers)
    tally.vouchers["Blue Star Old"] = [tx("O-1", "20260801", 45000, name="Blue Star Old")]
    tally.vouchers["Blue Star"] = [tx("N-1", "20260901", 30000)]
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert tally.asked[-1][0] == CO and sorted(tally.asked[-1][1]) == ["Blue Star", "Blue Star Old"]
    assert d["ytd_before"] == 75000 and sorted(d["ytd_detail"]["names"]) == ["Blue Star", "Blue Star Old"]


def test_without_a_pan_only_that_supplier_is_read(client, tds, tally, superadmin_headers, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(VendorTaxProfile).delete()
        db.commit()
    tally.vouchers["Blue Star"] = [tx("P-1", "20260801", 33000)]
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(iii)(b)"))
    assert tally.asked[-1][1] == ["Blue Star"] and d["ytd_before"] == 33000 and d["pan_status"] == "missing"


def test_other_companies_are_never_mixed_in(TestingSessionLocal, tally, tds):
    tally.vouchers["Blue Star"] = [tx("C-1", "20260801", 5000)]
    with TestingSessionLocal() as db:
        t = tds_totals.compute(db, "Another Co", "Blue Star", "AAACB1234C", 1, TODAY)
    assert tally.asked[-1][0] == "Another Co" and t.base == 5000 and t.detail["register_counted"] == 0


# ----------------------------------------------------------------------------- Tally cannot be read

@pytest.mark.parametrize("exc,why", [
    (ConnectionError("Tally Prime is offline"), "it is offline"),
    (LookupError("Company 'QA_Company_A' is not open in Tally Prime"), "not open in Tally Prime"),
    (HTTPException(503, "Tally says no"), "Tally says no"),
    (RuntimeError("bad xml"), "bad xml"),
])
def test_when_tally_cannot_be_read_the_register_is_used_and_the_answer_says_so(client, tds, tally, superadmin_headers, exc, why):
    r = post_bill(client, superadmin_headers, "F-1", 70000)
    assert r["tds"]["tds_amount"] == 1400
    tally.fail = exc
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"))
    assert d["ytd_before"] == 70000 and d["incomplete_check"] is True                                      # the register still counts TallyFlow's own bills
    assert d["ytd_detail"] == {**d["ytd_detail"], "source": "register", "tally_read": False} and why in d["ytd_detail"]["reason"]
    assert any("could not be read" in w and "only bills entered through TallyFlow" in w and why in w for w in d["warnings"])


def test_an_incomplete_check_is_saved_with_the_bill_and_a_complete_one_is_not(client, tds, tally, superadmin_headers, TestingSessionLocal):
    tally.fail = ConnectionError("down")
    post_bill(client, superadmin_headers, "I-1", 70000)
    tally.fail = None
    tally.vouchers["Blue Star"] = []
    rows = live(TestingSessionLocal)
    assert rows[0]["incomplete_check"] is True
    r = add(client, superadmin_headers, bill={"ref": "I-3", "amount": 20000, "gst_amount": 0}, tds=contractor(client, superadmin_headers))
    assert r.status_code == 201
    last = live(TestingSessionLocal, invoice_no="I-3")[0]
    assert last["incomplete_check"] is False and last["ytd_before"] == 0                                    # I-1's voucher is "missing" in this fake Tally
    with TestingSessionLocal() as db:
        import json
        snap = json.loads(db.query(TdsEntry).filter(TdsEntry.invoice_no == "I-3").first().snapshot)
    assert snap["ytd_detail"]["tally_read"] is True and snap["ytd_detail"]["missing"][0]["ref"] == "I-1"


def test_a_posted_bill_uses_the_totals_from_tally(client, tds, tally, superadmin_headers, TestingSessionLocal):
    tally.vouchers["Blue Star"] = [tx("T-OUT", "20260601", 80000)]                                          # entered directly in Tally
    r = add(client, superadmin_headers, bill={"ref": "T-NEW", "amount": 50000, "gst_amount": 0}, tds=contractor(client, superadmin_headers)).json()
    assert r["tds"]["tds_amount"] == 2600                                                                  # 2% of 1,30,000
    assert tds.calls[-1]["tds_amount"] == 2600
    e = live(TestingSessionLocal, invoice_no="T-NEW")[0]
    assert e["ytd_before"] == 80000 and e["ytd_after"] == 130000 and e["incomplete_check"] is False and e["tds_ytd_after"] == 2600


# ----------------------------------------------------------------------------- rent: the month

def test_rent_month_totals_use_only_that_calendar_month(client, tds, tally, superadmin_headers):
    tally.vouchers["Blue Star"] = [tx("R-OCT", "20261015", 45000), tx("R-NOV", "20261105", 30000)]
    rent = sid(client, superadmin_headers, "Sl. 2(ii)(b)")
    d = preview(client, superadmin_headers, section_id=rent, gross_amount=21000)
    assert d["outcome"] == "DEDUCTED" and d["taxable_base"] == 51000 and d["tds_amount"] == 5100              # November: 30,000 + 21,000 > 50,000
    assert preview(client, superadmin_headers, section_id=rent, gross_amount=19000)["outcome"] == "BELOW_THRESHOLD"


# ----------------------------------------------------------------------------- pieces

def test_tds_credit_counts_tds_ledgers_on_the_credit_side_only():
    t = {"ledger_amounts": [["Housekeeping", -100000.0], ["TDS Services Ltd", 98000.0], ["TDS Payable - X", 1500.0], ["Interest TDS", 500.0],
                            ["TDS Refund", -300.0], ["Bank", 0.0]]}
    assert tds_totals.tds_credit(t, "TDS Services Ltd") == 2000.0          # the supplier's own name contains 'tds' but is not tax
    assert tds_totals.tds_credit({}, "x") == 0 and tds_totals.tds_credit({"ledger_amounts": None}, "x") == 0


def test_tax_year_window():
    assert tds_totals.tax_year_window(date(2026, 4, 1)) == ("20260401", "20270331")
    assert tds_totals.tax_year_window(date(2027, 3, 31)) == ("20260401", "20270331")
    assert tds_totals.tax_year_window(date(2027, 4, 1)) == ("20270401", "20280331")


def test_party_transactions_now_carry_every_ledger_amount():
    xml = """<ENVELOPE><BODY><DATA><COLLECTION>
      <VOUCHER><DATE>20261101</DATE><VOUCHERTYPENAME>Journal</VOUCHERTYPENAME><VOUCHERNUMBER>4</VOUCHERNUMBER><NARRATION>Bill [TF-0A1B2C3D]</NARRATION>
        <REFERENCE>B-1</REFERENCE>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Housekeeping</LEDGERNAME><AMOUNT>-118000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Blue Star</LEDGERNAME><AMOUNT>116000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
        <ALLLEDGERENTRIES.LIST><LEDGERNAME>TDS Payable - X</LEDGERNAME><AMOUNT>2000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
      </VOUCHER></COLLECTION></DATA></BODY></ENVELOPE>"""
    (row,) = tally_service._party_transactions(ET.fromstring(xml), {"blue star"})["blue star"]
    assert row["ledger_amounts"] == [["Housekeeping", -118000.0], ["Blue Star", 116000.0], ["TDS Payable - X", 2000.0]]
    assert row["bill_amount"] == 116000.0 and row["ledgers"] == ["Housekeeping", "Blue Star", "TDS Payable - X"]
    assert tds_totals.tds_credit(row, "Blue Star") == 2000.0
    assert tds_totals.TAG_RE.search(row["narration"]).group(1) == "TF-0A1B2C3D"


def test_the_gateway_read_is_cached_and_cleared_by_writes(monkeypatch):
    calls = []
    monkeypatch.setattr(tally_service, "get_supplier_transactions", lambda **kw: calls.append(kw) or {"Blue Star": []})
    monkeypatch.setattr(tally_gateway, "fetch_supplier_vouchers_for_tds", ORIGINAL_FETCH)
    monkeypatch.setattr(tally_gateway, "is_tally_reachable", lambda: True)
    tally_gateway.clear_read_cache()
    tally_gateway.fetch_supplier_vouchers_for_tds("Co", ["Blue Star"])
    tally_gateway.fetch_supplier_vouchers_for_tds("Co", ["blue star "])                                     # same ledger, asked a little differently
    assert len(calls) == 1
    tally_gateway.fetch_supplier_vouchers_for_tds("Co", ["Blue Star", "Other"])
    assert len(calls) == 2
    tally_gateway.clear_read_cache()
    tally_gateway.fetch_supplier_vouchers_for_tds("Co", ["Blue Star"])
    assert len(calls) == 3


def test_the_totals_are_unchanged_for_a_caller_that_supplies_them(client, tds, tally, superadmin_headers):
    tally.vouchers["Blue Star"] = [tx("Z", "20260601", 999999)]
    d = preview(client, superadmin_headers, section_id=sid(client, superadmin_headers, "Sl. 6(i)(b)"), ytd_base_before=10000, ytd_tds_before=0)
    assert d["ytd_before"] == 10000 and d["ytd_detail"] is None and tally.asked == []                       # Tally is not even asked
