"""Bank reconciliation phases 2 and 3 through the API: posting bank-only lines, finishing / undoing a month, the BRS
(screen and PDF), history, bounced cheques, stale cheques and checking finished months against Tally (faked)."""

from __future__ import annotations

import pytest

from backend.app.services import tally_gateway
from backend.tests.test_bank_recon import CO, ROWS, bank, lines_by_date, upload  # noqa: F401  (the `bank` fixture)
from src import tally_service
from src.audit_service import get_audit_logs


@pytest.fixture
def posting(monkeypatch, bank):
    """Tally accepts what is posted: the new entry is in the bank ledger's entries from then on."""
    bank["posted"] = []

    def post(company, on, bank_ledger, direction, amount, ledger, gst_lines=None, reference="", narration="", contra=False,
             new_ledger_group="", host=None, port=None):
        mid = f"N{len(bank['posted']) + 1}"
        bank["posted"].append({"date": on, "bank": bank_ledger, "direction": direction, "amount": amount, "ledger": ledger,
                               "gst": gst_lines, "ref": reference, "contra": contra, "group": new_ledger_group, "narration": narration})
        bank["entries"].append({"date": on, "type": "Contra" if contra else ("Payment" if direction == "out" else "Receipt"), "number": mid,
                                "master_id": mid, "direction": direction, "amount": amount, "refs": [reference] if reference else [], "party": ledger})
        bank["books"] += amount if direction == "in" else -amount
        return {"success": True, "master_id": mid, "vch_type": "Payment", "message": ""}
    monkeypatch.setattr(tally_service, "post_bank_entry", post)
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {
        "bank_ledgers": ["Canara Bank", "Axis Bank"], "bank_balances": {"Canara Bank": 30600.0}, "cash": ["Cash"],
        "all_ledgers": ["Canara Bank", "Axis Bank", "Cash", "Rent", "Meena Traders"]})
    return bank


def url(rid, rest=""):
    return f"/api/banking/reconciliations/{rid}{rest}"


def post_line(client, h, rid, line, **body):
    return client.post(url(rid, f"/lines/{line['id']}/post"), json=body, headers=h)


def test_bank_charges_with_gst_and_interest_are_posted_and_matched(client, superadmin_headers, posting):
    rv = upload(client, superadmin_headers).json()
    d = lines_by_date(rv)
    r = post_line(client, superadmin_headers, rv["id"], d["2026-11-15"], kind="charges", gst_rate=18)
    assert r.status_code == 200, r.text
    p = posting["posted"][0]
    assert (p["direction"], p["amount"], p["ledger"], p["group"], p["gst"], p["date"]) == \
        ("out", 590, "Bank Charges", "Indirect Expenses", [("CGST", 45.0), ("SGST", 45.0)], "2026-11-15")
    line = lines_by_date(r.json())["2026-11-15"]
    assert line["status"] == "matched" and line["match"]["how"] == "posted from the bank line" and r.json()["posted"]["new_ledger"]
    r = post_line(client, superadmin_headers, rv["id"], d["2026-11-30"], kind="interest", date="2026-11-30").json()
    assert posting["posted"][1]["ledger"] == "Bank Interest" and posting["posted"][1]["group"] == "Indirect Incomes"
    assert r["counts"]["bank_only"] == 0 and r["bridge"]["unexplained"] == 0 and r["bridge"]["books"] == 30600 - 590 + 1240
    assert any("Rs. 590.00 incl. GST 90.00" in x["diff_summary"] for x in get_audit_logs(company=CO, action="BANK_ENTRY_POSTED", limit=2))


def test_posting_is_checked_before_tally_is_asked(client, superadmin_headers, posting):
    rv = upload(client, superadmin_headers).json()
    d, rid, h = lines_by_date(rv), rv["id"], superadmin_headers
    assert "money into the bank" in post_line(client, h, rid, d["2026-11-15"], kind="interest").json()["detail"]
    assert "other bank or cash" in post_line(client, h, rid, d["2026-11-15"], kind="contra", ledger="Canara Bank").json()["detail"]
    assert "not a ledger" in post_line(client, h, rid, d["2026-11-15"], kind="other", ledger="Nothing").json()["detail"]
    assert "only be split from bank charges" in post_line(client, h, rid, d["2026-11-15"], kind="other", ledger="Rent", gst_rate=18).json()["detail"]
    assert "in the period" in post_line(client, h, rid, d["2026-11-15"], kind="charges", date="2026-12-01").json()["detail"]
    assert "already matched" in post_line(client, h, rid, d["2026-11-02"], kind="other", ledger="Rent").json()["detail"]
    assert posting["posted"] == []
    ok = post_line(client, h, rid, d["2026-11-15"], kind="contra", ledger="cash")
    assert ok.status_code == 200 and posting["posted"][0]["contra"] and posting["posted"][0]["ledger"] == "Cash"


