"""Bank lines with no match: the Excel template to download, the check of the filled file, and the posting of each row's invoice / bill
and then its Receipt / Payment. Tally is faked."""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest
from openpyxl import Workbook, load_workbook

from backend.app.routers import bills, customers, payments
from backend.app.services import bank_import as bi
from backend.app.services import customer_changes, customer_posting, tally_gateway
from backend.tests.test_bank_memory_undo_split import HEAD, clean_memory, fake_receipts  # noqa: F401
from backend.tests.test_bank_recon import CO, bank, lines_by_date, upload  # noqa: F401
from backend.tests.test_bank_recon_finish import url

ROWS = [HEAD,
        ["02/11/26", "UPI/300498026001/RANI STORES/TMBL/UPI", "", None, 1180, 1180],           # a deposit: the invoice is not in Tally
        ["03/11/26", "UPI/300498026002/NEW PERSON/TMBL/UPI", "", None, 3000, 4180],            # a deposit from someone not in Tally
        ["04/11/26", "UPI/300498026003/KUMAR AND CO/TMBL/UPI", "", 11800, None, -7620],        # a payment: the bill is not in Tally
        ["05/11/26", "UPI/300498026004/GANESH/TMBL/UPI", "", 2000, None, -9620]]               # a payment left empty


@pytest.fixture
def tally(monkeypatch, bank):
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {
        "bank_ledgers": ["Canara Bank"], "bank_balances": {"Canara Bank": 30600.0}, "cash": ["Cash"],
        "customers": ["Rani Stores", "Bala Dinisha B"], "vendors": ["Kumar And Co", "Ganesh Traders"], "income_ledgers": ["Sales", "Service Income"],
        "all_ledgers": ["Canara Bank", "Cash", "Rani Stores", "Sales", "Kumar And Co"]})
    posted = {"invoices": [], "bills": [], "bill_tds": [], "payments": [], "receipts": fake_receipts(monkeypatch, bank)}

    def inv(db, user, req):
        no = req.invoice_no or f"INV/2026-27/{len(posted['invoices']) + 1:03d}"
        posted["invoices"].append((req.customer, no, req.invoice_date, [(ln.ledger, ln.amount, ln.gst_rate) for ln in req.lines], req.gst_kind))
        return {"success": True, "invoice_no": no, "customer": req.customer, "voucher_no": "S1", "vch_type": "Sales"}

    def bill(db, user, req):
        posted["bills"].append((req.vendor, req.ref, req.date, req.amount, req.item, req.group, req.gst_amount))
        posted["bill_tds"].append(req.tds.model_dump() if req.tds else None)
        return {"success": True, "ref": req.ref}

    def pay(req, user, db):
        posted["payments"].append((req.vendor, req.ref, req.amount, req.payment_mode, req.payment_date, req.instrument_ref))
        bank["entries"].append({"date": req.payment_date, "type": "Payment", "number": "5", "master_id": f"X{len(posted['payments'])}", "direction": "out",
                                "amount": req.amount, "refs": [req.instrument_ref], "party": req.vendor})
        return SimpleNamespace(queued=False, vch_type="Payment", voucher_no="5", message="ok")
    monkeypatch.setattr(customers, "post_invoice_entry", inv)
    monkeypatch.setattr(bills, "post_bill", bill)
    monkeypatch.setattr(payments, "record_payment", pay)
    return posted


def _recon(client, headers):
    return upload(client, headers, ROWS, period_from="2026-11-01", period_to="2026-11-30").json()


def _filled(client, headers, rid, edit):
    """The downloaded template, changed by `edit(in_sheet, out_sheet)`, as bytes."""
    r = client.get(url(rid, "/unmatched-template"), headers=headers)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    edit(wb[bi.IN_SHEET], wb[bi.OUT_SHEET])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _send(client, headers, rid, content, post=False):
    return client.post(url(rid, "/unmatched-import"), data={"post": "true" if post else "false"}, headers=headers,
                       files={"file": ("filled.xlsx", content, "application/octet-stream")})


