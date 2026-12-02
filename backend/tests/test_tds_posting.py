"""TDS on supplier bills (phase 3): the Tally voucher, the register, edit / delete, the offline queue and the audit trail.
Tally is faked (see test_voucher_folders.env)."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from decimal import Decimal

import pytest

from backend.app.models import AppSetting, TdsEntry, TdsSection, User, VendorTaxProfile, VoucherRecord
from backend.app.routers import bills as bills_router
from backend.app.services import tally_gateway, tds_master, tds_register, voucher_folders
from backend.tests.test_voucher_folders import BILL, env  # noqa: F401  (fixture)
from src import tally_service

CO = "QA_Company_A"
GST_BILL = {**BILL, "ref": "T-1", "amount": 118000, "gst_amount": 18000, "item": "Housekeeping"}


# ----------------------------------------------------------------------------- the Tally voucher

@pytest.fixture
def xml(monkeypatch):
    sent, ledgers = [], []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None: True)
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda c, n, g, h=None, p=None, billwise=None: ledgers.append((n, g)))
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    monkeypatch.setattr(tally_service, "append_bill_to_excel", lambda **k: None, raising=False)
    monkeypatch.setattr(tally_service, "log_ui_voucher", lambda *a, **k: None)
    return sent, ledgers


def voucher_of(sent):
    return ET.fromstring([x for x in sent if b"<VOUCHER" in x][-1])


def entries(v):
    return [(e.findtext("LEDGERNAME"), e.findtext("ISDEEMEDPOSITIVE"), Decimal(e.findtext("AMOUNT"))) for e in v.findall(".//ALLLEDGERENTRIES.LIST")]


def post(**kw):
    return tally_service.post_single_bill("PK", "2026-11-01", "Blue Star", item_name="Housekeeping", amount=118000, invoice_no="B-1", **kw)


def test_voucher_without_tds_is_exactly_what_it_was(xml):
    sent, ledgers = xml
    post()
    plain = sent[-1]
    post(tds_ledger="", tds_amount=0)
    post(tds_ledger="TDS Payable - X", tds_amount=0)                                   # a ledger but no tax: still nothing added
    assert sent[-2] == plain and sent[-1] == plain
    assert entries(voucher_of(sent)) == [("Housekeeping", "Yes", Decimal("-118000.00")), ("Blue Star", "No", Decimal("118000.00"))]
    assert ("TDS Payable - X", "Duties & Taxes") not in ledgers


def test_voucher_with_tds_credits_the_supplier_net_and_the_tds_ledger(xml):
    sent, ledgers = xml
    post(tds_ledger="TDS Payable - 393(1) Sl. 6(i)(b)", tds_amount=2000)
    v = voucher_of(sent)
    assert entries(v) == [("Housekeeping", "Yes", Decimal("-118000.00")), ("Blue Star", "No", Decimal("116000.00")),
                          ("TDS Payable - 393(1) Sl. 6(i)(b)", "No", Decimal("2000.00"))]
    assert sum(a for _, _, a in entries(v)) == Decimal("-118000.00") + Decimal("116000.00") + Decimal("2000.00") == 0        # balanced
    assert v.find(".//BILLALLOCATIONS.LIST/AMOUNT").text == "116000.00"                                                    # bill-wise = net
    assert v.find(".//BILLALLOCATIONS.LIST/NAME").text == "B-1"
    assert ("TDS Payable - 393(1) Sl. 6(i)(b)", "Duties & Taxes") in ledgers                                              # created if new


def test_gross_up_supplier_gets_everything_and_the_item_carries_the_tax(xml):
    sent, _ = xml
    post(tds_ledger="TDS Payable - T", tds_amount=2000, tds_gross_up=True)
    v = voucher_of(sent)
    assert entries(v) == [("Housekeeping", "Yes", Decimal("-120000.00")), ("Blue Star", "No", Decimal("118000.00")), ("TDS Payable - T", "No", Decimal("2000.00"))]
    assert sum(a for _, _, a in entries(v)) == 0 and v.find(".//BILLALLOCATIONS.LIST/AMOUNT").text == "118000.00"


@pytest.mark.parametrize("kw,msg", [
    ({"tds_ledger": "L", "tds_amount": 118000}, "less than the bill amount"), ({"tds_ledger": "L", "tds_amount": 200000}, "less than the bill amount"),
    ({"tds_ledger": "L", "tds_amount": -5}, "less than the bill amount"), ({"tds_ledger": " ", "tds_amount": 100}, "No TDS Payable ledger"),
])
def test_impossible_tds_is_refused_before_anything_is_sent(xml, kw, msg):
    sent, ledgers = xml
    res = post(**kw)
    assert res["success"] is False and msg in res["message"] and not sent and not ledgers


def test_special_characters_in_the_ledger_name_are_escaped(xml):
    sent, _ = xml
    post(tds_ledger="TDS Payable - A & B <x>", tds_amount=10)
    assert entries(voucher_of(sent))[-1][0] == "TDS Payable - A & B <x>"


def test_edit_reposts_with_the_new_tds(monkeypatch, xml):
    sent, _ = xml
    monkeypatch.setattr(tally_service, "delete_single_voucher", lambda **k: {"deleted": 1})
    ok, _msg = tally_service.update_bill_record("PK", "B-1", "20261101", "1", "Blue Star", "Housekeeping", "Indirect Expenses", 59000,
                                                "2026-11-01", new_bill_ref="B-1", tds_ledger="TDS Payable - T", tds_amount=1000)
    assert ok and entries(voucher_of(sent))[1][2] == Decimal("58000.00") and entries(voucher_of(sent))[2][2] == Decimal("1000.00")


# ----------------------------------------------------------------------------- the register through Add Bill

@pytest.fixture
def tds(env, TestingSessionLocal, client, superadmin_headers, monkeypatch):  # noqa: F811
    with TestingSessionLocal() as db:
        db.query(TdsEntry).delete()
        db.query(VendorTaxProfile).delete()
        db.query(TdsSection).filter((TdsSection.is_custom == 1) | TdsSection.updated_by.isnot(None)).delete(synchronize_session=False)
        db.commit()
        tds_master.seed_missing(db)
        admin = db.query(User).filter(User.username == "superadmin").first()
        tds_master.save_settings(db, CO, {"enabled": True}, admin)
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "pan": "AAACB1234C"}, headers=superadmin_headers)
    calls = []
    inner = bills_router.create_bill_transaction

    def wrap(**kw):
        calls.append(kw)
        return inner(**kw)
    monkeypatch.setattr(bills_router, "create_bill_transaction", wrap)
    monkeypatch.setattr(tally_gateway, "create_bill_transaction", wrap)
    env.calls = calls
    yield env
    with TestingSessionLocal() as db:
        db.query(TdsEntry).delete()
        db.query(VendorTaxProfile).delete()
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.query(TdsSection).filter((TdsSection.is_custom == 1) | TdsSection.updated_by.isnot(None)).delete(synchronize_session=False)
        db.commit()


def sid(client, headers, serial, schedule="393(1)"):
    return next(s["id"] for s in client.get("/api/tds/sections?include_hidden=true", headers=headers).json()["sections"]
                if s["serial"] == serial and s["schedule"] == schedule)


def contractor(client, headers, **kw):
    return {"mode": "DEDUCT", "section_id": sid(client, headers, "Sl. 6(i)(b)"), **kw}


def add(client, headers, bill=None, **kw):
    return client.post("/api/bills", json={**GST_BILL, **(bill or {}), **kw}, headers=headers)


def live(TestingSessionLocal, **flt):
    with TestingSessionLocal() as db:
        q = db.query(TdsEntry)
        for k, v in flt.items():
            q = q.filter(getattr(TdsEntry, k) == v)
        return [tds_register.to_dict(e) for e in q.order_by(TdsEntry.created_at, TdsEntry.id).all()]


def test_with_tds_off_nothing_changes_and_a_tds_choice_is_refused(client, env, superadmin_headers, TestingSessionLocal):  # noqa: F811
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.commit()
    r = client.post("/api/bills", json=BILL, headers=superadmin_headers)
    assert r.status_code == 201 and "tds" not in r.json()
    assert live(TestingSessionLocal) == []
    r = client.post("/api/bills", json={**BILL, "ref": "X-2", "tds": {"mode": "NOT_APPLICABLE", "reference": "no"}}, headers=superadmin_headers)
    assert r.status_code == 409 and "switched off" in r.json()["detail"]


def test_when_tds_is_on_a_choice_is_required(client, tds, superadmin_headers, TestingSessionLocal):
    r = add(client, superadmin_headers)
    assert r.status_code == 422 and "Choose TDS" in r.json()["detail"]
    assert tds.calls == [] and live(TestingSessionLocal) == [] and tds.vouchers == {}


def test_deducted_bill_posts_the_tds_line_and_records_the_decision(client, tds, superadmin_headers, TestingSessionLocal):
    r = add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["tds"]["outcome"] == "DEDUCTED" and body["tds"]["tds_amount"] == 2000 and body["tds"]["net_payable"] == 116000
    call = tds.calls[-1]
    assert (call["tds_amount"], call["tds_gross_up"], call["amount"]) == (2000, False, 118000)
    assert call["tds_ledger"] == "TDS Payable - 393(1) Sl. 6(i)(b)"
    assert "[TDS Rs. 2,000.00 2% u/s" in call["extra_narration"] and "PAN AAACB1234C" in call["extra_narration"]
    (e,) = live(TestingSessionLocal)
    assert (e["status"], e["outcome"], e["tds_amount"], e["net_payable"], e["base_amount"], e["gst_amount"], e["gross_amount"]) == \
        ("posted", "DEDUCTED", 2000, 116000, 100000, 18000, 118000)
    assert e["pan"] == "AAACB1234C" and e["supplier"] == "Blue Star" and e["invoice_no"] == "T-1" and e["tax_year"] == "2026-27"
    assert e["voucher_tag"] == body["tally_id"] and e["vch_no"] == body["voucher_no"] == "1" and e["vch_type"] == "Journal"
    assert "Rs. 1,00,000" in e["reason"] and e["tds_ledger"] == call["tds_ledger"] and e["rate"] == 2 and e["rate_source"] == "master"
    assert e["posted_at"] and e["created_by"] == "superadmin" and e["choice"]["mode"] == "DEDUCT"


def test_below_threshold_bill_has_no_tds_line_but_is_recorded_with_its_reason(client, tds, superadmin_headers, TestingSessionLocal):
    r = add(client, superadmin_headers, bill={"amount": 20000, "gst_amount": 0}, tds=contractor(client, superadmin_headers))
    assert r.status_code == 201
    call = tds.calls[-1]
    assert "tds_amount" not in call and "tds_ledger" not in call and "[No TDS: below threshold]" in call["extra_narration"]
    (e,) = live(TestingSessionLocal)
    assert e["outcome"] == "BELOW_THRESHOLD" and e["tds_amount"] == 0 and e["net_payable"] == 20000 and "not more than" in e["reason"]


def test_running_totals_come_from_the_register_and_catch_up_works_end_to_end(client, tds, superadmin_headers, TestingSessionLocal):
    ch = contractor(client, superadmin_headers)
    for n, amt in enumerate((20000, 25000, 20000), 1):
        assert add(client, superadmin_headers, bill={"ref": f"S-{n}", "amount": amt, "gst_amount": 0}, tds=ch).status_code == 201
    r = add(client, superadmin_headers, bill={"ref": "S-4", "amount": 50000, "gst_amount": 0}, tds=ch).json()
    assert r["tds"]["tds_amount"] == 2300
    assert tds.calls[-1]["tds_amount"] == 2300 and tds.calls[-1]["amount"] == 50000                       # Rs. 2,300 off a Rs. 50,000 bill
    rows = live(TestingSessionLocal)
    assert [x["outcome"] for x in rows] == ["BELOW_THRESHOLD"] * 3 + ["DEDUCTED"]
    assert [x["ytd_before"] for x in rows] == [0, 20000, 45000, 65000] and rows[-1]["ytd_after"] == 115000 and rows[-1]["tds_ytd_after"] == 2300
    r5 = add(client, superadmin_headers, bill={"ref": "S-5", "amount": 10000, "gst_amount": 0}, tds=ch).json()
    assert r5["tds"]["tds_amount"] == 200                                                                  # totals now include the 2,300 already deducted


def test_totals_follow_the_pan_not_the_supplier_name(client, tds, superadmin_headers, TestingSessionLocal):
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star Old", "pan": "AAACB1234C"}, headers=superadmin_headers)
    ch = contractor(client, superadmin_headers)
    add(client, superadmin_headers, bill={"ref": "P-1", "amount": 70000, "gst_amount": 0, "vendor": "Blue Star Old"}, tds=ch)        # 70,000: over 30,000, taxed
    r = add(client, superadmin_headers, bill={"ref": "P-2", "amount": 40000, "gst_amount": 0, "vendor": "Blue Star"}, tds=ch).json()
    assert r["tds"]["tds_amount"] == 800 and live(TestingSessionLocal, invoice_no="P-2")[0]["ytd_before"] == 70000                   # cumulative 1,10,000 x 2% - 1,400


def test_other_sections_and_other_companies_do_not_share_totals(client, tds, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, bill={"ref": "O-1", "amount": 70000, "gst_amount": 0}, tds=contractor(client, superadmin_headers))
    prof = {"mode": "DEDUCT", "section_id": sid(client, superadmin_headers, "Sl. 6(iii)(b)")}
    assert live(TestingSessionLocal, invoice_no="O-1")[0]["ytd_after"] == 70000
    r = add(client, superadmin_headers, bill={"ref": "O-2", "amount": 60000, "gst_amount": 0}, tds=prof).json()
    assert live(TestingSessionLocal, invoice_no="O-2")[0]["ytd_before"] == 0 and r["tds"]["tds_amount"] == 6000
    with TestingSessionLocal() as db:
        assert tds_register.register_totals(db, "Another Co", "AAACB1234C", prof["section_id"], "2026-27", "2026-11-01")["base"] == 0


def test_exempt_and_not_applicable_are_recorded_and_post_no_tax(client, tds, superadmin_headers, TestingSessionLocal):
    ex = {"mode": "EXEMPT", "section_id": sid(client, superadmin_headers, "393(4) Sl. 9", "EXEMPT")}
    assert add(client, superadmin_headers, bill={"ref": "E-1"}, tds=ex).status_code == 201
    assert add(client, superadmin_headers, bill={"ref": "E-2"}, tds={"mode": "NOT_APPLICABLE", "reference": "refund of deposit"}).status_code == 201
    assert all("tds_amount" not in c for c in tds.calls)
    rows = {r["invoice_no"]: r for r in live(TestingSessionLocal)}
    assert rows["E-1"]["outcome"] == "EXEMPT" and "393(4) Sl. 9" in rows["E-1"]["reason"] and rows["E-1"]["ytd_after"] == 0
    assert rows["E-2"]["outcome"] == "NOT_APPLICABLE" and "refund of deposit" in rows["E-2"]["reason"] and rows["E-2"]["section_id"] is None
    # exempt bills do not count toward a PAN's running total
    r = add(client, superadmin_headers, bill={"ref": "E-3", "amount": 40000, "gst_amount": 0}, tds=contractor(client, superadmin_headers)).json()
    assert live(TestingSessionLocal, invoice_no="E-3")[0]["ytd_before"] == 0 and r["tds"]["tds_amount"] == 800


def test_gross_up_posts_the_tax_on_top_for_the_company(client, tds, superadmin_headers, TestingSessionLocal):
    r = add(client, superadmin_headers, bill={"ref": "G-1", "amount": 98000, "gst_amount": 0}, tds=contractor(client, superadmin_headers, gross_up=True))
    assert r.status_code == 201, r.text
    call = tds.calls[-1]
    assert call["tds_gross_up"] is True and call["amount"] == 98000 and call["tds_amount"] == 2000.0
    e = live(TestingSessionLocal)[0]
    assert e["gross_up"] and e["base_amount"] == 100000 and e["net_payable"] == 98000                      # supplier gets the full 98,000


def test_override_is_recorded_flagged_and_audited(client, tds, superadmin_headers, TestingSessionLocal):
    r = add(client, superadmin_headers, bill={"ref": "V-1", "amount": 100000, "gst_amount": 0},
            tds=contractor(client, superadmin_headers, rate_override=5, override_reason="agreed with CA"))
    assert r.status_code == 201 and r.json()["tds"]["tds_amount"] == 5000
    e = live(TestingSessionLocal)[0]
    assert e["is_override"] and e["override_reason"] == "agreed with CA" and e["rate"] == 5 and e["rate_source"] == "override"
    logs = client.get("/api/audit/logs?page_size=100", headers=superadmin_headers).json()["items"]
    assert any(x["action"] == "TDS_OVERRIDE" and x["target_ref"] == "V-1" for x in logs)
    assert any(x["action"] == "TDS_DECISION" and x["target_ref"] == "V-1" and "Rs. 5,000.00" in x["diff_summary"] for x in logs)


@pytest.mark.parametrize("tds_body,msg", [
    ({"mode": "DEDUCT"}, "Choose the TDS section"),
    ({"mode": "DEDUCT", "section_id": 999999}, "does not exist"),
    ({"mode": "EXEMPT"}, "Choose the exemption"),
    ({"mode": "NOT_APPLICABLE", "reference": ""}, "reason why TDS does not apply"),
    ({"mode": "DEDUCT", "section_id": "contractor", "rate_override": 5}, "reason for changing the rate"),
    ({"mode": "SOMETHING"}, ""),
])
def test_a_bad_tds_choice_fails_before_anything_is_posted(client, tds, superadmin_headers, TestingSessionLocal, tds_body, msg):
    if tds_body.get("section_id") == "contractor":
        tds_body = {**tds_body, "section_id": sid(client, superadmin_headers, "Sl. 6(i)(b)")}
    r = add(client, superadmin_headers, tds=tds_body)
    assert r.status_code in (404, 422) and msg in json.dumps(r.json())
    assert tds.calls == [] and tds.vouchers == {} and live(TestingSessionLocal) == []


def test_gst_larger_than_the_bill_is_refused(client, tds, superadmin_headers):
    r = add(client, superadmin_headers, bill={"amount": 1000, "gst_amount": 1000}, tds=contractor(client, superadmin_headers))
    assert r.status_code == 422 and "GST" in r.json()["detail"] and tds.calls == []


def test_a_failed_tally_post_leaves_no_register_row(client, tds, superadmin_headers, TestingSessionLocal, monkeypatch):
    monkeypatch.setattr(bills_router, "create_bill_transaction", lambda **kw: (False, "Tally said no"))
    r = add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    assert r.status_code == 400 and live(TestingSessionLocal) == []


def test_if_the_register_cannot_be_written_the_bill_is_still_reported_as_posted(client, tds, superadmin_headers, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(tds_register, "record", boom)
    r = add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    assert r.status_code == 201 and r.json()["success"] is True and "TDS record could not be saved" in r.json()["tds"]["record_error"]


def test_voucher_details_carry_the_tds(client, tds, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    with TestingSessionLocal() as db:
        d = json.loads(db.query(VoucherRecord).filter(VoucherRecord.ref == "T-1").first().details)
    assert d["tds_amount"] == 2000 and d["tds_net"] == 116000 and d["gst"] == 18000 and d["tds_pan"] == "AAACB1234C" and "Contractor" in d["tds_section"]


def test_unpaid_list_shows_what_is_payable_and_the_tds(client, tds, superadmin_headers, monkeypatch):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    monkeypatch.setattr(bills_router, "fetch_unpaid_bills_or_last_known", lambda cos: ([
        {"company": CO, "vendor": "Blue Star", "ref": "T-1", "date": "20261101", "amount": 116000.0, "original_amount": 116000.0, "item": "Housekeeping"},
        {"company": CO, "vendor": "Blue Star", "ref": "ZZ", "date": "20261101", "amount": 500.0, "original_amount": 500.0, "item": "x"}], None))
    items = client.get(f"/api/bills/unpaid?company={CO}", headers=superadmin_headers).json()["items"]
    by = {i["ref"]: i for i in items}
    assert by["T-1"]["amount"] == 116000 and by["T-1"]["gross_amount"] == 118000 and by["T-1"]["tds_amount"] == 2000
    assert by["T-1"]["tds_outcome"] == "DEDUCTED" and "Contractor" in by["T-1"]["tds_section"] and by["T-1"]["gst_amount"] == 18000
    assert by["ZZ"]["gross_amount"] is None and by["ZZ"]["tds_amount"] is None


# ----------------------------------------------------------------------------- offline queue

def test_offline_bill_keeps_its_tds_and_posts_exactly_that_later(client, tds, superadmin_headers, TestingSessionLocal):
    tds.online = False
    r = add(client, superadmin_headers, tds=contractor(client, superadmin_headers)).json()
    assert r["queued"] and r["tds"]["tds_amount"] == 2000 and tds.calls == []
    (e,) = live(TestingSessionLocal)
    assert e["status"] == "pending" and e["pending_id"] == r["pending_id"] and e["tds_amount"] == 2000 and e["vch_no"] is None
    with TestingSessionLocal() as db:
        from backend.app.models import PendingEntry
        p = json.loads(db.get(PendingEntry, r["pending_id"]).payload)
    assert p["tds_posting"]["tds_amount"] == 2000 and p["tds_posting"]["tds_ledger"].startswith("TDS Payable") and "[TDS Rs. 2,000.00" in p["tds_note"]

    unpaid = client.get(f"/api/bills/unpaid?company={CO}", headers=superadmin_headers).json()["items"]
    mine = next(i for i in unpaid if i["ref"] == "T-1")
    assert mine["pending"] and mine["amount"] == 116000 and mine["tds_amount"] == 2000 and mine["gross_amount"] == 118000        # payable after TDS

    tds.online = True
    out = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert out["posted"]
    call = tds.calls[-1]
    assert call["tds_amount"] == 2000 and call["tds_ledger"].startswith("TDS Payable") and call["amount"] == 118000 and "[TDS Rs. 2,000.00" in call["extra_narration"]
    (e,) = live(TestingSessionLocal)
    assert e["status"] == "posted" and e["vch_no"] == "1" and e["posted_at"] and e["voucher_tag"].startswith("TF-")
    assert len(tds.calls) == 1
    client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert len(tds.calls) == 1 and len(live(TestingSessionLocal)) == 1                                                  # never twice


def test_offline_below_threshold_bill_posts_without_a_tds_line(client, tds, superadmin_headers, TestingSessionLocal):
    tds.online = False
    add(client, superadmin_headers, bill={"amount": 20000, "gst_amount": 0}, tds=contractor(client, superadmin_headers))
    tds.online = True
    client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert "tds_amount" not in tds.calls[-1] and live(TestingSessionLocal)[0]["status"] == "posted"


def test_offline_bills_count_toward_the_next_bills_totals(client, tds, superadmin_headers, TestingSessionLocal):
    ch = contractor(client, superadmin_headers)
    tds.online = False
    add(client, superadmin_headers, bill={"ref": "Q-1", "amount": 70000, "gst_amount": 0}, tds=ch)
    r = add(client, superadmin_headers, bill={"ref": "Q-2", "amount": 40000, "gst_amount": 0}, tds=ch).json()
    assert r["tds"]["tds_amount"] == 800 and live(TestingSessionLocal, invoice_no="Q-2")[0]["ytd_before"] == 70000


def test_editing_a_saved_entry_recalculates_its_tds(client, tds, superadmin_headers, TestingSessionLocal):
    tds.online = False
    pid = add(client, superadmin_headers, tds=contractor(client, superadmin_headers)).json()["pending_id"]
    edit = {k: v for k, v in GST_BILL.items() if k not in ("gst_amount",)}
    r = client.put(f"/api/pending/{pid}", json={**edit, "amount": 236000}, headers=superadmin_headers)        # this screen sends no TDS fields
    assert r.status_code == 200, r.text
    rows = live(TestingSessionLocal)
    assert [x["status"] for x in rows] == ["void", "pending"] and rows[1]["supersedes"] == rows[0]["id"]
    assert rows[1]["gross_amount"] == 236000 and rows[1]["gst_amount"] == 18000          # GST kept from the first entry
    assert rows[1]["base_amount"] == 218000 and rows[1]["tds_amount"] == 4360 and rows[0]["void_reason"] == "saved entry edited"
    with TestingSessionLocal() as db:
        from backend.app.models import PendingEntry
        assert json.loads(db.get(PendingEntry, pid).payload)["tds_posting"]["tds_amount"] == 4360
    tds.online = True
    client.post("/api/pending/post", json={}, headers=superadmin_headers)
    assert tds.calls[-1]["tds_amount"] == 4360 and live(TestingSessionLocal)[1]["status"] == "posted"


def test_deleting_a_saved_entry_voids_its_tds_record(client, tds, superadmin_headers, TestingSessionLocal):
    tds.online = False
    pid = add(client, superadmin_headers, tds=contractor(client, superadmin_headers)).json()["pending_id"]
    assert client.delete(f"/api/pending/{pid}", headers=superadmin_headers).status_code == 200
    (e,) = live(TestingSessionLocal)
    assert e["status"] == "void" and "deleted before posting" in e["void_reason"]
    with TestingSessionLocal() as db:
        assert tds_register.register_totals(db, CO, "AAACB1234C", e["section_id"], "2026-27", "2026-11-01")["base"] == 0       # no longer counted


def test_a_bill_saved_before_tds_was_switched_on_still_posts_and_edits_as_before(client, tds, superadmin_headers, TestingSessionLocal):
    with TestingSessionLocal() as db:
        from backend.app.models import PendingEntry
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.commit()
    tds.online = False
    pid = client.post("/api/bills", json=BILL, headers=superadmin_headers).json()["pending_id"]
    with TestingSessionLocal() as db:
        tds_master.save_settings(db, CO, {"enabled": True}, db.query(User).filter(User.username == "superadmin").first())
    assert client.put(f"/api/pending/{pid}", json={**BILL, "amount": 16000}, headers=superadmin_headers).status_code == 200
    tds.online = True
    assert client.post("/api/pending/post", json={}, headers=superadmin_headers).json()["posted"]
    assert "tds_amount" not in tds.calls[-1] and live(TestingSessionLocal) == []


# ----------------------------------------------------------------------------- edit and delete of a posted bill

OPEN = {"company": CO, "vendor": "Blue Star", "ref": "T-1", "date": "2026-11-01", "amount": 116000.0, "item": "Housekeeping", "master_id": "1"}


@pytest.fixture
def edits(tds, monkeypatch):
    calls = {"update": [], "delete": []}
    monkeypatch.setattr(bills_router, "open_bill_for_change", lambda c, r, a, v=None: OPEN)
    monkeypatch.setattr(bills_router, "update_bill_transaction", lambda **kw: calls["update"].append(kw) or (True, "updated"))
    monkeypatch.setattr(bills_router, "delete_bill_transaction", lambda **kw: calls["delete"].append(kw) or (True, "deleted"))
    return calls


def put(client, headers, **kw):
    body = {"company": CO, "vendor": "Blue Star", "date": "2026-11-01", "item": "Housekeeping", "group": "Fixed Assets", "amount": 118000, **kw}
    return client.put("/api/bills/T-1", json=body, headers=headers)


def test_editing_a_bill_keeps_its_tds_choice_and_recalculates(client, edits, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    r = put(client, superadmin_headers, amount=236000, gst_amount=36000)
    assert r.status_code == 200, r.text
    u = edits["update"][-1]
    assert u["tds_amount"] == 4000 and u["tds_ledger"].startswith("TDS Payable") and u["amount"] == 236000
    rows = live(TestingSessionLocal)
    assert [x["status"] for x in rows] == ["void", "posted"] and rows[1]["supersedes"] == rows[0]["id"] and rows[0]["void_reason"] == "bill edited"
    assert rows[1]["tds_amount"] == 4000 and rows[1]["base_amount"] == 200000 and rows[1]["vch_no"]
    assert r.json()["tds"]["tds_amount"] == 4000


def test_edit_without_gst_keeps_the_earlier_gst(client, edits, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    put(client, superadmin_headers, amount=138000)                                                                    # GST stays 18,000: base 1,20,000
    assert edits["update"][-1]["tds_amount"] == 2400 and live(TestingSessionLocal)[-1]["gst_amount"] == 18000


def test_the_edited_bills_own_earlier_row_is_not_counted_twice(client, edits, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, bill={"amount": 70000, "gst_amount": 0}, tds=contractor(client, superadmin_headers))       # taxed: 1,400
    put(client, superadmin_headers, amount=70000, gst_amount=0)
    rows = live(TestingSessionLocal)
    assert rows[-1]["ytd_before"] == 0 and rows[-1]["tds_amount"] == 1400                                                 # not 70,000 + 70,000


def test_a_new_choice_on_edit_replaces_the_old_one(client, edits, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    put(client, superadmin_headers, tds={"mode": "NOT_APPLICABLE", "reference": "booked to the wrong supplier"})
    assert "tds_amount" not in edits["update"][-1]
    rows = live(TestingSessionLocal)
    assert rows[-1]["outcome"] == "NOT_APPLICABLE" and rows[0]["status"] == "void"


def test_a_bill_without_a_tds_record_can_still_be_edited_as_before(client, edits, superadmin_headers, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.commit()
    client.post("/api/bills", json={**BILL, "ref": "T-1"}, headers=superadmin_headers)
    with TestingSessionLocal() as db:
        tds_master.save_settings(db, CO, {"enabled": True}, db.query(User).filter(User.username == "superadmin").first())
    assert put(client, superadmin_headers, amount=20000).status_code == 200
    assert "tds_amount" not in edits["update"][-1] and live(TestingSessionLocal) == []


def test_editing_a_bill_with_tds_while_tds_is_off_is_refused(client, edits, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.commit()
    r = put(client, superadmin_headers, amount=200000)
    assert r.status_code == 409 and "TDS record" in r.json()["detail"] and edits["update"] == []


def test_a_failed_edit_keeps_the_old_record(client, edits, superadmin_headers, TestingSessionLocal, monkeypatch):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    monkeypatch.setattr(bills_router, "update_bill_transaction", lambda **kw: (False, "Tally refused"))
    assert put(client, superadmin_headers, amount=236000, gst_amount=36000).status_code == 400
    rows = live(TestingSessionLocal)
    assert len(rows) == 1 and rows[0]["status"] == "posted" and rows[0]["tds_amount"] == 2000


def test_deleting_a_bill_voids_its_tds_record(client, edits, superadmin_headers, TestingSessionLocal):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    r = client.request("DELETE", "/api/bills/T-1", json={"company": CO, "reason": "entered twice"}, headers=superadmin_headers)
    assert r.status_code == 200
    (e,) = live(TestingSessionLocal)
    assert e["status"] == "void" and "bill deleted (entered twice)" in e["void_reason"] and e["voided_by"] == "superadmin"
    logs = client.get("/api/audit/logs?page_size=100", headers=superadmin_headers).json()["items"]
    assert any(x["action"] == "TDS_VOID" and x["target_ref"] == "T-1" for x in logs)
    with TestingSessionLocal() as db:
        assert tds_register.register_totals(db, CO, "AAACB1234C", e["section_id"], "2026-27", "2026-11-01")["base"] == 0


def test_a_refused_delete_keeps_the_record(client, edits, superadmin_headers, TestingSessionLocal, monkeypatch):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    monkeypatch.setattr(bills_router, "delete_bill_transaction", lambda **kw: (False, "Bill is paid"))
    assert client.request("DELETE", "/api/bills/T-1", json={"company": CO, "reason": "entered twice"}, headers=superadmin_headers).status_code == 409
    assert live(TestingSessionLocal)[0]["status"] == "posted"


def test_the_entry_of_a_bill_can_be_read_for_the_edit_screen(client, edits, superadmin_headers):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    e = client.get(f"/api/tds/entries/by-bill?company={CO}&ref=T-1&vendor=Blue Star", headers=superadmin_headers).json()["entry"]
    assert e["tds_amount"] == 2000 and e["gst_amount"] == 18000 and e["gross_amount"] == 118000 and e["choice"]["mode"] == "DEDUCT"
    assert client.get(f"/api/tds/entries/by-bill?company={CO}&ref=NOPE", headers=superadmin_headers).json()["entry"] is None


def test_voided_rows_never_come_back_as_the_live_entry(client, edits, superadmin_headers):
    add(client, superadmin_headers, tds=contractor(client, superadmin_headers))
    client.request("DELETE", "/api/bills/T-1", json={"company": CO, "reason": "entered twice"}, headers=superadmin_headers)
    assert client.get(f"/api/tds/entries/by-bill?company={CO}&ref=T-1", headers=superadmin_headers).json()["entry"] is None


def test_company_scope_and_permissions_still_apply(client, tds, customer_a_headers, customer_b_headers, superadmin_headers):
    assert client.post("/api/bills", json={**GST_BILL, "tds": contractor(client, superadmin_headers)}, headers=customer_b_headers).status_code == 403
    assert client.post("/api/bills", json={**GST_BILL, "company": "Other_Co", "tds": contractor(client, superadmin_headers)},
                       headers=customer_a_headers).status_code == 403
    r = client.post("/api/bills", json={**GST_BILL, "tds": contractor(client, superadmin_headers)}, headers=customer_a_headers)
    assert r.status_code == 201 and r.json()["tds"]["tds_amount"] == 2000