def test_finish_needs_everything_decided_then_locks_and_an_admin_can_undo(client, superadmin_headers, posting):
    rv = upload(client, superadmin_headers).json()
    d, rid, h = lines_by_date(rv), rv["id"], superadmin_headers
    r = client.post(url(rid, "/finish"), json={}, headers=h)
    assert r.status_code == 409 and "2 bank line(s) are not in Tally" in r.json()["detail"]
    post_line(client, h, rid, d["2026-11-15"], kind="charges")
    client.put(url(rid, f"/lines/{d['2026-11-30']['id']}/explain"), json={"reason": "interest booked quarterly"}, headers=h)
    r = client.post(url(rid, "/finish"), json={}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "finished" and r.json()["finished_by"] == "superadmin"
    # locked: nothing changes, the period cannot be opened again
    assert client.post(url(rid, "/rematch"), headers=h).status_code == 409
    assert post_line(client, h, rid, d["2026-11-30"], kind="interest").status_code == 409
    assert client.delete(url(rid), headers=h).status_code == 409
    assert "already reconciled" in upload(client, h).json()["detail"]
    # the BRS is the one of the moment it was finished, even when Tally changes later
    posting["books"] = 1.0
    brs = client.get(url(rid, "/brs"), headers=h).json()
    assert (brs["books"], brs["bank_closing"], brs["unexplained"], brs["status"]) == (30010.0, 34750, 0, "finished")
    assert [e["master_id"] for e in brs["issued_not_presented"]] == ["P58"] and [e["master_id"] for e in brs["deposits_not_credited"]] == ["R40"]
    assert brs["bank_only_in"] == [{"date": "2026-11-30", "narration": "INT.PD:01-11-2026 TO 30-11-2026", "ref": "", "amount": 1240, "why": "interest booked quarterly"}]
    pdf = client.get(url(rid, "/brs?format=pdf"), headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["content-type"] == "application/pdf"
    hist = client.get(f"/api/banking/history?company={CO}&bank_ledger=Canara Bank", headers=h).json()["reconciliations"]
    assert [(x["status"], x["books"], x["unexplained"]) for x in hist] == [("finished", 30010.0, 0)]
    acc = client.get(f"/api/banking/accounts?company={CO}", headers=h).json()["accounts"]
    assert acc[0]["reconciled_to"] == "2026-11-30"
    assert client.delete(url(rid, "/finish"), headers=h).json()["status"] == "open"
    assert get_audit_logs(company=CO, action="BANK_RECON_UNDONE", limit=1)
    assert client.delete(url(rid), headers=h).json() == {"deleted": rid}
    assert client.get(url(rid), headers=h).status_code == 404


def test_a_difference_left_over_needs_a_note(client, superadmin_headers, posting):
    posting["books"] = 30000.0                                  # Rs. 600 more in the bank than the books explain
    rv = upload(client, superadmin_headers).json()
    d, rid, h = lines_by_date(rv), rv["id"], superadmin_headers
    for x in (d["2026-11-15"], d["2026-11-30"]):
        client.put(url(rid, f"/lines/{x['id']}/explain"), json={"reason": "later"}, headers=h)
    r = client.post(url(rid, "/finish"), json={}, headers=h)
    assert r.status_code == 422 and "600.00 is not explained" in r.json()["detail"]
    r = client.post(url(rid, "/finish"), json={"note": "Rs. 600 cash deposit being traced"}, headers=h)
    assert r.status_code == 200 and r.json()["note"] == "Rs. 600 cash deposit being traced"


def test_a_suggestion_left_open_stops_the_finish(client, superadmin_headers, posting):
    posting["entries"] = [e for e in posting["entries"] if e["master_id"] != "P58"] + [
        {"date": "2026-11-02", "type": "Payment", "number": "60", "master_id": "P60", "direction": "out", "amount": 590.0, "refs": [], "party": "Bank"},
        {"date": "2026-11-10", "type": "Payment", "number": "61", "master_id": "P61", "direction": "out", "amount": 590.0, "refs": [], "party": "Bank"}]
    rv = upload(client, superadmin_headers).json()
    r = client.post(url(rv["id"], "/finish"), json={}, headers=superadmin_headers)
    assert r.status_code == 409 and "suggested match(es) are not decided" in r.json()["detail"]


def test_check_finished_months_finds_entries_changed_or_deleted_in_tally(client, superadmin_headers, posting):
    rv = upload(client, superadmin_headers).json()
    d, rid, h = lines_by_date(rv), rv["id"], superadmin_headers
    for x in (d["2026-11-15"], d["2026-11-30"]):
        client.put(url(rid, f"/lines/{x['id']}/explain"), json={"reason": "later"}, headers=h)
    assert client.post(url(rid, "/finish"), json={}, headers=h).status_code == 200
    tally_gateway.clear_read_cache()
    assert client.get(f"/api/banking/check?company={CO}", headers=h).json() == {"checked": 1, "problems": []}
    for e in posting["entries"]:
        if e["master_id"] == "R31":
            e["amount"] = 25000.0
    posting["entries"] = [e for e in posting["entries"] if e["master_id"] != "P58"]
    posting["books"] = 30500.0          # no clearing of the 15 s read cache: the check reads Tally afresh by itself
    res = client.get(f"/api/banking/check?company={CO}", headers=h).json()
    what = {p["what"]: p["text"] for p in res["problems"][0]["problems"]}
    assert set(what) == {"changed", "deleted", "balance"}
    assert "Receipt 31 was changed" in what["changed"] and "Payment 58" in what["deleted"] and "30,500.00" in what["balance"]


# ----------------------------------------------------------------------------- phase 3: bounces and stale cheques

BOUNCE = ROWS[:4] + [["10/11/26", "CHQ DEP 118822 MEENA TRADERS", "118822", "10/11/26", None, 8500, 8500],
                     ["14/11/26", "CHQ RTN 118822 INSUFF FUNDS", "118822", "14/11/26", 8500, None, 0]]


def test_a_bounced_cheque_is_paired_or_points_at_the_receipt_to_undo(client, superadmin_headers, posting):
    posting["entries"] = []
    rv = upload(client, superadmin_headers, BOUNCE).json()
    d = lines_by_date(rv)
    assert d["2026-11-10"]["status"] == d["2026-11-14"]["status"] == "suggested"
    assert d["2026-11-10"]["match"]["how"] == "reversed in the bank" and d["2026-11-10"]["match"]["line_ids"] == [d["2026-11-10"]["id"], d["2026-11-14"]["id"]]
    client.delete(url(rv["id"]), headers=superadmin_headers)
    # the deposit is in Tally (Receipt 40 from Meena Traders): the return line says which receipt the bank undid
    posting["entries"] = [{"date": "2026-11-09", "type": "Receipt", "number": "40", "master_id": "R40", "direction": "in", "amount": 8500.0,
                           "refs": ["118822"], "party": "Meena Traders"}]
    tally_gateway.clear_read_cache()
    rv = upload(client, superadmin_headers, BOUNCE).json()
    d = lines_by_date(rv)
    assert d["2026-11-10"]["status"] == "matched" and d["2026-11-14"]["status"] == "bank_only" and d["2026-11-14"]["kind"] == "reversal"
    assert d["2026-11-14"]["reverses"] == {"line_id": d["2026-11-10"]["id"], "date": "2026-11-10", "master_id": "R40", "type": "Receipt",
                                           "number": "40", "party": "Meena Traders"}
    r = post_line(client, superadmin_headers, rv["id"], d["2026-11-14"], kind="other", ledger="Meena Traders", narration="Cheque 118822 returned")
    assert r.status_code == 200 and posting["posted"][0]["direction"] == "out" and posting["posted"][0]["ledger"] == "Meena Traders"


def test_cheques_not_presented_carry_over_to_the_next_month_and_old_ones_are_stale(client, superadmin_headers, posting):
    h = superadmin_headers
    aug = [ROWS[3], ["20/08/26", "NEFT CR X", "UTRAUG1", "20/08/26", None, 100, 100]]
    posting["entries"] = [
        {"date": "2026-08-20", "type": "Receipt", "number": "1", "master_id": "R1", "direction": "in", "amount": 100.0, "refs": ["UTRAUG1"], "party": "X"},
        {"date": "2026-08-05", "type": "Payment", "number": "2", "master_id": "P2", "direction": "out", "amount": 4000.0, "refs": ["004400"], "party": "Old Supplier"},
        {"date": "2026-11-20", "type": "Payment", "number": "3", "master_id": "P3", "direction": "out", "amount": 700.0, "refs": ["004401"], "party": "New"}]
    a = upload(client, h, aug, period_from="2026-08-01", period_to="2026-08-31").json()
    assert [e["master_id"] for e in a["books_only"]] == ["P2"] and a["books_only"][0]["stale"] is False
    nov = upload(client, h, [ROWS[3], ["02/11/26", "SOMETHING", "", "02/11/26", None, 5, 5]]).json()
    stale = {e["master_id"]: (e["age_days"], e["stale"]) for e in nov["books_only"]}
    assert stale == {"P2": (117, True), "P3": (10, False)} and nov["counts"]["stale"] == 1   # August's cheque still out in November
    assert nov["bridge"]["issued_not_presented"] == 4700
    assert posting["asked"][-1][2] == "2026-08-01"                                       # read from where reconciliation began


def test_post_line_supports_new_group_and_new_ledger(client, superadmin_headers, posting, monkeypatch):
    created_groups = []
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {
        "bank_ledgers": ["Canara Bank", "Axis Bank"],
        "bank_balances": {"Canara Bank": 30600.0},
        "cash": ["Cash"],
        "all_ledgers": ["Canara Bank", "Axis Bank", "Cash", "Rent", "Meena Traders"],
        "entry_groups": ["Direct Expenses", "Indirect Expenses", "Loans (Liability)"],
        "groups": ["Bank Accounts", "Direct Expenses", "Indirect Expenses", "Loans (Liability)", "Sundry Debtors"],
        "ledger_details": {"Rent": {"parent": "Indirect Expenses"}, "Meena Traders": {"parent": "Sundry Debtors"}},
    })
    monkeypatch.setattr(tally_service, "create_master_if_new",
                        lambda c, k, n, p, billwise=False, host=None, port=None:
                        created_groups.append((c, k, n, p)) or {"success": True, "created": 1, "errors": 0})
    tally_gateway.clear_read_cache()

    led = client.get(f"/api/banking/ledgers?company={CO}", headers=superadmin_headers)
    assert led.status_code == 200
    assert led.json()["ledger_groups"]["Rent"] == "Indirect Expenses"
    assert "Loans (Liability)" in led.json()["entry_groups"]

    rv = upload(client, superadmin_headers).json()
    d = lines_by_date(rv)

    # Blocked group refused before writing to Tally
    bad = post_line(client, superadmin_headers, rv["id"], d["2026-11-15"], kind="other",
                    ledger="Fake Party", new_group="Sundry Debtors")
    assert bad.status_code == 422
    assert created_groups == [] and posting["posted"] == []

    # Custom new group + parent + new ledger under Another ledger
    r1 = post_line(client, superadmin_headers, rv["id"], d["2026-11-15"], kind="other",
                   ledger="Site Tea", new_group="Site Expenses", new_group_parent="Indirect Expenses")
    assert r1.status_code == 200, r1.text
    assert created_groups == [(CO, "GROUP", "Site Expenses", "Indirect Expenses")]
    assert posting["posted"][0]["ledger"] == "Site Tea" and posting["posted"][0]["group"] == "Site Expenses"
    assert r1.json()["posted"]["new_ledger"] is True

    # New ledger directly under an existing Tally group (no extra group created)
    r2 = post_line(client, superadmin_headers, rv["id"], d["2026-11-30"], kind="other",
                   ledger="Term Deposit Interest", new_group="Indirect Incomes")
    assert r2.status_code == 200, r2.text
    assert len(created_groups) == 1
    assert posting["posted"][1]["ledger"] == "Term Deposit Interest" and posting["posted"][1]["group"] == "Indirect Incomes"


def test_post_bulk_creates_group_and_ledger_once_and_can_be_undone(client, superadmin_headers, posting, monkeypatch):
    from backend.app.services import customer_changes
    created_groups, deleted_mids = [], []
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {
        "bank_ledgers": ["Canara Bank", "Axis Bank"],
        "bank_balances": {"Canara Bank": 30600.0},
        "cash": ["Cash"],
        "all_ledgers": ["Canara Bank", "Axis Bank", "Cash", "Rent"],
        "entry_groups": ["Direct Expenses", "Indirect Expenses"],
        "groups": ["Bank Accounts", "Direct Expenses", "Indirect Expenses", "Sundry Debtors"],
        "ledger_details": {"Rent": {"parent": "Indirect Expenses"}},
    })
    monkeypatch.setattr(tally_service, "create_master_if_new",
                        lambda c, k, n, p, billwise=False, host=None, port=None:
                        created_groups.append((c, k, n, p)) or {"success": True, "created": 1, "errors": 0})
    def fake_delete(company, raw, vch_type):
        deleted_mids.append((raw["master_id"], vch_type))
        posting["entries"] = [e for e in posting["entries"] if e["master_id"] != raw["master_id"]]
    monkeypatch.setattr(customer_changes, "delete_voucher", fake_delete)
    tally_gateway.clear_read_cache()

    bulk_rows = [
        ROWS[3],
        ["02/11/26", "NEFT/WILSON JEBA/TMBLH2630629", "2394459", "02/11/26", 5000, None, 25600],
        ["09/11/26", "NEFT/WILLSON JEBA/TMBLH2630999", "2394461", "09/11/26", 5000, None, 20600],
        ["15/11/26", "NEFT CR CUSTOMER", "UTR99887766", "15/11/26", None, 1000, 21600],
    ]
    rv = upload(client, superadmin_headers, bulk_rows).json()
    d = lines_by_date(rv)
    jeba1, jeba2, dep = d["2026-11-02"], d["2026-11-09"], d["2026-11-15"]

    # Mixed Out + In rejected cleanly before touching Tally
    mixed = client.post(url(rv["id"], "/post-bulk"), json={"line_ids": [jeba1["id"], dep["id"]], "kind": "other", "ledger": "Rent"}, headers=superadmin_headers)
    assert mixed.status_code == 422 and "only Money out or only Money in" in mixed.json()["detail"]

    # Blocked group rejected upfront before any Tally write
    bad = client.post(url(rv["id"], "/post-bulk"), json={"line_ids": [jeba1["id"], jeba2["id"]], "kind": "other",
                      "ledger": "New Party", "new_group": "Sundry Debtors"}, headers=superadmin_headers)
    assert bad.status_code == 422 and created_groups == [] and posting["posted"] == []

    # Valid bulk post creates group & ledger once, posts both vouchers on their own bank dates, and records undoable batch
    res = client.post(url(rv["id"], "/post-bulk"), json={
        "line_ids": [jeba1["id"], jeba2["id"]], "kind": "other",
        "ledger": "Field Staff Allowance", "new_group": "Field Expenses", "new_group_parent": "Indirect Expenses",
    }, headers=superadmin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["bulk"]["done"]) == 2 and body["bulk"]["failed"] == [] and body["bulk"]["batch"]
    assert created_groups == [(CO, "GROUP", "Field Expenses", "Indirect Expenses")]
    assert [(p["date"], p["ledger"], p["group"]) for p in posting["posted"]] == [
        ("2026-11-02", "Field Staff Allowance", "Field Expenses"),
        ("2026-11-09", "Field Staff Allowance", ""),
    ]
    assert {lines_by_date(body)[dt]["status"] for dt in ("2026-11-02", "2026-11-09")} == {"matched"}

    # Batch undo deletes both vouchers in Tally by MasterID and restores both bank lines to bank_only
    bid = body["bulk"]["batch"]
    listed = client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"]
    assert listed[0]["id"] == bid and listed[0]["kind"] == "ledger postings" and len(listed[0]["items"]) == 2
    undone = client.post(url(rv["id"], f"/batches/{bid}/undo"), headers=superadmin_headers)
    assert undone.status_code == 200, undone.text
    assert sorted(m for m, _ in deleted_mids) == ["N1", "N2"]
    assert {lines_by_date(undone.json())[dt]["status"] for dt in ("2026-11-02", "2026-11-09")} == {"bank_only"}