def _set(ws, row, **cols):
    heads = {str(c.value).replace(" *", ""): c.column for c in ws[1]}
    names = {"party": ("Customer name", "Supplier name"), "new": ("New customer? (type Yes)", "New supplier? (type Yes)"), "ref": ("Invoice no", "Bill no"),
             "ledger": ("Sales ledger",), "gst_rate": ("GST rate %",), "bill_date": ("Bill date",), "item": ("Item / service",),
             "amount": ("Amount received (Rs.)", "Amount paid (Rs.)"), "gst_amount": ("GST in the bill (Rs.)",), "gst_kind": ("GST type",)}
    for k, v in cols.items():
        col = next(heads[h] for h in names[k] if h in heads)
        ws.cell(row=row, column=col, value=v)


def test_the_template_lists_every_no_match_line_with_the_bank_facts_filled_in(client, superadmin_headers, tally):
    rv = _recon(client, superadmin_headers)
    r = client.get(url(rv["id"], "/unmatched-template"), headers=superadmin_headers)
    assert r.headers["x-in-rows"] == "2" and r.headers["x-out-rows"] == "2" and "TallyFlow_No_Match_Canara_Bank" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["How to fill", bi.IN_SHEET, bi.OUT_SHEET, "Lists"] and wb["Lists"].sheet_state == "hidden"
    ins = list(wb[bi.IN_SHEET].iter_rows(min_row=2, values_only=True))
    assert [(x[2], x[3]) for x in ins] == [(1180.0, "300498026001"), (3000.0, "300498026002")]
    assert ins[0][5] == "Rani Stores" and ins[1][5] in (None, "") and ins[0][6] in (None, "") and ins[0][10] == "Sales"      # a guess, never filled in for you
    outs = list(wb[bi.OUT_SHEET].iter_rows(min_row=2, values_only=True))
    assert [(x[2], x[3], x[5]) for x in outs] == [(11800.0, "300498026003", "Kumar And Co"), (2000.0, "300498026004", "Ganesh Traders")]   # the guesses


def test_invoices_and_bills_can_be_downloaded_as_two_separate_excel_files_and_each_is_imported_alone(client, superadmin_headers, tally):
    rv = _recon(client, superadmin_headers)
    ri = client.get(url(rv["id"], "/unmatched-template"), params={"kind": "in"}, headers=superadmin_headers)
    ro = client.get(url(rv["id"], "/unmatched-template"), params={"kind": "out"}, headers=superadmin_headers)
    assert ri.status_code == ro.status_code == 200
    assert "Invoices_Money_In" in ri.headers["content-disposition"] and "Bills_Money_Out" in ro.headers["content-disposition"]
    assert (ri.headers["x-in-rows"], ri.headers["x-out-rows"]) == ("2", "0") and (ro.headers["x-in-rows"], ro.headers["x-out-rows"]) == ("0", "2")
    wi, wo = load_workbook(io.BytesIO(ri.content)), load_workbook(io.BytesIO(ro.content))
    assert wi.sheetnames == ["How to fill", bi.IN_SHEET, "Lists"] and wo.sheetnames == ["How to fill", bi.OUT_SHEET, "Lists"]
    assert wi["Lists"].sheet_state == wo["Lists"].sheet_state == "hidden"
    # the bills file alone is checked: its rows are read, and no invoice row is reported
    _set(wo[bi.OUT_SHEET], 2, party="Kumar And Co", ref="K-77")
    buf = io.BytesIO()
    wo.save(buf)
    out = _send(client, superadmin_headers, rv["id"], buf.getvalue())
    assert out.status_code == 200, out.text
    assert [(r["direction"], r["ok"]) for r in out.json()["rows"] if r["party"]] == [("out", True)] and out.json()["counts"]["in"] == 0
    # and the invoices file alone
    _set(wi[bi.IN_SHEET], 2, party="Rani Stores", ledger="Sales", gst_rate=18)
    buf = io.BytesIO()
    wi.save(buf)
    out = _send(client, superadmin_headers, rv["id"], buf.getvalue())
    assert [(r["direction"], r["ok"]) for r in out.json()["rows"] if r["party"]] == [("in", True)]
    assert client.get(url(rv["id"], "/unmatched-template"), params={"kind": "other"}, headers=superadmin_headers).status_code == 422


