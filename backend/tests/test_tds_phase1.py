"""TDS module, phase 1: PAN checks, the seeded master, the per-company switch and supplier tax profiles."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from fastapi import HTTPException

from backend.app.models import AppSetting, TdsSection, User, VendorTaxProfile
from backend.app.services import tds_master, tds_pan, tds_seed
from src import tally_service

CO = "QA_Company_A"


@pytest.fixture
def seeded(TestingSessionLocal):
    with TestingSessionLocal() as db:
        tds_master.seed_missing(db)
        db.query(VendorTaxProfile).delete()
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        db.commit()
    yield
    with TestingSessionLocal() as db:
        db.query(VendorTaxProfile).delete()
        db.query(AppSetting).filter(AppSetting.key.like("tds|%")).delete(synchronize_session=False)
        # custom rows and every edited built-in row go; the next test re-seeds the edited ones
        db.query(TdsSection).filter((TdsSection.is_custom == 1) | TdsSection.updated_by.isnot(None)).delete(synchronize_session=False)
        db.commit()


# ----------------------------------------------------------------------------- PAN

@pytest.mark.parametrize("pan,status,deductee", [
    ("ABCPE1234F", "valid", "INDIVIDUAL_HUF"),
    ("abcpe1234f", "valid", "INDIVIDUAL_HUF"),          # case-insensitive
    (" AAACA 1234-B ", "valid", "COMPANY_FIRM_OTHER"),   # spaces and dashes ignored
    ("AAAHA1234B", "valid", "INDIVIDUAL_HUF"),          # H = HUF
    ("AAAFA1234B", "valid", "COMPANY_FIRM_OTHER"),      # F = firm
    ("", "missing", None),
    (None, "missing", None),
    ("ABCDE1234", "invalid", None),                      # 9 characters
    ("ABCDE12345F", "invalid", None),                    # 11 characters
    ("ABCXE1234F", "invalid", None),                     # 4th letter X is not a holder type
    ("12345ABCDE", "invalid", None),
    ("ABCPE12345", "invalid", None),
])
def test_pan_check(pan, status, deductee):
    r = tds_pan.check(pan)
    assert r["status"] == status and r["deductee_type"] == deductee
    assert r["message"]
    if status == "valid":
        assert r["pan"] == tds_pan.normalize(pan) and len(r["pan"]) == 10 and r["holder"]


# ----------------------------------------------------------------------------- seed

def test_seed_rows_are_complete_and_consistent():
    rows = tds_seed.rows()
    keys = [r["seed_key"] for r in rows]
    assert len(keys) == len(set(keys)), "duplicate seed keys"
    by = {}
    for r in rows:
        by.setdefault(r["schedule"], []).append(r)
        assert r["schedule"] in tds_seed.SCHEDULES
        assert r["threshold_type"] in tds_seed.THRESHOLD_TYPES and r["rate_type"] in tds_seed.RATE_TYPES
        assert r["category"] and r["serial"]
        if r["schedule"] == "EXEMPT":
            assert r["rate"] == 0.0 and r["nature"] and r["threshold_text"] == ""
            continue
        assert r["tally_ledger"].startswith("TDS Payable - ")
        assert "%" not in r["tally_ledger"], "ledgers are named by section, never by rate"
        if r["rate_type"] == "FIXED":
            assert r["rate"] is not None and 0 <= r["rate"] <= 100, r["seed_key"]
        # a threshold type always has the amounts it needs, and a readable explanation
        need = tds_master._THRESHOLD_NEEDS[r["threshold_type"]]
        if "single" in need:
            assert r["threshold_single"], r["seed_key"]
        if "annual" in need:
            assert r["threshold_annual"], r["seed_key"]
        assert "to be set" not in r["threshold_text"] and r["threshold_text"]
        assert r["no_pan_rate"] == tds_seed.NO_PAN_RATE_DEFAULT
    assert len(by["393(1)"]) == 28 and len(by["393(2)"]) == 17 and len(by["393(3)"]) == 7
    assert [r["serial"] for r in by["EXEMPT"]][:19] == [f"393(4) Sl. {i}" for i in range(1, 20)]
    assert {r["serial"] for r in by["EXEMPT"]} >= {"393(5)", "393(6)-(7)", "393(8)-(9)"}
    ledgers = [r["tally_ledger"] for r in rows if r["tally_ledger"]]
    assert len(ledgers) == len(set(ledgers)), "two sections share a TDS Payable ledger"


def test_quick_start_group_is_the_pdfs_fourteen_rows():
    common = [r for r in tds_seed.rows() if r["show_common"]]
    assert len(common) == 14
    assert {r["serial"] for r in common if r["schedule"] == "393(1)"} >= {"Sl. 6(i)(a)", "Sl. 6(i)(b)", "Sl. 6(iii)(b)", "Sl. 8(ii)"}
    assert any(r["schedule"] == "393(3)" and r["serial"] == "Sl. 7" for r in common)   # partner remuneration


def test_key_rates_and_thresholds_match_the_pdf():
    by = {(r["schedule"], r["serial"], r["category"]): r for r in tds_seed.rows()}
    def one(schedule, serial):
        hits = [r for k, r in by.items() if k[0] == schedule and k[1] == serial]
        assert len(hits) == 1, (schedule, serial)
        return hits[0]
    a, b = one("393(1)", "Sl. 6(i)(a)"), one("393(1)", "Sl. 6(i)(b)")
    assert (a["rate"], b["rate"]) == (1.0, 2.0)
    for r in (a, b):   # Rs. 30,000 single OR Rs. 1,00,000 aggregate
        assert r["threshold_type"] == "PER_PAYMENT_OR_ANNUAL" and (r["threshold_single"], r["threshold_annual"]) == (30000, 100000)
        assert r["review_note"]                                   # the PDF's OR/AND contradiction is flagged
    g = one("393(1)", "Sl. 8(ii)")
    assert (g["rate"], g["threshold_type"], g["threshold_annual"], g["company_switch"]) == (0.1, "EXCESS_ONLY", 5000000, "goods_buyer")
    assert (one("393(1)", "Sl. 2(ii)(b)")["rate"], one("393(1)", "Sl. 2(ii)(a)")["rate"]) == (10.0, 2.0)
    assert one("393(1)", "Sl. 2(ii)(b)")["threshold_type"] == "PER_MONTH"
    assert (one("393(1)", "Sl. 6(iii)(b)")["rate"], one("393(1)", "Sl. 6(iii)(b)/(c)")["threshold_type"]) == (10.0, "NIL")
    assert one("393(3)", "Sl. 7")["rate"] == 10.0 and one("393(3)", "Sl. 7")["threshold_annual"] == 20000
    assert one("393(1)", "Sl. 1(ii)")["threshold_annual"] == 20000
    assert one("393(1)", "Sl. 3(i)")["threshold_single"] == 5000000


def test_hidden_rows_are_the_non_resident_and_payer_specific_ones():
    rows = tds_seed.rows()
    assert not any(r["hidden_default"] for r in rows if r["schedule"] == "393(2)")  # non-resident rows are offered
    assert not any(r["hidden_default"] for r in rows if r["show_common"])
    assert not any(r["hidden_default"] for r in rows if r["schedule"] == "EXEMPT")


@pytest.mark.parametrize("ttype,single,annual,words", [
    ("NIL", None, None, "every payment"),
    ("PER_PAYMENT", 10000, None, "Rs. 10,000"),
    ("ANNUAL", None, 50000, "Rs. 50,000"),
    ("PER_PAYMENT_OR_ANNUAL", 30000, 100000, "Rs. 1,00,000"),
    ("PER_MONTH", 50000, None, "month"),
    ("EXCESS_ONLY", None, 5000000, "Rs. 50,00,000"),
])
def test_threshold_text_reads_in_indian_numbers(ttype, single, annual, words):
    assert words in tds_seed.describe_threshold(ttype, single, annual)


def test_seeding_is_idempotent_and_never_overwrites_an_edit(TestingSessionLocal, seeded):
    with TestingSessionLocal() as db:
        total = db.query(TdsSection).count()
        assert total == len(tds_seed.rows())
        row = db.query(TdsSection).filter(TdsSection.serial == "Sl. 6(i)(b)").first()
        row.rate = 2.5
        db.commit()
        assert tds_master.seed_missing(db) == 0
        db.query(TdsSection).filter(TdsSection.serial == "Sl. 1(ii)").delete()
        db.commit()
        assert tds_master.seed_missing(db) == 1                       # a deleted built-in row comes back, once
        assert db.query(TdsSection).count() == total
        assert db.query(TdsSection).filter(TdsSection.serial == "Sl. 6(i)(b)").first().rate == 2.5
        row.rate = 2.0
        row.updated_by = None
        db.commit()


# ----------------------------------------------------------------------------- master API

def test_sections_list_hides_hidden_rows_from_everyone_but_admin_editor(client, seeded, superadmin_headers, customer_demo_headers):
    r = client.get("/api/tds/sections", headers=customer_demo_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["sections"] and not any(s["hidden"] for s in body["sections"])
    assert any(s["schedule"] == "393(2)" for s in body["sections"])                        # non-resident rows are offered to everyone
    assert {s["key"] for s in body["schedules"]} == {"393(1)", "393(3)", "EXEMPT", "393(2)"}
    # a normal user asking for hidden rows still does not get them
    assert not any(s["hidden"] for s in client.get("/api/tds/sections?include_hidden=true", headers=customer_demo_headers).json()["sections"])
    admin = client.get("/api/tds/sections?include_hidden=true", headers=superadmin_headers).json()
    assert any(s["schedule"] == "393(2)" for s in admin["sections"]) and len(admin["sections"]) == len(tds_seed.rows())


def test_sections_filter_and_search(client, seeded, superadmin_headers):
    ex = client.get("/api/tds/sections?schedule=EXEMPT", headers=superadmin_headers).json()["sections"]
    assert len(ex) == 22 and all(s["schedule"] == "EXEMPT" for s in ex)
    hits = client.get("/api/tds/sections?q=contractor", headers=superadmin_headers).json()["sections"]
    assert {s["serial"] for s in hits} >= {"Sl. 6(i)(a)", "Sl. 6(i)(b)"}
    assert client.get("/api/tds/sections?q=zzzzzz", headers=superadmin_headers).json()["sections"] == []


def test_only_admin_edits_the_master(client, seeded, superadmin_headers, customer_demo_headers):
    sid = client.get("/api/tds/sections?q=Contractor (Company", headers=superadmin_headers).json()["sections"][0]["id"]
    assert client.put(f"/api/tds/sections/{sid}", json={"rate": 5}, headers=customer_demo_headers).status_code == 403
    assert client.post("/api/tds/sections", json={"category": "X", "rate": 1}, headers=customer_demo_headers).status_code == 403
    assert client.put("/api/tds/sections/visibility", json={"schedule": "393(2)", "hidden": False}, headers=customer_demo_headers).status_code == 403
    assert client.put(f"/api/tds/sections/{sid}", json={"rate": 5}).status_code == 401


def test_admin_edits_a_rate_and_threshold_and_the_reason_text_follows(client, seeded, superadmin_headers):
    sid = client.get("/api/tds/sections?q=Contractor (Company", headers=superadmin_headers).json()["sections"][0]["id"]
    r = client.put(f"/api/tds/sections/{sid}", json={"rate": 1.5, "threshold_annual": 120000, "ca_verified": True}, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["rate"] == 1.5 and s["ca_verified"] and "Rs. 1,20,000" in s["threshold_text"] and s["updated_by"] == "superadmin"
    assert s["serial"] == "Sl. 6(i)(b)" and s["category"].startswith("Contractor (Company")      # identity of a built-in row is fixed
    # attempts to rename a built-in row are ignored, not applied
    r2 = client.put(f"/api/tds/sections/{sid}", json={"category": "Hacked", "serial": "Sl. 99"}, headers=superadmin_headers).json()
    assert r2["category"].startswith("Contractor") and r2["serial"] == "Sl. 6(i)(b)"


@pytest.mark.parametrize("patch", [
    {"rate": -1}, {"rate": 101}, {"rate": "abc"}, {"threshold_type": "WEEKLY"}, {"rate_type": "MAYBE"},
    {"threshold_type": "ANNUAL", "threshold_annual": 0},
    {"threshold_type": "PER_PAYMENT_OR_ANNUAL", "threshold_single": 0},
    {"no_pan_rate": 150}, {"threshold_annual": -5},
])
def test_master_edit_validation(client, seeded, superadmin_headers, patch):
    sid = client.get("/api/tds/sections?q=Contractor (Company", headers=superadmin_headers).json()["sections"][0]["id"]
    assert client.put(f"/api/tds/sections/{sid}", json=patch, headers=superadmin_headers).status_code == 422


def test_unknown_section_is_404(client, seeded, superadmin_headers):
    assert client.put("/api/tds/sections/999999", json={"rate": 1}, headers=superadmin_headers).status_code == 404


def test_custom_section_and_hiding_a_schedule(client, seeded, superadmin_headers, customer_demo_headers):
    r = client.post("/api/tds/sections", json={"category": "Freight to transporters", "rate": 1.5, "threshold_type": "PER_PAYMENT",
                                              "threshold_single": 20000, "notes": "special arrangement"}, headers=superadmin_headers)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["is_custom"] and c["rate"] == 1.5 and c["schedule"] == "393(1)" and not c["ca_verified"]
    assert c["tally_ledger"].startswith("TDS Payable - Custom") and "Rs. 20,000" in c["threshold_text"]
    assert any(s["id"] == c["id"] for s in client.get("/api/tds/sections", headers=customer_demo_headers).json()["sections"])   # everyone can pick it
    # a custom row can be renamed; deactivating it removes it from the selector
    assert client.put(f"/api/tds/sections/{c['id']}", json={"category": "Transport freight"}, headers=superadmin_headers).json()["category"] == "Transport freight"
    client.put(f"/api/tds/sections/{c['id']}", json={"active": False}, headers=superadmin_headers)
    assert not any(s["id"] == c["id"] for s in client.get("/api/tds/sections", headers=customer_demo_headers).json()["sections"])
    # validation
    assert client.post("/api/tds/sections", json={"rate": 1}, headers=superadmin_headers).status_code == 422                      # no name
    assert client.post("/api/tds/sections", json={"category": "N", "schedule": "EXEMPT", "rate": 1}, headers=superadmin_headers).status_code == 422
    assert client.post("/api/tds/sections", json={"category": "N", "rate": 300}, headers=superadmin_headers).status_code == 422
    assert client.post("/api/tds/sections", json={"category": "N"}, headers=superadmin_headers).status_code == 422                # fixed rate needs a rate
    # the non-resident rows are always offered (the old hide switch no longer hides them)
    seen = client.get("/api/tds/sections", headers=customer_demo_headers).json()
    assert any(s["schedule"] == "393(2)" for s in seen["sections"]) and "393(2)" in {s["key"] for s in seen["schedules"]}
    assert client.put("/api/tds/sections/visibility", json={"schedule": "nonsense", "hidden": True}, headers=superadmin_headers).status_code == 422


def test_ledger_name_cleaning():
    assert tds_master.clean_ledger_name("  TDS <Payable> - 393(1)\x00 ") == "TDS Payable - 393(1)"


# ----------------------------------------------------------------------------- the per-company switch

def test_tds_is_off_by_default_and_only_admin_turns_it_on(client, seeded, superadmin_headers, customer_a_headers, customer_demo_headers):
    r = client.get(f"/api/tds/settings?company={CO}", headers=superadmin_headers).json()
    assert r == {"company": CO, "enabled": False, "rounding": "rupee", "goods_buyer": False, "catch_up": True, "default_choice": "ask"}
    assert client.put("/api/tds/settings", json={"company": CO, "enabled": True}, headers=customer_a_headers).status_code == 403
    assert client.get(f"/api/tds/settings?company={CO}", headers=customer_demo_headers).status_code == 403          # not his company
    on = client.put("/api/tds/settings", json={"company": CO, "enabled": True, "rounding": "paise"}, headers=superadmin_headers).json()
    assert on["enabled"] and on["rounding"] == "paise" and on["goods_buyer"] is False
    assert client.get(f"/api/tds/settings?company={CO}", headers=customer_a_headers).json()["enabled"] is True      # his own company
    # another company is untouched
    assert client.get("/api/tds/settings?company=Other_Co", headers=superadmin_headers).json()["enabled"] is False
    # a partial update keeps the rest; a bad rounding value is refused
    assert client.put("/api/tds/settings", json={"company": CO, "goods_buyer": True}, headers=superadmin_headers).json() == \
        {"company": CO, "enabled": True, "rounding": "paise", "goods_buyer": True, "catch_up": True, "default_choice": "ask"}
    assert client.put("/api/tds/settings", json={"company": CO, "rounding": "ten"}, headers=superadmin_headers).status_code == 422
    assert client.put("/api/tds/settings", json={"company": CO, "enabled": False}, headers=superadmin_headers).json()["enabled"] is False


def test_corrupt_settings_fall_back_to_off(TestingSessionLocal, seeded):
    with TestingSessionLocal() as db:
        db.add(AppSetting(key=tds_master._skey("Broken Co"), value="{not json"))
        db.commit()
        assert tds_master.is_enabled(db, "Broken Co") is False


def test_company_names_are_matched_ignoring_case(TestingSessionLocal, seeded):
    with TestingSessionLocal() as db:
        u = db.query(User).filter(User.username == "superadmin").first()
        tds_master.save_settings(db, "Mixed Case Co", {"enabled": True}, u)
        assert tds_master.is_enabled(db, "mixed case co") and not tds_master.is_enabled(db, "Mixed Case Co 2")


# ----------------------------------------------------------------------------- supplier tax profiles

def _put(client, headers, **kw):
    body = {"company": CO, "supplier": "Blue Star", **kw}
    return client.put("/api/tds/suppliers", json=body, headers=headers)


def test_pan_check_endpoint(client, customer_a_headers):
    assert client.get("/api/tds/pan/check?pan=abcpe1234f", headers=customer_a_headers).json()["status"] == "valid"
    assert client.get("/api/tds/pan/check?pan=bad", headers=customer_a_headers).json()["status"] == "invalid"
    assert client.get("/api/tds/pan/check", headers=customer_a_headers).json()["status"] == "missing"


def test_supplier_screen_needs_the_all_suppliers_permission_and_company(client, seeded, customer_a_headers, customer_b_headers, customer_demo_headers):
    assert client.get(f"/api/tds/suppliers?company={CO}", headers=customer_a_headers).status_code == 403   # add_bill only
    assert _put(client, customer_b_headers, pan="ABCPE1234F").status_code == 403
    assert client.get(f"/api/tds/suppliers?company={CO}", headers=customer_demo_headers).status_code == 403   # all_suppliers, but another company
    assert client.get(f"/api/tds/suppliers?company={CO}").status_code == 401


def test_save_a_supplier_pan_and_it_fills_the_deductee_type(client, seeded, superadmin_headers, monkeypatch):
    r = _put(client, superadmin_headers, pan=" abcpe1234f ")
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["pan"] == "ABCPE1234F" and p["pan_status"] == "valid" and p["deductee_type"] == "INDIVIDUAL_HUF"
    assert p["deductee_label"] == "Individual / HUF" and p["pan_holder"] == "Individual" and p["same_pan_as"] == []
    # company: the 4th letter C gives Company / Firm / Other
    assert _put(client, superadmin_headers, supplier="ABC Ltd", pan="AAACA1234B").json()["deductee_type"] == "COMPANY_FIRM_OTHER"
    # the user may choose a different type; the choice is kept
    assert _put(client, superadmin_headers, supplier="ABC Ltd", pan="AAACA1234B", deductee_type="INDIVIDUAL_HUF").json()["deductee_type"] == "INDIVIDUAL_HUF"


def test_invalid_pan_is_refused_but_a_missing_pan_is_allowed(client, seeded, superadmin_headers):
    r = _put(client, superadmin_headers, pan="ABCXE1234F")
    assert r.status_code == 422 and "holder type" in r.json()["detail"]
    assert _put(client, superadmin_headers, pan="SHORT").status_code == 422
    ok = _put(client, superadmin_headers, pan="").json()
    assert ok["pan"] == "" and ok["pan_status"] == "missing"


def test_two_supplier_names_can_share_one_pan_and_are_linked(client, seeded, superadmin_headers):
    _put(client, superadmin_headers, supplier="ABC Traders", pan="AAACA1234B")
    second = _put(client, superadmin_headers, supplier="ABC Traders (Old)", pan="aaaca1234b").json()
    assert second["same_pan_as"] == ["ABC Traders"]
    rows = client.get(f"/api/tds/suppliers?company={CO}", headers=superadmin_headers).json()["suppliers"]
    by = {r["supplier"]: r for r in rows}
    assert by["ABC Traders"]["same_pan_as"] == ["ABC Traders (Old)"] and by["ABC Traders (Old)"]["same_pan_as"] == ["ABC Traders"]
    # another company's profile with the same PAN is not linked
    client.put("/api/tds/suppliers", json={"company": "Other_Co", "supplier": "ABC Traders", "pan": "AAACA1234B"}, headers=superadmin_headers)
    assert client.get(f"/api/tds/suppliers?company={CO}", headers=superadmin_headers).json()["suppliers"][0]["same_pan_as"] != ["ABC Traders", "ABC Traders"]


def test_supplier_names_are_matched_ignoring_case_so_no_duplicate_profile(client, seeded, superadmin_headers, TestingSessionLocal):
    _put(client, superadmin_headers, supplier="Blue Star", pan="AAACA1234B")
    _put(client, superadmin_headers, supplier="BLUE STAR", pan="AAACB1234C")
    with TestingSessionLocal() as db:
        rows = db.query(VendorTaxProfile).filter(VendorTaxProfile.company == CO).all()
        assert len(rows) == 1 and rows[0].pan == "AAACB1234C"


def test_default_section_must_be_an_active_deduction_section(client, seeded, superadmin_headers):
    secs = client.get("/api/tds/sections?include_hidden=true", headers=superadmin_headers).json()["sections"]
    contractor = next(s for s in secs if s["serial"] == "Sl. 6(i)(b)")
    exempt = next(s for s in secs if s["schedule"] == "EXEMPT")
    assert _put(client, superadmin_headers, pan="AAACA1234B", default_section_id=contractor["id"]).json()["default_section_id"] == contractor["id"]
    assert _put(client, superadmin_headers, pan="AAACA1234B", default_section_id=exempt["id"]).status_code == 422
    assert _put(client, superadmin_headers, pan="AAACA1234B", default_section_id=999999).status_code == 404
    client.put(f"/api/tds/sections/{contractor['id']}", json={"active": False}, headers=superadmin_headers)
    assert _put(client, superadmin_headers, pan="AAACA1234B", default_section_id=contractor["id"]).status_code == 422
    client.put(f"/api/tds/sections/{contractor['id']}", json={"active": True}, headers=superadmin_headers)


@pytest.mark.parametrize("extra,ok", [
    ({"cert_rate": 1, "cert_from": "2026-04-01", "cert_to": "2027-03-31", "cert_no": "LDC/1"}, True),
    ({"cert_rate": 1, "cert_from": "2026-04-01"}, False),                                   # needs both dates
    ({"cert_rate": 1, "cert_from": "2027-03-31", "cert_to": "2026-04-01"}, False),           # to before from
    ({"cert_rate": 150, "cert_from": "2026-04-01", "cert_to": "2027-03-31"}, False),
    ({"cert_rate": 1, "cert_from": "01-04-2026", "cert_to": "2027-03-31"}, False),           # not ISO
    ({"declaration_type": "15G", "declaration_valid_to": "2027-03-31"}, True),
    ({"declaration_type": "15g", "declaration_valid_to": "2027-03-31"}, True),
    ({"declaration_type": "15G"}, False),                                                    # needs valid-to
    ({"declaration_type": "16A", "declaration_valid_to": "2027-03-31"}, False),
])
def test_certificate_and_declaration_validation(client, seeded, superadmin_headers, extra, ok):
    r = _put(client, superadmin_headers, pan="AAACA1234B", **extra)
    assert (r.status_code == 200) == ok, r.text
    if ok and "declaration_type" in extra:
        assert r.json()["declaration_type"] == "15G"


def test_supplier_list_merges_tally_names_with_saved_profiles(client, seeded, superadmin_headers, monkeypatch):
    from backend.app.services import tally_gateway
    monkeypatch.setattr(tally_gateway, "fetch_masters_or_last_known", lambda company: ({"vendors": ["Blue Star", "Kokila", "New Vendor"]}, "2026-11-20 10:00"))
    _put(client, superadmin_headers, supplier="Blue Star", pan="AAACA1234B")
    _put(client, superadmin_headers, supplier="Not In Tally", pan="")                       # saved here only
    body = client.get(f"/api/tds/suppliers?company={CO}", headers=superadmin_headers).json()
    names = [r["supplier"] for r in body["suppliers"]]
    assert names == sorted(names, key=str.lower) and set(names) == {"Blue Star", "Kokila", "New Vendor", "Not In Tally"}
    by = {r["supplier"]: r for r in body["suppliers"]}
    assert by["Blue Star"]["has_profile"] and by["Blue Star"]["pan_status"] == "valid"
    assert not by["Kokila"]["has_profile"] and by["Kokila"]["pan_status"] == "missing"
    assert by["Not In Tally"]["in_tally"] is False and by["Kokila"]["in_tally"] is True
    assert body["as_of"] == "2026-11-20 10:00" and body["tally_known"] is True and body["missing_pan"] == 3
    assert body["enabled"] is False


def test_supplier_list_still_works_when_tally_was_never_seen(client, seeded, superadmin_headers, monkeypatch):
    from backend.app.services import tally_gateway

    def offline(company):
        raise HTTPException(503, "Tally Prime is offline")
    monkeypatch.setattr(tally_gateway, "fetch_masters_or_last_known", offline)
    _put(client, superadmin_headers, supplier="Blue Star", pan="AAACA1234B")
    body = client.get(f"/api/tds/suppliers?company={CO}", headers=superadmin_headers).json()
    assert body["tally_known"] is False and [r["supplier"] for r in body["suppliers"]] == ["Blue Star"]


def test_saving_the_pan_in_tally_is_optional_and_a_tally_failure_never_loses_the_pan(client, seeded, superadmin_headers, monkeypatch):
    from backend.app.services import tally_gateway
    calls = []
    monkeypatch.setattr(tally_gateway, "set_supplier_pan_transaction", lambda c, s, p: calls.append((c, s, p)) or (True, "PAN saved in the Tally ledger."))
    assert "tally_saved" not in _put(client, superadmin_headers, pan="AAACA1234B").json() and calls == []     # off by default
    r = _put(client, superadmin_headers, pan="AAACA1234B", save_in_tally=True).json()
    assert calls == [(CO, "Blue Star", "AAACA1234B")] and r["tally_saved"] is True
    # no PAN, nothing to write
    _put(client, superadmin_headers, pan="", save_in_tally=True)
    assert len(calls) == 1

    def down(c, s, p):
        raise HTTPException(503, "Tally Prime is offline")
    monkeypatch.setattr(tally_gateway, "set_supplier_pan_transaction", down)
    r = _put(client, superadmin_headers, pan="AAACA1234B", save_in_tally=True)
    assert r.status_code == 200 and r.json()["tally_saved"] is False and "not in Tally" in r.json()["tally_note"]
    assert client.get(f"/api/tds/suppliers?company={CO}", headers=superadmin_headers).json()["suppliers"][0]["pan"] == "AAACA1234B"


# ----------------------------------------------------------------------------- audit trail

def test_changes_are_written_to_the_audit_log(client, seeded, superadmin_headers):
    sid = client.get("/api/tds/sections?q=Contractor (Company", headers=superadmin_headers).json()["sections"][0]["id"]
    client.put(f"/api/tds/sections/{sid}", json={"rate": 3}, headers=superadmin_headers)
    client.put("/api/tds/settings", json={"company": CO, "enabled": True}, headers=superadmin_headers)
    _put(client, superadmin_headers, supplier="Audit Supplier", pan="AAACA1234B")
    _put(client, superadmin_headers, supplier="Audit Supplier", pan="AAACB1234C")
    _put(client, superadmin_headers, supplier="Audit Supplier", pan="AAACB1234C", cert_no="X")
    logs = client.get("/api/audit/logs?page_size=100", headers=superadmin_headers)
    assert logs.status_code == 200, logs.text
    seen = {row["action"]: row for row in logs.json()["items"] if row.get("target_ref") in ("Audit Supplier", "TDS settings", "393(1) Sl. 6(i)(b)")}
    assert {"TDS_MASTER_CHANGED", "TDS_SETTINGS_CHANGED", "SUPPLIER_PAN_SET", "SUPPLIER_PAN_CHANGED", "SUPPLIER_TAX_PROFILE_CHANGED"} <= set(seen)
    assert "AAACA1234B" in seen["SUPPLIER_PAN_CHANGED"]["diff_summary"] and "AAACB1234C" in seen["SUPPLIER_PAN_CHANGED"]["diff_summary"]
    assert seen["SUPPLIER_PAN_SET"]["company"] == CO and seen["TDS_MASTER_CHANGED"]["username"] == "superadmin"


# ----------------------------------------------------------------------------- Tally PAN field (shape only)

def test_ledger_pan_xml_shape(monkeypatch):
    sent = []
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><ALTERED>1</ALTERED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    res = tally_service.set_ledger_pan("PK <&> Co", "Blue & Star", " aaaca1234b ")
    assert res["success"] and res["altered"] == 1
    root = ET.fromstring(sent[0])                                   # special characters are escaped, so this parses
    led = root.find(".//LEDGER")
    assert led.attrib == {"NAME": "Blue & Star", "ACTION": "Alter"}
    assert led.findtext("INCOMETAXNUMBER") == "AAACA1234B" and led.findtext("NAME") == "Blue & Star"
    assert root.findtext(".//SVCURRENTCOMPANY") == "PK <&> Co"
    assert led.find("PARENT") is None                               # only the PAN is altered, never the ledger's group


def test_deduct_tds_default_company_and_supplier(client, seeded, superadmin_headers, TestingSessionLocal):
    from backend.app.models import TdsEntry
    from datetime import datetime
    url = f"/api/tds/supplier-default?company={CO}&supplier=Blue%20Star"
    assert client.get(url, headers=superadmin_headers).json() == {"default": "ask", "source": "company", "deducted_this_year": 0}
    # company default
    assert client.put("/api/tds/settings", json={"company": CO, "default_choice": "yes"}, headers=superadmin_headers).json()["default_choice"] == "yes"
    assert client.put("/api/tds/settings", json={"company": CO, "default_choice": "sometimes"}, headers=superadmin_headers).status_code == 422
    assert client.get(url, headers=superadmin_headers).json()["default"] == "yes"
    # the supplier's own choice wins; leaving it out of a later save keeps it
    r = client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "tds_default": "no"}, headers=superadmin_headers)
    assert r.status_code == 200 and r.json()["tds_default"] == "no"
    assert client.get(url, headers=superadmin_headers).json() == {"default": "no", "source": "supplier", "deducted_this_year": 0}
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "pan": "AAACB1234C"}, headers=superadmin_headers)
    assert client.get(url, headers=superadmin_headers).json()["default"] == "no"
    assert client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "tds_default": "maybe"}, headers=superadmin_headers).status_code == 422
    # empty goes back to the company's
    client.put("/api/tds/suppliers", json={"company": CO, "supplier": "Blue Star", "tds_default": ""}, headers=superadmin_headers)
    assert client.get(url, headers=superadmin_headers).json()["source"] == "company"
    # a bill with TDS this tax year is counted (for the warning on a "No")
    from backend.app.services import tds_report
    with TestingSessionLocal() as db:
        db.add(TdsEntry(id="TDS-DEF1", company=CO, supplier="Blue Star", group_key="AAACB1234C", pan="AAACB1234C", tax_year=tds_report.current_tax_year(),
                        bill_date="2026-11-01", gross_amount=1000, gst_amount=0, base_amount=1000, mode="DEDUCT", outcome="DEDUCTED", rate=2, reason="r",
                        tds_amount=20, net_payable=980, choice="{}", warnings="[]", snapshot="{}", status="posted", created_by="t", created_at=datetime.now()))
        db.commit()
    try:
        assert client.get(url, headers=superadmin_headers).json()["deducted_this_year"] == 1
    finally:
        with TestingSessionLocal() as db:
            db.query(TdsEntry).filter(TdsEntry.id == "TDS-DEF1").delete()
            db.commit()