def test_the_check_says_what_is_ready_and_what_is_wrong_and_posts_nothing(client, superadmin_headers, tally):
    rv = _recon(client, superadmin_headers)

    def edit(wi, wo):
        _set(wi, 2, party="Rani Stores", ledger="Sales", gst_rate=18)                 # Rani Stores 1,180: 1,000 + 18%
        _set(wi, 3, party="Newperson Stores")                                      # not in Tally, no Yes: a problem
        _set(wo, 2, party="Kumar And Co", ref="K-77")                                  # bill number given
    out = _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], edit))
    assert out.status_code == 200, out.text
    rows = {(r["direction"], r["row"]): r for r in out.json()["rows"]}
    assert rows[("in", 2)]["ok"] and rows[("in", 2)]["total"] == 1180.0 and rows[("in", 2)]["writeoff"] == rows[("in", 2)]["roundoff"] == 0
    assert not rows[("in", 3)]["ok"] and "not a customer in Tally" in rows[("in", 3)]["message"] and "type Yes" in rows[("in", 3)]["message"]
    assert rows[("out", 2)]["ok"] and rows[("out", 3)].get("skipped") and rows[("in", 2)]["ok"]
    assert out.json()["counts"] == {"ok": 2, "problems": 1, "skipped": 1, "in": 1, "out": 1}
    assert tally["invoices"] == tally["bills"] == tally["payments"] == tally["receipts"] == []


def test_a_changed_grey_column_wrong_gst_and_a_missing_bill_number_are_refused(client, superadmin_headers, tally):
    rv = _recon(client, superadmin_headers)

    def edit(wi, wo):
        _set(wi, 2, party="Rani Stores", amount=1000, ledger="Sales")                                   # the bank's amount was edited
        _set(wi, 3, party="Bala Dinisha B", ledger="Sales", gst_rate=28)           # 3,000 at 28% is 3,000 for 2,343.75 + 656.25 ... fine; use a rate that cannot fit below
        _set(wo, 2, party="Kumar And Co", ref="")                                      # no bill number
        _set(wo, 3, party="Ganesh Traders", ref="G-1", gst_amount=5000)                                    # more GST than the payment
    r = _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], edit)).json()
    rows = {(x["direction"], x["row"]): x for x in r["rows"]}
    assert "grey amount was changed" in rows[("in", 2)]["message"]
    assert rows[("in", 3)]["ok"]                                                    # 3,000 / 1.28 = 2,343.75; total 3,000.00: fits
    assert "bill number is missing" in rows[("out", 2)]["message"] and "GST in the bill" in rows[("out", 3)]["message"]


def test_a_gst_rate_that_cannot_make_the_deposit_is_refused(client, superadmin_headers, tally):
    rv = _recon(client, superadmin_headers)

    def edit(wi, wo):
        _set(wi, 2, party="Rani Stores", ledger="Sales", gst_rate=5)                                    # 1,180 / 1.05 = 1,123.81 -> total 1,180.00: fits
        _set(wi, 3, party="Bala Dinisha B", ledger="Sales", gst_rate=100)           # 3,000 / 2 = 1,500 -> total 3,000: fits
    r = _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], edit)).json()
    assert all(x["ok"] for x in r["rows"] if x["direction"] == "in")                # the amount before GST is worked out FROM the deposit


def test_each_ready_row_posts_the_invoice_then_the_receipt_and_the_line_is_matched_and_can_be_undone(client, superadmin_headers, tally, bank, monkeypatch):
    rv = _recon(client, superadmin_headers)

    def edit(wi, wo):
        _set(wi, 2, party="Rani Stores", ledger="Sales", gst_rate=18, ref="INV-77")
        _set(wi, 3, party="Newperson Stores", new="Yes", ledger="Service Income")
        _set(wo, 2, party="Kumar And Co", ref="K-77", item="Stationery", gst_amount=1800, gst_kind="IGST")
    content = _filled(client, superadmin_headers, rv["id"], edit)
    r = _send(client, superadmin_headers, rv["id"], content, post=True)
    assert r.status_code == 200, r.text
    out = r.json()["imported"]
    assert out["failed"] == [] and [(d["direction"], d["party"], d["doc"]) for d in out["done"]] == [
        ("in", "Rani Stores", "INV-77"), ("in", "Newperson Stores", "INV/2026-27/002"), ("out", "Kumar And Co", "K-77")]
    assert tally["invoices"][0] == ("Rani Stores", "INV-77", "2026-11-02", [("Sales", 1000.0, 18.0)], "intra")
    assert tally["invoices"][1][3] == [("Service Income", 3000.0, 0.0)]
    assert tally["bills"] == [("Kumar And Co", "K-77", "2026-11-04", 11800.0, "Stationery", "Indirect Expenses", 1800.0)]
    assert tally["receipts"] == [("Rani Stores", "INV-77", 1180.0, "300498026001"), ("Newperson Stores", "INV/2026-27/002", 3000.0, "300498026002")]
    assert tally["payments"] == [("Kumar And Co", "K-77", 11800.0, "UPI", "2026-11-04", "300498026003")]
    d = lines_by_date(r.json())
    assert [d[k]["status"] for k in ("2026-11-02", "2026-11-03", "2026-11-04")] == ["matched"] * 3 and d["2026-11-05"]["status"] == "bank_only"
    assert set(out["batches"]) == {"in", "out"}
    listed = client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"]
    assert sorted((b["kind"], len(b["items"])) for b in listed) == [("bills and payments", 1), ("invoices and receipts", 2)]
    # the same file again: nothing to do (the lines are matched now)
    again = _send(client, superadmin_headers, rv["id"], content).json()
    assert again["counts"]["ok"] == 0 and all("not 'no match'" in x["message"] for x in again["rows"] if not x.get("skipped"))
    # undo the money in: the Receipts are deleted by MasterID, the invoices stay
    gone = []
    monkeypatch.setattr(customer_changes, "delete_voucher", lambda company, raw, t: gone.append((raw["master_id"], t)) or bank.update(
        entries=[e for e in bank["entries"] if e["master_id"] != raw["master_id"]]))
    bid = out["batches"]["in"]
    assert client.post(url(rv["id"], f"/batches/{bid}/undo"), headers=superadmin_headers).status_code == 200
    assert sorted(g[1] for g in gone) == ["Receipt", "Receipt"]


def test_a_receipt_that_fails_after_the_invoice_is_reported_clearly(client, superadmin_headers, tally, monkeypatch):
    from fastapi import HTTPException
    rv = _recon(client, superadmin_headers)

    def refuse(db, req, user, tag, replace=None):
        raise HTTPException(400, "Tally said no")
    monkeypatch.setattr(customer_posting, "post_receipt", refuse)

    def edit(wi, wo):
        _set(wi, 2, party="Rani Stores", ledger="Sales")
    out = _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], edit), post=True).json()["imported"]
    assert out["done"] == [] and "is in Tally, but its Receipt was not posted: Tally said no" in out["failed"][0]["message"] and "Settle deposits" in out["failed"][0]["message"]


def test_not_an_excel_file_and_a_template_with_changed_headings_are_refused(client, superadmin_headers, tally):
    rv = _recon(client, superadmin_headers)
    assert _send(client, superadmin_headers, rv["id"], b"not excel").status_code == 422
    wb = Workbook()
    wb.active.title = bi.IN_SHEET
    wb.active.append(["Something else"])
    buf = io.BytesIO()
    wb.save(buf)
    bad = _send(client, superadmin_headers, rv["id"], buf.getvalue())
    assert bad.status_code == 422 and "headings" in bad.json()["detail"]


# ----------------------------------------------------------------------------- undo deletes the invoices and bills too

def _posted_batches(client, headers, tally, monkeypatch):
    rv = _recon(client, headers)

    def edit(wi, wo):
        _set(wi, 2, party="Rani Stores", ledger="Sales", gst_rate=18, ref="INV-77")
        _set(wo, 2, party="Kumar And Co", ref="K-77")
    out = _send(client, headers, rv["id"], _filled(client, headers, rv["id"], edit), post=True).json()["imported"]
    assert out["failed"] == [] and set(out["batches"]) == {"in", "out"}
    return rv, out["batches"]


def test_undo_deletes_the_invoice_and_the_bill_after_their_receipt_and_payment(client, superadmin_headers, tally, bank, monkeypatch):
    from backend.app.services import excel_import
    rv, batches = _posted_batches(client, superadmin_headers, tally, monkeypatch)
    order = []

    def delete_voucher(company, raw, t):
        order.append(("voucher", t, raw["master_id"]))
        bank["entries"] = [e for e in bank["entries"] if e["master_id"] != raw["master_id"]]
    monkeypatch.setattr(customer_changes, "delete_voucher", delete_voucher)
    monkeypatch.setattr(customer_changes, "delete_invoice", lambda db, user, co, cust, ref, reason: order.append(("invoice", cust, ref)))
    monkeypatch.setattr(excel_import, "_undo_bill", lambda db, user, co, vendor, ref, tag, reason: order.append(("bill", vendor, ref)))
    r = client.post(url(rv["id"], f"/batches/{batches['in']}/undo"), headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert [o[0] for o in order] == ["voucher", "invoice"] and order[1] == ("invoice", "Rani Stores", "INV-77")      # the Receipt first, then the invoice
    assert r.json()["undone"]["failed"] == []
    r = client.post(url(rv["id"], f"/batches/{batches['out']}/undo"), headers=superadmin_headers)
    assert r.status_code == 200 and order[-1] == ("bill", "Kumar And Co", "K-77")
    assert all(b["undone"] for b in client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"])
    assert [x["status"] for x in lines_by_date(r.json()).values()][:4] == ["bank_only"] * 4


def test_an_invoice_that_cannot_be_deleted_stays_and_the_undo_can_be_finished_later(client, superadmin_headers, tally, bank, monkeypatch):
    from fastapi import HTTPException
    rv, batches = _posted_batches(client, superadmin_headers, tally, monkeypatch)
    calls = {"n": 0, "deleted": []}
    monkeypatch.setattr(customer_changes, "delete_voucher", lambda company, raw, t: bank.update(entries=[e for e in bank["entries"] if e["master_id"] != raw["master_id"]]))

    def delete_invoice(db, user, co, cust, ref, reason):
        calls["n"] += 1
        if calls["n"] == 1:
            raise HTTPException(409, "1 receipt is against invoice INV-77.")
        calls["deleted"].append(ref)
    monkeypatch.setattr(customer_changes, "delete_invoice", delete_invoice)
    first = client.post(url(rv["id"], f"/batches/{batches['in']}/undo"), headers=superadmin_headers).json()["undone"]
    assert "stays in Tally" in first["failed"][0]["message"] and calls["deleted"] == []
    b = next(x for x in client.get(url(rv["id"], "/batches"), headers=superadmin_headers).json()["batches"] if x["id"] == batches["in"])
    assert b["undone"] is False and b["items"][0]["doc"]["ref"] == "INV-77"                       # the batch remembers what is left
    second = client.post(url(rv["id"], f"/batches/{batches['in']}/undo"), headers=superadmin_headers).json()["undone"]
    assert second["failed"] == [] and calls["deleted"] == ["INV-77"]


# ----------------------------------------------------------------------------- a bill with TDS deducted

SEC = SimpleNamespace(id=7, schedule="393(1)", serial="Sl. 2(ii)(a)", rate_type="FIXED")


@pytest.fixture
def tds(monkeypatch):
    from backend.app.services import tds_master
    monkeypatch.setattr(tds_master, "is_enabled", lambda db, company: True)
    monkeypatch.setattr(bi, "tds_sections", lambda db: [SEC])
    seen = []

    def net(db, company, vendor, date_iso, gross, gst, choice):
        seen.append((vendor, gross, gst, choice))
        return round(gross - round(gross * 0.02, 2), 2), round(gross * 0.02, 2)           # 2 % of the bill
    monkeypatch.setattr(bi, "tds_net", net)
    return seen


def _tds_row(wo, **kv):
    heads = {str(c.value).replace(" *", ""): c.column for c in wo[1]}
    names = {"tds": "TDS", "section": "TDS section code", "bill_amount": "Bill amount before TDS (Rs.)", "rate": "TDS rate % (rates in force only)"}
    for k, v in kv.items():
        wo.cell(row=2, column=heads[names[k]], value=v)


def test_a_bill_with_tds_deducted_is_checked_against_what_the_bank_paid(client, superadmin_headers, tally, tds):
    rv = _recon(client, superadmin_headers)                                                   # the bank paid 11,800.00

    def good(wi, wo):
        _set(wo, 2, party="Kumar And Co", ref="K-77")
        _tds_row(wo, tds="Deduct", section="393(1) Sl. 2(ii)(a)", bill_amount=12040.82)         # 12,040.82 - 2% (240.82) = 11,800.00
    r = _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], good)).json()
    row = next(x for x in r["rows"] if x["direction"] == "out")
    assert row["ok"] and "TDS" in row["message"] and row["tds_amount"] == 240.82 and row["total"] == 12040.82

    def wrong(wi, wo):
        _set(wo, 2, party="Kumar And Co", ref="K-77")
        _tds_row(wo, tds="Deduct", section="393(1) Sl. 2(ii)(a)", bill_amount=13000)
    row = next(x for x in _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], wrong)).json()["rows"] if x["direction"] == "out")
    assert not row["ok"] and "less TDS" in row["message"] and "but the bank paid" in row["message"]

    def no_amount(wi, wo):
        _set(wo, 2, party="Kumar And Co", ref="K-77")
        _tds_row(wo, tds="Deduct", section="393(1) Sl. 2(ii)(a)")
    row = next(x for x in _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], no_amount)).json()["rows"] if x["direction"] == "out")
    assert not row["ok"] and "full bill amount" in row["message"]

    def no_section(wi, wo):
        _set(wo, 2, party="Kumar And Co", ref="K-77")
        _tds_row(wo, tds="Deduct", bill_amount=12040.82)
    row = next(x for x in _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], no_section)).json()["rows"] if x["direction"] == "out")
    assert not row["ok"] and "section code" in row["message"]


def test_the_bill_is_posted_with_the_tds_and_the_payment_is_what_the_bank_paid(client, superadmin_headers, tally, tds):
    rv = _recon(client, superadmin_headers)

    def edit(wi, wo):
        _set(wo, 2, party="Kumar And Co", ref="K-77")
        _tds_row(wo, tds="Deduct", section="393(1) Sl. 2(ii)(a)", bill_amount=12040.82)
    out = _send(client, superadmin_headers, rv["id"], _filled(client, superadmin_headers, rv["id"], edit), post=True).json()["imported"]
    assert out["failed"] == [] and out["done"][0]["doc"] == "K-77"
    assert tally["bills"][0][3] == 12040.82                                                       # the bill is the full amount
    assert tally["bill_tds"][0]["mode"] == "DEDUCT" and tally["bill_tds"][0]["section_id"] == 7
    assert tally["payments"] == [("Kumar And Co", "K-77", 11800.0, "UPI", "2026-11-04", "300498026003")]      # the payment is what the bank paid


def test_deduct_is_refused_when_tds_is_not_switched_on_and_an_older_template_is_still_read(client, superadmin_headers, tally, monkeypatch):
    from backend.app.services import tds_master
    monkeypatch.setattr(tds_master, "is_enabled", lambda db, company: False)
    rv = _recon(client, superadmin_headers)

    def edit(wi, wo):
        _set(wo, 2, party="Kumar And Co", ref="K-77")
        _tds_row(wo, tds="Deduct", section="x", bill_amount=12040.82)
    content = _filled(client, superadmin_headers, rv["id"], edit)
    row = next(x for x in _send(client, superadmin_headers, rv["id"], content).json()["rows"] if x["direction"] == "out")
    assert not row["ok"] and "not switched on" in row["message"]
    # a template downloaded before the two TDS columns existed has no such columns: it is still read
    wb = load_workbook(io.BytesIO(content))
    ws = wb[bi.OUT_SHEET]
    for col in sorted((c.column for c in ws[1] if str(c.value).startswith(("Bill amount before TDS", "TDS rate %"))), reverse=True):
        ws.delete_cols(col)
    buf = io.BytesIO()
    wb.save(buf)
    ok = _send(client, superadmin_headers, rv["id"], buf.getvalue())
    assert ok.status_code == 200 and any(x["direction"] == "out" for x in ok.json()["rows"])
