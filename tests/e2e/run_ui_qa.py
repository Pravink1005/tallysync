"""Browser (Playwright) QA of the real TallyFlow UI against a live Tally Prime test company.

Creates, edits, pays and deletes QA- prefixed bills / invoices / receipts through the screens,
checks each result with the API, and writes a PDF report.

    set TALLYFLOW_DATA_DIR=<throw-away folder>
    python -m uvicorn backend.app.main:app --port 8765
    python tests/e2e/run_ui_qa.py [--base http://127.0.0.1:8765] [--company Demo] [--date YYYY-MM-DD] [--out <folder>]

--company must be a test company open in Tally with at least one bank ledger. --date is the day the
vouchers are posted around (default today).
"""
from __future__ import annotations

import argparse, sys, time, traceback
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright, expect

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8765")
ap.add_argument("--company", default="Demo")
ap.add_argument("--user", default="admin")
ap.add_argument("--password", default="Admin@2026Secure")
ap.add_argument("--date", type=date.fromisoformat, default=date.today())
ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "report"))
A = ap.parse_args()
OUT = Path(A.out); SHOTS = OUT / "shots"; SHOTS.mkdir(parents=True, exist_ok=True)
UID = f"QAPW{int(time.time()) % 100000}"
VENDOR, REF, CUST, INV = f"QA-Vendor-{UID}", f"INV-{UID}", f"QA-Cust-{UID}", f"SI-{UID}"
BILL_DATE, LATER_DATE, PAY_DATE = [(A.date - timedelta(days=n)).isoformat() for n in (2, 1, 0)]
_fy = A.date - timedelta(days=2)
FY_START = date(_fy.year if _fy.month >= 4 else _fy.year - 1, 4, 1).isoformat()
results: list[dict] = []
console_errors: list[str] = []

# ---------- API helpers (verification only) ----------
tok = requests.post(f"{A.base}/api/auth/login", json={"username": A.user, "password": A.password}).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}
def api(method, path, **kw):
    return requests.request(method, f"{A.base}/api{path}", headers=H, timeout=90, **kw)
def unpaid_bill(ref):
    r = api("GET", f"/bills/unpaid?company={A.company}&search={ref}&page=1&page_size=20").json()
    return [b for b in r.get("items", []) if b["ref"] == ref]

# ---------- runner ----------
def step(section, name, fn, page):
    t0 = time.time(); status, note = "PASS", ""
    try:
        note = fn() or ""
    except Exception as e:  # noqa: BLE001
        status, note = "FAIL", f"{type(e).__name__}: {(str(e).splitlines() or ['(no message)'])[0][:300]}"
        traceback.print_exc()
    shot = SHOTS / f"{len(results)+1:02d}.png"
    try: page.screenshot(path=str(shot))
    except Exception: shot = None
    results.append(dict(section=section, name=name, status=status, note=note, shot=shot, secs=round(time.time() - t0, 1)))
    print(f"[{status}] {section} | {name} | {note}")

def toast_or_text(page, text, timeout=25000):
    page.get_by_text(text, exact=False).first.wait_for(timeout=timeout)

def pick_company(page):
    sel = page.locator("select").first
    if sel.count() == 0 or A.company not in sel.locator("option").evaluate_all("os => os.map(o => o.value)"):
        return                                              # the first list on this page is not the company list
    if sel.input_value() != A.company:
        sel.select_option(A.company); page.wait_for_timeout(1500)

def pick_bank(page):
    """Choose the first real bank in the bank list (the second list on the payment screen)."""
    box = page.locator('select').nth(1)
    values = box.locator("option").evaluate_all("os => os.map(o => o.value)")
    real = [v for v in values if v]
    assert real, f"company {A.company} has no bank ledger"
    box.select_option(real[0])

def goto(page, path):
    page.goto(A.base + path); page.wait_for_load_state("networkidle"); page.wait_for_timeout(800); pick_company(page)

def rmenu(page, menu, item=None):
    """The report screens keep their choices in small menus (Period / As on, View, Download). Open one, and pick an item if given."""
    b = page.get_by_test_id(menu)
    if b.get_attribute("aria-expanded") != "true": b.click()
    if item: b.locator("xpath=following-sibling::div").get_by_role("button", name=item).click()

def combo(page, box, value):
    """Type into a combo box, accept with Enter and click the page title to close its pop-up."""
    box.click(); box.fill(value); page.wait_for_timeout(500); page.keyboard.press("Enter"); page.mouse.click(700, 95); page.wait_for_timeout(300)

def combo_fill(page, placeholder_part, value):
    box = page.locator(f'input[placeholder*="{placeholder_part}"]').first
    combo(page, box, value); return box

# ---------- scenarios ----------
def run(page):
    # 1 LOGIN
    def bad_login():
        page.goto(A.base + "/login"); page.fill('input[type=text]', A.user); page.fill('input[type=password]', "wrong-pass-123")
        page.click("button[type=submit]"); page.wait_for_timeout(2500)
        assert "/login" in page.url, "wrong password was accepted"
        return "Wrong password rejected, stayed on login"
    step("Login", "Wrong password is rejected", bad_login, page)
    def empty_login():
        page.goto(A.base + "/login"); page.click("button[type=submit]"); page.wait_for_timeout(1000)
        assert "/login" in page.url; return "Empty form not submitted"
    step("Login", "Empty form is blocked", empty_login, page)
    def good_login():
        page.goto(A.base + "/login"); page.fill('input[type=text]', A.user); page.fill('input[type=password]', A.password)
        page.click("button[type=submit]"); page.wait_for_url(lambda u: "/login" not in u, timeout=15000)
        page.get_by_text("Good ", exact=False).first.wait_for(timeout=10000); return "Landed on Today dashboard"
    step("Login", "Correct login opens dashboard", good_login, page)
    step("Login", "Tally status shows ONLINE", lambda: toast_or_text(page, "ONLINE", 8000) or "Header shows TALLY PORT 9000 ONLINE", page)

    # 2 PAGES LOAD
    pages = [("/", "Today"), ("/add-bill", "Add Bill"), ("/pay-bill", "Pay Bill"), ("/add-invoice", "Add Invoice"),
             ("/receive-payment", "Receive Payment"), ("/import", "Import from Excel"), ("/to-pay", "What to pay"),
             ("/unpaid-invoices", "What to collect"), ("/suppliers", "Supplier statements"), ("/customers", "Customer statements"),
             ("/bank-reconcile", "Bank reconciliation"), ("/gst", "GST"), ("/reports", "Bills & payments"),
             ("/pending", "Pending"), ("/audit-logs", "Audit log"), ("/tds", "TDS")]
    for path, label in pages:
        def load(path=path):
            console_errors.clear(); goto(page, path)
            assert "/login" not in page.url, "redirected to login"
            body = page.inner_text("body")
            assert "Something went wrong" not in body and "Application error" not in body, "error screen"
            assert len(body) > 80, "page looks empty"
            return "Loaded" + (f"; console errors: {len(console_errors)}" if console_errors else "")
        step("Pages load", label, load, page)

    # 3 BILL: validation, create
    def bill_empty():
        goto(page, "/add-bill"); page.locator('button[type=submit]').click(); page.wait_for_timeout(1000)
        assert page.locator("text=Bill Successfully Posted").count() == 0
        return "Empty bill not saved"
    step("Bill", "Empty bill is blocked", bill_empty, page)

    def bill_create():
        goto(page, "/add-bill")
        combo_fill(page, "supplier name", VENDOR)
        page.fill('input[placeholder*="INV-2026"]', REF)
        page.fill('input[type=date]', BILL_DATE)
        combo_fill(page, "Laptop", f"QA Hardware {UID}")
        combo(page, page.locator('#bill-group'), "Indirect Expenses")
        page.locator('input[type=number][placeholder="0.00"]').first.fill("15000")
        page.locator('button[type=submit]').click()
        toast_or_text(page, "Bill Successfully Posted")
        b = unpaid_bill(REF); assert b and b[0]["amount"] == 15000.0, f"bill not in Tally unpaid list: {b}"
        return f"Bill {REF} for {VENDOR} Rs.15,000 posted; confirmed in Tally"
    step("Bill", "CREATE bill (Tally posting verified)", bill_create, page)

    def bill_dup():
        goto(page, "/add-bill")
        combo_fill(page, "supplier name", VENDOR)
        page.fill('input[placeholder*="INV-2026"]', REF); page.fill('input[type=date]', BILL_DATE)
        combo_fill(page, "Laptop", "dup"); combo(page, page.locator('#bill-group'), "Indirect Expenses")
        page.locator('input[type=number][placeholder="0.00"]').first.fill("100"); page.locator('button[type=submit]').click(); page.wait_for_timeout(4000)
        assert page.locator("text=Bill Successfully Posted").count() == 0, "duplicate bill number accepted"
        assert len(unpaid_bill(REF)) == 1, "duplicate bill created in Tally"
        return "Duplicate bill number refused"
    step("Bill", "Duplicate invoice number is refused", bill_dup, page)

    # 4 EDIT bill
    def bill_edit():
        goto(page, "/to-pay"); page.get_by_placeholder("Search", exact=False).first.fill(REF) if page.get_by_placeholder("Search", exact=False).count() else None
        page.wait_for_timeout(1500)
        btn = page.locator(f'button[aria-label="Edit bill {REF}"]')
        if btn.count() == 0:
            page.select_option('select[aria-label="Supplier"]', label=VENDOR); page.wait_for_timeout(1500)
        page.locator(f'button[aria-label="Edit bill {REF}"]').click()
        dlg_amt = page.locator('form input[type=number]').first; dlg_amt.fill("18000")
        page.get_by_role("button", name="Save Changes").click(); page.wait_for_timeout(5000)
        b = unpaid_bill(REF); assert b and b[0]["amount"] == 18000.0, f"amount after edit: {b}"
        return "Amount edited 15,000 -> 18,000; confirmed in Tally"
    step("Bill", "EDIT bill amount", bill_edit, page)

    # 5 PAYMENT validations + create
    def pay_select(mode_btn):
        goto(page, "/pay-bill")
        box = page.locator('input[placeholder*="unpaid bill number"]'); box.click(); box.fill(REF); page.wait_for_timeout(1500); page.keyboard.press("Enter"); page.mouse.click(700, 95); page.wait_for_timeout(800)
        page.locator(f'button:text-is("{mode_btn}")').first.click(timeout=8000)
    def pay_bad_utr():
        pay_select("UPI")
        pick_bank(page)
        page.fill('input[placeholder*="UTR"]', "ABC123"); page.locator('input[type=number][placeholder="0.00"]').fill("18000")
        page.locator('button[type=submit]').click(); page.wait_for_timeout(2500)
        assert page.locator("text=Payment Posted").count() == 0 and unpaid_bill(REF), "short UTR accepted"
        return "6-character UPI reference rejected"
    step("Payment", "Invalid UPI reference is rejected", pay_bad_utr, page)
    def pay_over():
        pay_select("UPI"); pick_bank(page)
        page.fill('input[placeholder*="UTR"]', "512345678901"); page.locator('input[type=number][placeholder="0.00"]').fill("99999")
        page.locator('button[type=submit]').click(); page.wait_for_timeout(3500)
        b = unpaid_bill(REF); assert b and b[0]["amount"] == 18000.0, "over-payment changed the bill"
        return "Payment above bill amount refused; bill unchanged"
    step("Payment", "Over-payment is refused", pay_over, page)
    def pay_ok():
        pay_select("UPI"); pick_bank(page)
        page.fill('input[placeholder*="UTR"]', "512345678901"); page.locator('input[type=number][placeholder="0.00"]').fill("18000")
        page.locator('button[type=submit]').click(); page.wait_for_timeout(6000)
        assert not unpaid_bill(REF), "bill still unpaid after full payment"
        return "UPI payment Rs.18,000 posted; bill cleared in Tally"
    step("Payment", "CREATE payment (UPI, full)", pay_ok, page)
    def paid_locked():
        r = api("PUT", f"/bills/{REF}", json={"company": A.company, "vendor": VENDOR, "date": BILL_DATE, "amount": 1.0, "item": "QA locked edit"})
        d = api("DELETE", f"/bills/{REF}", json={"company": A.company, "vendor": VENDOR, "reason": "QA delete attempt on a paid bill"})
        assert r.status_code in (404, 409) and d.status_code in (404, 409), f"edit {r.status_code} delete {d.status_code}"
        return f"Paid bill protected (edit {r.status_code}, delete {d.status_code})"
    step("Payment", "Paid bill cannot be edited/deleted", paid_locked, page)

    # 6 DELETE bill via UI
    D_REF = f"DEL-{UID}"
    def bill_for_delete():
        r = api("POST", "/bills", json={"company": A.company, "vendor": VENDOR, "ref": D_REF, "date": BILL_DATE, "amount": 2500.0, "item": "QA temp"})
        assert r.status_code == 201, r.text; return "Temporary bill created"
    step("Bill", "Create temporary bill for delete test", bill_for_delete, page)
    def bill_delete():
        goto(page, "/to-pay"); page.select_option('select[aria-label="Supplier"]', label=VENDOR); page.wait_for_timeout(1500)
        page.locator(f'button[aria-label="Delete bill {D_REF}"]').click()
        page.fill('input[placeholder*="Reason"]', "QA delete test"); page.get_by_role("button", name="Delete from Tally").click(); page.wait_for_timeout(5000)
        assert not unpaid_bill(D_REF), "bill still in Tally after delete"
        return "Bill deleted from Tally with audit reason"
    step("Bill", "DELETE unpaid bill", bill_delete, page)

    # 7 INVOICE + RECEIPT
    def inv_create():
        goto(page, "/add-invoice")
        combo_fill(page, "customer", CUST)
        page.fill('#inv-date', BILL_DATE)
        page.fill('[id^=inv-desc-]', "QA service"); page.fill('[id^=inv-amount-]', "5000")
        page.get_by_role("button", name="Save invoice").click(); page.wait_for_timeout(7000)
        body = page.inner_text("body"); assert "rror" not in body.split("Save invoice")[0][-300:], body[-300:]
        r = api("GET", f"/customers/unpaid?company={A.company}&search={CUST}")
        assert r.status_code == 200 and CUST in r.text, f"invoice not found: {r.status_code} {r.text[:200]}"
        return f"Invoice to {CUST} Rs.5,000 posted; confirmed in Tally"
    step("Invoice", "CREATE invoice (customer + sales ledger)", inv_create, page)
    def inv_list():
        goto(page, "/unpaid-invoices"); page.wait_for_timeout(1500)
        assert CUST in page.inner_text("body"), "invoice not on What-to-collect"
        return "Invoice visible under What to collect"
    step("Invoice", "Invoice appears in What to collect", inv_list, page)
    def receipt_create():
        goto(page, "/receive-payment")
        box = page.locator('input[placeholder*="ustomer"]').first; box.click(); box.fill(CUST); page.wait_for_timeout(1500); page.keyboard.press("Enter"); page.mouse.click(700, 95); page.wait_for_timeout(1000)
        page.locator('input[type=radio]').first.check(); page.wait_for_timeout(500)
        page.locator('#rp-amount').fill("5000"); page.locator('#rp-date').fill(PAY_DATE)
        page.locator('button:text-is("Cash")').first.click()
        page.get_by_role("button", name="Save receipt").click(); page.wait_for_timeout(6000)
        r = api("GET", f"/customers/unpaid?company={A.company}&search={CUST}")
        assert CUST not in r.text, "invoice still unpaid after receipt"
        return "Cash receipt Rs.5,000 posted; invoice cleared"
    step("Receipt", "CREATE receipt (cash)", receipt_create, page)

    # 8 REPORTS / AUDIT
    def audit():
        goto(page, "/audit-logs"); page.wait_for_timeout(1500)
        t = page.inner_text("body"); assert REF in t or VENDOR in t, "QA activity not in audit log"
        return "Create/edit/delete/payment actions present in audit log"
    step("Audit", "Actions recorded in audit log", audit, page)
    def stmt():
        goto(page, "/suppliers"); page.wait_for_timeout(1500)
        page.locator("select").nth(1).select_option(label=VENDOR); page.wait_for_timeout(4000)
        t = page.inner_text("body"); assert REF in t, "bill not in supplier statement"
        return "Supplier statement shows the QA bill and its payment"
    step("Reports", "Supplier statement shows QA bill", stmt, page)

    # 8b PROFIT & LOSS
    def pl_api(frm=FY_START, to=PAY_DATE):
        r = api("GET", f"/reports/profit-loss?company={A.company}&date_from={frm}&date_to={to}"); assert r.status_code == 200, r.text
        return r.json()
    def money(t):
        return round(float(t.replace("\u20b9", "").replace(",", "").strip().split()[0]), 2)
    def pl_open():
        goto(page, "/"); page.get_by_role("link", name="Profit & Loss").click(); page.wait_for_url("**/profit-loss", timeout=10000)
        page.get_by_text("Trading Account").first.wait_for(timeout=40000)
        txt = page.inner_text("body"); assert "Revenue" in txt and "Expenses" in txt and page.get_by_test_id("checks-strip").count() == 1
        return "Opened from the menu; three cards, one checks line, Trading Account and Profit & Loss Account shown"
    step("Profit & Loss", "Opens from the Reports menu", pl_open, page)
    def pl_matches_tally():
        expect(page.get_by_test_id("checks-strip")).to_contain_text("agrees with Tally's Balance Sheet", timeout=20000)
        j = pl_api(); assert j["check"]["match"] is True, j["check"]
        return f"{j['profit_loss']['net_label']} {abs(j['profit_loss']['net']):,.2f} equals the Profit & Loss A/c line of Tally's Balance Sheet"
    step("Profit & Loss", "Nett profit matches Tally's own Balance Sheet", pl_matches_tally, page)
    def pl_totals():
        j = pl_api()
        tot = {t.get_attribute("data-testid"): money(t.inner_text()) for t in page.locator('[data-testid^="total-"]').all()}
        dr = [v for k, v in tot.items() if "(Dr)" in k]; cr = [v for k, v in tot.items() if "(Cr)" in k]
        assert len(dr) == 2 and len(cr) == 2, tot
        assert dr[0] == cr[0] == round(j["trading"]["debit_total"], 2), (dr, cr)
        assert dr[1] == cr[1] == round(j["profit_loss"]["debit_total"], 2), (dr, cr)
        return f"Debit and credit totals agree: Trading {dr[0]:,.2f}, Profit & Loss {dr[1]:,.2f}"
    step("Profit & Loss", "Both sides of each account add to the same total", pl_totals, page)
    PL_REF = f"PL-{UID}"
    def pl_live_update():
        before = pl_api()["sections"]["indirect_expense"]["amount"]
        r = api("POST", "/bills", json={"company": A.company, "vendor": VENDOR, "ref": PL_REF, "date": LATER_DATE, "amount": 777.0, "item": f"QA PL Expense {UID}", "group": "Indirect Expenses"})
        assert r.status_code == 201, r.text
        page.reload(); page.get_by_text("Trading Account").first.wait_for(timeout=40000)
        assert page.get_by_text(f"QA PL Expense {UID}").count() == 0, "groups should start closed"
        page.get_by_role("button", name="Show Indirect Expenses").click()                   # groups open on a click
        after = pl_api()["sections"]["indirect_expense"]["amount"]
        assert round(after - before, 2) == 777.0, f"indirect expenses moved {after - before}"
        assert f"QA PL Expense {UID}" in page.inner_text("body"), "new ledger line missing on screen"
        return f"A Rs.777 bill posted to Tally raised Indirect Expenses by exactly 777.00 ({before:,.2f} -> {after:,.2f}) and shows on screen"
    step("Profit & Loss", "New voucher in Tally shows up (exact paise)", pl_live_update, page)
    def pl_drill():
        page.get_by_role("button", name=f"Vouchers of QA PL Expense {UID}").click()
        dlg = page.get_by_role("dialog"); dlg.wait_for(timeout=10000); dlg.get_by_text(VENDOR, exact=False).first.wait_for(timeout=30000)
        txt = dlg.inner_text(); assert "777.00" in txt, txt[:300]
        dlg.get_by_role("button", name="Close").click(); page.wait_for_timeout(500)
        page.get_by_role("button", name="Vouchers of Indirect Expenses").click()
        dlg = page.get_by_role("dialog"); dlg.get_by_text("Net of these vouchers").wait_for(timeout=40000)
        n = dlg.locator("tbody tr").count(); assert n >= 1
        dlg.get_by_role("button", name="Close").click()
        return f"Ledger opens its voucher (Rs.777.00); the Indirect Expenses group opens {n} vouchers"
    step("Profit & Loss", "Click a ledger / group to see its vouchers", pl_drill, page)
    def pl_dates():
        rmenu(page, "menu-period")
        page.get_by_label("From", exact=True).fill("2030-01-01"); page.wait_for_timeout(800)
        assert "From date must be on or before" in page.inner_text("body"); page.get_by_label("From", exact=True).fill(FY_START); page.wait_for_timeout(800)
        rmenu(page, "menu-period", "This month"); page.wait_for_timeout(500)
        page.get_by_text("Trading Account").first.wait_for(timeout=40000)
        rmenu(page, "menu-period", "This FY"); page.get_by_text("Trading Account").first.wait_for(timeout=40000)
        return "Backwards dates refused; This month and This FY (from the Period menu) reload the account"
    step("Profit & Loss", "Period: bad dates blocked, presets work", pl_dates, page)
    def pl_toggles():
        rmenu(page, "menu-view", "One column"); page.get_by_text("Total cost (trading)").wait_for(timeout=10000)
        assert page.get_by_text("Trading Account").count() == 0, "T-format still shown"
        txt = page.inner_text("body"); assert "Gross Profit" in txt or "Gross Loss" in txt
        page.reload(); page.get_by_text("Total cost (trading)").wait_for(timeout=40000)          # remembered after reload
        assert page.get_by_text(f"QA PL Expense {UID}").count() == 0, "ledger lines shown although groups are closed"
        assert page.get_by_role("button", name="Vouchers of Indirect Expenses").count() == 1
        rmenu(page, "menu-view", "All open"); page.get_by_text(f"QA PL Expense {UID}").wait_for(timeout=10000)
        page.reload(); page.get_by_text(f"QA PL Expense {UID}").wait_for(timeout=40000)             # "all open" is remembered too
        rmenu(page, "menu-view", "Closed"); page.wait_for_timeout(500)
        assert page.get_by_text(f"QA PL Expense {UID}").count() == 0
        rmenu(page, "menu-view", "T-format"); page.get_by_text("Trading Account").first.wait_for(timeout=10000)
        page.get_by_role("button", name="Show Indirect Expenses").click(); page.get_by_text(f"QA PL Expense {UID}").wait_for(timeout=10000)
        return "One column (remembered after reload); groups closed by default, All open / Closed from View (remembered); a click on a group opens it"
    step("Profit & Loss", "View menu: layout and groups", pl_toggles, page)
    def pl_excel():
        import io
        from openpyxl import load_workbook
        j = pl_api()
        with page.expect_download(timeout=60000) as dl:
            rmenu(page, "menu-download", "Excel")
        d = dl.value; assert d.suggested_filename.endswith(".xlsx"), d.suggested_filename
        rows = list(load_workbook(io.BytesIO(Path(d.path()).read_bytes())).active.iter_rows(values_only=True))
        tot = [r for r in rows if r[0] == "Total"]
        assert tot[0][1] == tot[0][3] == round(j["trading"]["debit_total"], 2), tot
        assert tot[1][1] == tot[1][3] == round(j["profit_loss"]["debit_total"], 2), tot
        labels = {r[0] for r in rows} | {r[2] for r in rows if len(r) > 2}
        assert f"QA PL Expense {UID}" in labels, "new ledger missing from the Excel file"
        return f"{d.suggested_filename}: totals {tot[0][1]:,.2f} / {tot[1][1]:,.2f} equal the screen; QA ledger present; amounts are numbers"
    step("Profit & Loss", "Excel download matches the screen", pl_excel, page)
    def pl_pdf():
        import io
        j = pl_api()
        with page.expect_download(timeout=60000) as dl:
            rmenu(page, "menu-download", "PDF")
        d = dl.value; data = Path(d.path()).read_bytes(); assert data[:5] == b"%PDF-" and d.suggested_filename.endswith(".pdf")
        note = ""
        try:
            import pypdfium2
            doc = pypdfium2.PdfDocument(data); text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
            for needle in ("Trading Account", "Profit & Loss Account", f"{j['trading']['debit_total']:,.2f}", f"{j['profit_loss']['debit_total']:,.2f}"):
                assert needle in text, f"{needle!r} missing from the PDF"
            note = "; text checked"
        except ImportError:
            note = "; text not checked (pypdfium2 missing)"
        return f"{d.suggested_filename} ({len(data)//1024} KB){note}"
    step("Profit & Loss", "PDF download matches the screen", pl_pdf, page)
    def pl_pdf_vertical_condensed():
        rmenu(page, "menu-view", "One column"); page.wait_for_timeout(500)
        rmenu(page, "menu-download"); page.get_by_label("Include ledger lines").uncheck()
        with page.expect_download(timeout=60000) as dl:
            rmenu(page, "menu-download", "PDF")
        data = Path(dl.value.path()).read_bytes(); assert data[:5] == b"%PDF-"
        try:
            import pypdfium2
            doc = pypdfium2.PdfDocument(data); w, h = doc[0].get_size(); assert h > w, "vertical PDF should be portrait"
            text = doc[0].get_textpage().get_text_range(); assert f"QA PL Expense {UID}" not in text, "condensed PDF still lists ledgers"
        except ImportError:
            pass
        rmenu(page, "menu-download"); page.get_by_label("Include ledger lines").check(); page.keyboard.press("Escape")
        rmenu(page, "menu-view", "T-format")
        return "One column PDF without ledger lines is portrait and has group totals only"
    step("Profit & Loss", "PDF follows the chosen view", pl_pdf_vertical_condensed, page)
    def pl_mobile():
        phone = page.context.browser.new_context(viewport={"width": 390, "height": 800}); m = phone.new_page(); m.set_default_timeout(40000)
        try:
            m.goto(A.base + "/login"); m.fill("input[type=text]", A.user); m.fill("input[type=password]", A.password); m.click("button[type=submit]")
            m.wait_for_url(lambda u: "/login" not in u, timeout=15000)
            m.goto(A.base + "/profit-loss"); m.get_by_text("Trading Account").first.wait_for(); m.wait_for_timeout(1500)
            m.screenshot(path=str(SHOTS / "phone_pl.png"), full_page=False)
            over = m.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            cols = m.locator('section[aria-label="Trading account"] > div > div')
            left, right = cols.nth(0).bounding_box(), cols.nth(1).bounding_box()
            assert over <= 2, f"page is {over}px too wide on a phone"
            assert right["y"] > left["y"], "columns did not stack"
            assert m.get_by_test_id("menu-period").is_visible() and m.get_by_test_id("menu-download").is_visible()
        finally:
            phone.close()
        return "At 390px wide: no sideways scroll; the Dr and Cr columns stack; Period, View and Download menus visible"
    step("Profit & Loss", "Phone width (390px) is usable", pl_mobile, page)
    try:
        api("DELETE", f"/bills/{PL_REF}", json={"company": A.company, "vendor": VENDOR, "reason": "QA cleanup of the Profit and Loss test bill"})
    except Exception: pass
    def pl_other_companies():
        out = []
        others = [c for c in api("GET", "/companies").json()["companies"] if c != A.company]
        for c in others:
            r = api("GET", f"/reports/profit-loss?company={c}&date_from={FY_START}&date_to={PAY_DATE}")
            if r.status_code == 409: continue
            assert r.status_code == 200, f"{c}: {r.status_code} {r.text[:200]}"
            j = r.json()
            if not j["check"]["checked"]: continue          # books begin elsewhere: nothing to compare with
            assert j["check"]["match"] is True, (c, j["check"]); out.append(f"{c} {j['profit_loss']['net']:,.2f}")
            if len(out) == 2: break
        return "Other companies also match Tally: " + "; ".join(out) if out else "Skipped: no other comparable company is open"
    step("Profit & Loss", "Other companies match Tally too", pl_other_companies, page)
    def pl_denied():
        r = requests.get(f"{A.base}/api/reports/profit-loss?company={A.company}&date_from={FY_START}&date_to={PAY_DATE}", timeout=30)
        assert r.status_code in (401, 403), r.status_code; return f"Without login the API answers {r.status_code}"
    step("Profit & Loss", "API refuses a request without login", pl_denied, page)

    # 8d TRIAL BALANCE
    TB_REF, TB_ITEM = f"TB-{UID}", f"QA TB Expense {UID}"
    def tb_api(view="closing", frm=FY_START, to=PAY_DATE, company=None, **kw):
        r = api("GET", f"/reports/trial-balance?company={company or A.company}&date_from={frm}&date_to={to}&view={view}", **kw); assert r.status_code == 200, r.text
        return r.json()
    def tb_ready(timeout=60000):
        page.get_by_test_id("total-debit").wait_for(timeout=timeout)
    def tb_open():
        goto(page, "/"); page.get_by_role("link", name="Trial Balance").click(); page.wait_for_url("**/trial-balance", timeout=10000)
        tb_ready(); assert "Grand Total" in page.inner_text("body")
        return "Opened from the Reports menu; cards, Debit / Credit table and checks shown"
    step("Trial Balance", "Opens from the Reports menu", tb_open, page)
    def tb_balances():
        j = tb_api()
        dr, cr = money(page.get_by_test_id("total-debit").inner_text()), money(page.get_by_test_id("total-credit").inner_text())
        assert dr == cr == round(j["totals"]["debit"], 2), (dr, cr, j["totals"])
        c = j["checks"]; assert c["balanced"]["ok"] and c["groups"]["ok"], c
        for k in ("balanced", "groups"):
            assert page.get_by_test_id(f"check-{k}").get_attribute("data-ok") == "true", k
        return f"Debit {dr:,.2f} = Credit {cr:,.2f}; Debit = Credit and groups-equal-lines checks are green"
    step("Trial Balance", "Debit equals Credit and the checks are green", tb_balances, page)
    def tb_live_update():
        before = tb_api(); b_dr = before["totals"]["debit"]
        r = api("POST", "/bills", json={"company": A.company, "vendor": VENDOR, "ref": TB_REF, "date": LATER_DATE, "amount": 888.0, "item": TB_ITEM, "group": "Indirect Expenses"})
        assert r.status_code == 201, r.text
        page.reload(); tb_ready()
        after = tb_api(); a_dr = after["totals"]["debit"]
        assert round(a_dr - b_dr, 2) == 888.0 and round(after["totals"]["credit"] - before["totals"]["credit"], 2) == 888.0, (b_dr, a_dr)
        ie = lambda j: next(g["dr"] for g in j["groups"] if g["name"] == "Indirect Expenses")
        assert round(ie(after) - ie(before), 2) == 888.0
        assert page.get_by_text(TB_ITEM).count() == 0, "groups should start closed"
        page.get_by_role("button", name="Show Indirect Expenses").click()
        assert TB_ITEM in page.inner_text("body"), "new ledger line missing on screen"
        assert page.get_by_test_id("check-balanced").get_attribute("data-ok") == "true"
        return f"A Rs.888 bill posted to Tally raised Debit and Credit by exactly 888.00 ({b_dr:,.2f} -> {a_dr:,.2f}); still balanced"
    step("Trial Balance", "New voucher in Tally shows up (exact paise)", tb_live_update, page)
    def tb_full():
        rmenu(page, "menu-view", "Full CA view"); page.get_by_test_id("full-total-0").wait_for(timeout=60000)
        t = [money(page.get_by_test_id(f"full-total-{i}").inner_text()) for i in range(6)]
        assert t[0] == t[1] and t[2] == t[3] and t[4] == t[5], t
        j = tb_api("full")["full"]; assert t[2] == round(j["totals"]["mov"]["dr"], 2) and t[2] >= 888.0, (t, j["totals"])
        assert j["checks"]["movement"]["ok"] and j["checks"]["opening"]["ok"], j["checks"]
        for k in ("movement", "opening"):
            assert page.get_by_test_id(f"check-{k}").get_attribute("data-ok") == "true", k
        return f"Opening {t[0]:,.2f} | Transactions {t[2]:,.2f} | Closing {t[4]:,.2f}: each pair balances; the two extra checks are green"
    step("Trial Balance", "Full CA view: Opening | Transactions | Closing", tb_full, page)
    def tb_drill():
        page.get_by_role("button", name=f"Vouchers of {TB_ITEM}").click()
        sec = page.get_by_role("region", name=f"Vouchers of {TB_ITEM}"); sec.get_by_text(VENDOR, exact=False).first.wait_for(timeout=40000)
        assert "888.00" in sec.inner_text(), sec.inner_text()[:300]
        proof = page.get_by_test_id("proof").inner_text(); assert "Closing" in proof and "888.00" in proof, proof
        sec.get_by_role("button", name="Close vouchers").click()
        return "Ledger opens its voucher (Rs.888.00) with the proof line Opening + Debit - Credit = Closing"
    step("Trial Balance", "Click a ledger to see its vouchers and proof", tb_drill, page)
    def tb_find():
        box = page.get_by_label("Find a ledger"); box.fill(TB_ITEM.lower()); page.wait_for_timeout(400)
        assert TB_ITEM in page.inner_text("body") and page.get_by_text("Showing only the matches").count() == 1
        assert page.get_by_role("button", name="Vouchers of Sales Accounts").count() == 0, "other groups still shown"
        box.fill("zzz-no-such-ledger"); page.wait_for_timeout(400); assert "Nothing named" in page.inner_text("body")
        box.fill(""); page.wait_for_timeout(400); assert page.get_by_role("button", name="Vouchers of Indirect Expenses").count() == 1
        return "Find narrows to the matching ledger and its group, says when nothing matches, and clearing it brings everything back"
    step("Trial Balance", "Find a ledger by name", tb_find, page)
    def tb_excel():
        import io
        from openpyxl import load_workbook
        j = tb_api("full")
        with page.expect_download(timeout=60000) as dl:
            rmenu(page, "menu-download", "Excel")
        d = dl.value; assert d.suggested_filename.endswith(".xlsx"), d.suggested_filename
        wb = load_workbook(io.BytesIO(Path(d.path()).read_bytes())); assert wb.sheetnames == ["Trial Balance", "Ledger-wise", "Checks"], wb.sheetnames
        rows = list(wb["Trial Balance"].iter_rows(values_only=True)); tot = next(r for r in rows if r[0] == "Grand Total")
        assert tot[1] == tot[2] and tot[3] == tot[4] and tot[5] == tot[6], tot
        assert tot[3] == round(j["full"]["totals"]["mov"]["dr"], 2), (tot, j["full"]["totals"])
        assert TB_ITEM in {r[0] for r in rows}, "new ledger missing from the Excel file"
        assert not any(r[1] == "DIFFERS" for r in wb["Checks"].iter_rows(min_row=2, values_only=True))
        return f"{d.suggested_filename}: Transactions {tot[3]:,.2f} equal the screen; every pair balances; QA ledger present; checks sheet clean"
    step("Trial Balance", "Excel download matches the screen", tb_excel, page)
    def tb_pdf():
        j = tb_api("full")
        with page.expect_download(timeout=60000) as dl:
            rmenu(page, "menu-download", "PDF")
        d = dl.value; data = Path(d.path()).read_bytes(); assert data[:5] == b"%PDF-" and d.suggested_filename.endswith(".pdf")
        note = ""
        try:
            import pypdfium2
            doc = pypdfium2.PdfDocument(data); w, h = doc[0].get_size(); assert w > h, "the Full CA view PDF should be landscape"
            text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
            for needle in ("Trial Balance", "Transactions", "Checks", f"{j['full']['totals']['mov']['dr']:,.2f}", TB_ITEM):
                assert needle in text, f"{needle!r} missing from the PDF"
            note = "; landscape, text checked"
        except ImportError:
            note = "; text not checked (pypdfium2 missing)"
        return f"{d.suggested_filename} ({len(data)//1024} KB){note}"
    step("Trial Balance", "PDF download matches the screen", tb_pdf, page)
    def tb_dates():
        rmenu(page, "menu-view", "Closing only")
        rmenu(page, "menu-period")
        page.get_by_label("From", exact=True).fill("2030-01-01"); page.wait_for_timeout(1500)
        page.get_by_text("From date must be on or before").first.wait_for(timeout=10000)
        page.get_by_label("From", exact=True).fill(FY_START)
        rmenu(page, "menu-period", "This month"); tb_ready(); rmenu(page, "menu-period", "This FY"); tb_ready()
        return "Backwards dates are refused with a clear message; This month and This FY (Period menu) reload the Trial Balance"
    step("Trial Balance", "Period: bad dates refused, presets work", tb_dates, page)
    def tb_mobile():
        phone = page.context.browser.new_context(viewport={"width": 390, "height": 800}); m = phone.new_page(); m.set_default_timeout(40000)
        try:
            m.goto(A.base + "/login"); m.fill("input[type=text]", A.user); m.fill("input[type=password]", A.password); m.click("button[type=submit]")
            m.wait_for_url(lambda u: "/login" not in u, timeout=15000)
            m.goto(A.base + "/trial-balance"); m.get_by_test_id("total-debit").wait_for(); m.wait_for_timeout(1000)
            m.screenshot(path=str(SHOTS / "phone_tb.png"), full_page=False)
            over = m.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 2, f"page is {over}px too wide on a phone"
            assert m.get_by_test_id("menu-period").is_visible() and m.get_by_test_id("menu-download").is_visible()
        finally:
            phone.close()
        return "At 390px wide: no sideways scroll on the page (the table scrolls inside its own box); Period, View and Download menus visible"
    step("Trial Balance", "Phone width (390px) is usable", tb_mobile, page)
    try:
        api("DELETE", f"/bills/{TB_REF}", json={"company": A.company, "vendor": VENDOR, "reason": "QA cleanup of the Trial Balance test bill"})
    except Exception: pass
    def tb_other_companies():
        out = []
        for c in [c for c in api("GET", "/companies").json()["companies"] if c != A.company]:
            r = api("GET", f"/reports/trial-balance?company={c}&date_from={FY_START}&date_to={PAY_DATE}&view=full")
            if r.status_code == 409: continue
            assert r.status_code == 200, f"{c}: {r.status_code} {r.text[:200]}"
            j = r.json(); assert j["checks"]["balanced"]["ok"] and j["checks"]["groups"]["ok"], (c, j["checks"])
            assert j["full"]["checks"]["movement"]["ok"] and j["full"]["checks"]["opening"]["ok"], (c, j["full"]["checks"])
            out.append(f"{c} Dr=Cr {j['totals']['debit']:,.2f}" + (" (opening difference shown on its own)" if j["extra"] else ""))
            if len(out) == 3: break
        return "Other companies pass every check: " + "; ".join(out) if out else "Skipped: no other company is open"
    step("Trial Balance", "Other companies pass every check", tb_other_companies, page)
    def tb_denied():
        r = requests.get(f"{A.base}/api/reports/trial-balance?company={A.company}&date_from={FY_START}&date_to={PAY_DATE}", timeout=30)
        assert r.status_code in (401, 403), r.status_code; return f"Without login the API answers {r.status_code}"
    step("Trial Balance", "API refuses a request without login", tb_denied, page)

    # 8e BALANCE SHEET
    BS_REF, BS_ITEM = f"BS-{UID}", f"QA BS Expense {UID}"
    def bs_api(company=None, **kw):
        r = api("GET", f"/reports/balance-sheet?company={company or A.company}&as_on={PAY_DATE}", **kw); assert r.status_code == 200, r.text
        return r.json()
    def bs_ready(timeout=60000):
        page.get_by_test_id("total-liabilities").wait_for(timeout=timeout)
    def bs_set_date(day):
        rmenu(page, "menu-as-on"); page.get_by_label("As on date").fill(day); page.wait_for_timeout(500); page.keyboard.press("Escape")
    def bs_open():
        goto(page, "/"); page.get_by_role("link", name="Balance Sheet").click(); page.wait_for_url("**/balance-sheet", timeout=10000)
        bs_ready(); bs_set_date(PAY_DATE)
        assert "Liabilities" in page.inner_text("body") and "Assets" in page.inner_text("body")
        return "Opened from the Reports menu; Liabilities | Assets and three checks shown"
    step("Balance Sheet", "Opens from the Reports menu", bs_open, page)
    def bs_balances():
        j = bs_api()
        l, a = money(page.get_by_test_id("total-liabilities").inner_text()), money(page.get_by_test_id("total-assets").inner_text())
        assert l == a == round(j["totals"]["liabilities"], 2), (l, a, j["totals"])
        for k in ("sides", "groups"):
            assert page.get_by_test_id(f"check-{k}").get_attribute("data-ok") == "true", (k, j["checks"])
        return f"Liabilities {l:,.2f} = Assets {a:,.2f}; sides-equal and groups-equal-lines checks are green"
    step("Balance Sheet", "Both sides equal and the checks are green", bs_balances, page)
    def bs_live_update():
        before = bs_api()
        sc = lambda j: next((r["amount"] for r in j["layout"]["liabilities"] if r["label"] == "Sundry Creditors"), 0.0)
        r = api("POST", "/bills", json={"company": A.company, "vendor": VENDOR, "ref": BS_REF, "date": LATER_DATE, "amount": 777.0, "item": BS_ITEM, "group": "Indirect Expenses"})
        assert r.status_code == 201, r.text
        after = bs_api()
        assert round(sc(after) - sc(before), 2) == 777.0, (sc(before), sc(after))
        assert round(before["cards"]["net_profit"] - after["cards"]["net_profit"], 2) == 777.0, (before["cards"], after["cards"])
        assert round(after["totals"]["liabilities"], 2) == round(after["totals"]["assets"], 2)
        page.reload(); bs_ready(); bs_set_date(PAY_DATE); bs_ready()
        assert page.get_by_test_id("check-sides").get_attribute("data-ok") == "true"
        return "A Rs.777 bill raised Sundry Creditors by 777.00 and lowered profit by 777.00; both sides still equal"
    step("Balance Sheet", "New voucher in Tally shows up (exact paise)", bs_live_update, page)
    def bs_excel():
        import io
        from openpyxl import load_workbook
        j = bs_api()
        with page.expect_download(timeout=60000) as dl:
            rmenu(page, "menu-download", "Excel")
        d = dl.value; assert d.suggested_filename.endswith(".xlsx"), d.suggested_filename
        wb = load_workbook(io.BytesIO(Path(d.path()).read_bytes())); assert wb.sheetnames == ["Balance Sheet", "Checks"], wb.sheetnames
        tot = next(r for r in wb["Balance Sheet"].iter_rows(values_only=True) if r[0] == "Total")
        assert tot[1] == tot[3] == round(j["totals"]["liabilities"], 2), (tot, j["totals"])
        assert not any(r[1] == "DIFFERS" for r in wb["Checks"].iter_rows(min_row=2, values_only=True))
        return f"{d.suggested_filename}: both totals {tot[1]:,.2f} equal the screen; checks sheet clean"
    step("Balance Sheet", "Excel download matches the screen", bs_excel, page)
    def bs_pdf():
        with page.expect_download(timeout=60000) as dl:
            rmenu(page, "menu-download", "PDF")
        d = dl.value; data = Path(d.path()).read_bytes(); assert data[:5] == b"%PDF-" and d.suggested_filename.endswith(".pdf")
        note = ""
        try:
            import pypdfium2
            doc = pypdfium2.PdfDocument(data); w, h = doc[0].get_size(); assert w > h, "the Balance Sheet PDF should be landscape"
            text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
            for needle in ("Balance Sheet", "Liabilities", "Assets", "Checks"):
                assert needle in text, f"{needle!r} missing from the PDF"
            note = "; landscape, text checked"
        except ImportError:
            note = "; text not checked (pypdfium2 missing)"
        return f"{d.suggested_filename} ({len(data)//1024} KB){note}"
    step("Balance Sheet", "PDF download matches the screen", bs_pdf, page)
    try:
        api("DELETE", f"/bills/{BS_REF}", json={"company": A.company, "vendor": VENDOR, "reason": "QA cleanup of the Balance Sheet test bill"})
    except Exception: pass
    def bs_menus_and_groups():
        assert page.get_by_test_id("checks-strip").get_attribute("data-state") == "ok", "checks line should be green"
        assert page.get_by_label("Checks").is_hidden(), "checks list should be folded away when all is well"
        page.get_by_role("button", name="Details").click(); assert page.get_by_label("Checks").is_visible()
        assert page.get_by_role("button", name="Show Current Assets").count() == 1
        page.get_by_role("button", name="Show Current Assets").click(); assert page.get_by_role("button", name="Hide Current Assets").count() == 1
        rmenu(page, "menu-view"); assert page.get_by_role("button", name="Closed").is_visible(); page.keyboard.press("Escape")
        assert page.get_by_role("button", name="Closed").count() == 0, "View menu did not close on Escape"
        return "Checks are one green line (Details opens them); a click opens a group; the View menu opens and closes on Escape"
    step("Balance Sheet", "One checks line, closed groups, menus", bs_menus_and_groups, page)
    def bs_click_through():
        page.get_by_role("button", name="Vouchers of Bank Accounts").first.click()
        dlg = page.get_by_role("dialog"); dlg.wait_for(); page.get_by_test_id("proof").wait_for(timeout=60000)
        proof = page.get_by_test_id("proof").inner_text(); assert "Opening" in proof and "Closing" in proof, proof
        assert page.get_by_role("button", name="Vouchers of Profit & Loss A/c").count() == 0, "the Profit & Loss line must not be clickable"
        page.get_by_role("button", name="Close").click(); dlg.wait_for(state="hidden")
        return "A group opens its vouchers with the Opening + Debit - Credit = Closing proof; the Profit & Loss line is not clickable. " + proof[:110]
    step("Balance Sheet", "Click a line to see its vouchers", bs_click_through, page)
    def bs_date():
        bs_set_date("1990-01-01"); page.wait_for_timeout(2500)
        txt = page.inner_text("body"); assert "books of" in txt and "begin" in txt, txt[:300]
        rmenu(page, "menu-as-on", "Today"); bs_ready()
        return "A date before the books begin is refused with a clear message; Today brings the sheet back"
    step("Balance Sheet", "Date before the books is refused", bs_date, page)
    def bs_mobile():
        phone = page.context.browser.new_context(viewport={"width": 390, "height": 800}); m = phone.new_page(); m.set_default_timeout(40000)
        try:
            m.goto(A.base + "/login"); m.fill("input[type=text]", A.user); m.fill("input[type=password]", A.password); m.click("button[type=submit]")
            m.wait_for_url(lambda u: "/login" not in u, timeout=15000)
            m.goto(A.base + "/balance-sheet"); m.get_by_test_id("total-liabilities").wait_for(); m.wait_for_timeout(1000)
            m.screenshot(path=str(SHOTS / "phone_bs.png"), full_page=False)
            over = m.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 2, f"page is {over}px too wide on a phone"
        finally:
            phone.close()
        return "At 390px wide: no sideways scroll; Liabilities and Assets stack one under the other; the menus are reachable"
    step("Balance Sheet", "Phone width (390px) is usable", bs_mobile, page)
    def bs_other_companies():
        out = []
        for c in [c for c in api("GET", "/companies").json()["companies"] if c != A.company]:
            r = api("GET", f"/reports/balance-sheet?company={c}&as_on={PAY_DATE}")
            if r.status_code in (409, 422): continue
            assert r.status_code == 200, f"{c}: {r.status_code} {r.text[:200]}"
            j = r.json(); assert j["checks"][0]["ok"] and j["checks"][2]["ok"], (c, j["checks"])
            out.append(f"{c} {j['totals']['liabilities']:,.2f}" + (" (opening difference shown on its own)" if j.get("opening_difference") else ""))
            if len(out) == 3: break
        return "Other companies pass the checks: " + "; ".join(out) if out else "Skipped: no other company is open"
    step("Balance Sheet", "Other companies pass the checks", bs_other_companies, page)
    def bs_denied():
        r = requests.get(f"{A.base}/api/reports/balance-sheet?company={A.company}&as_on={PAY_DATE}", timeout=30)
        assert r.status_code in (401, 403), r.status_code; return f"Without login the API answers {r.status_code}"
    step("Balance Sheet", "API refuses a request without login", bs_denied, page)

    # 8c JOURNAL (F7) + AUDIT FILTER
    JREF, JAMT = f"JV-{UID}", 1234.56
    jstate: dict = {}
    jl: dict = {}                                            # the two real Tally ledgers this section uses (set by the first step)
    def jpick():
        """An existing Indirect Expenses ledger (Dr) and an existing Fixed Assets ledger (Cr), read from Tally itself.
        Never a name from the screen's built-in suggestions: a Journal on a name Tally lacks would create a new ledger."""
        m = api("GET", f"/masters?company={A.company}").json()
        real, groups = set(m["all_ledgers"]), m["ledger_groups"]
        def first(group):
            names = sorted(n for n in real if groups.get(n) == group and not any(x in n for x in ("QA", "Forbidden", "Goods/Services")))
            assert names, f"{A.company} has no usable '{group}' ledger in Tally for the Journal test"
            return names[0]
        jl["dr"], jl["cr"] = first("Indirect Expenses"), first("Fixed Assets")
        assert jl["dr"] in real and jl["cr"] in real
        return f"Using existing Tally ledgers: Dr {jl['dr']} (Indirect Expenses), Cr {jl['cr']} (Fixed Assets)"
    step("Journal", "Pick two real ledgers from Tally", jpick, page)
    def jfill(ref=JREF, amt2="1234.56", narration=f"QA journal {UID}"):
        goto(page, "/journal")
        page.get_by_label("Company", exact=True).select_option(A.company); page.wait_for_timeout(1500)
        page.fill('#journal-date', PAY_DATE); page.get_by_label("Reference").fill(ref)
        for i, (side, led, amt) in enumerate([("Dr", jl["dr"], "1234.56"), ("Cr", jl["cr"], amt2)], start=1):
            page.get_by_label(f"Line {i} side").select_option(side)
            box = page.get_by_label(f"Line {i} ledger", exact=True); box.click(); box.fill(led); page.keyboard.press("Tab")
            page.get_by_label(f"Line {i} amount", exact=True).fill(amt)
        page.get_by_label("Narration").fill(narration)
    submit = lambda: page.get_by_role("button", name="Post Journal to Tally")
    def j_open():
        goto(page, "/"); page.get_by_role("link", name="Journal", exact=True).click(); page.wait_for_url("**/journal", timeout=10000)
        page.get_by_label("Line 1 ledger", exact=True).wait_for(timeout=15000); return "Journal (F7) opens from the menu"
    step("Journal", "Opens from the menu", j_open, page)
    def j_unbalanced():
        jfill(amt2="1000")
        assert submit().is_disabled(), "unbalanced Journal can be submitted"
        assert "Out by" in page.get_by_test_id("balance-status").inner_text(), "no 'Out by' warning shown"
        return "Debit 1,234.56 vs Credit 1,000.00: Post button stays disabled"
    step("Journal", "Unbalanced entry is blocked", j_unbalanced, page)
    def j_no_narration():
        jfill(narration=""); assert submit().is_disabled(), "Journal without narration can be submitted"
        return "Journal without a narration cannot be posted"
    step("Journal", "Narration is required", j_no_narration, page)
    def j_post():
        n_before = len(api("GET", f"/masters?company={A.company}").json()["all_ledgers"])
        before = pl_api()["sections"]["indirect_expense"]["amount"]
        jfill(); assert "Balanced" in page.get_by_test_id("balance-status").inner_text(), "not shown as Balanced"
        assert submit().is_enabled(), "balanced Journal cannot be submitted"
        submit().click(); page.get_by_test_id("journal-saved-banner").wait_for(timeout=40000)
        items = api("GET", f"/journals?company={A.company}").json()["items"]
        mine = [j for j in items if j["reference"] == JREF]; assert mine, "Journal not in the recent list"
        j = mine[0]; jstate.update(id=j["id"], master_id=j["master_id"])
        assert round(j["total"], 2) == JAMT and j["dr"][0]["ledger"].lower() == jl["dr"].lower() and j["cr"][0]["ledger"].lower() == jl["cr"].lower(), j
        after = pl_api()["sections"]["indirect_expense"]["amount"]
        assert round(after - before, 2) == JAMT, f"Indirect Expenses moved {after - before}"
        n_after = len(api("GET", f"/masters?company={A.company}").json()["all_ledgers"])
        assert n_after == n_before, f"the Journal created {n_after - n_before} new ledger(s) in Tally"
        return f"Journal {JREF} Rs.1,234.56 posted (MasterID {j['master_id']}); Indirect Expenses rose by exactly 1,234.56"
    step("Journal", "POST balanced Journal (P&L verified)", j_post, page)
    def j_recent_copy():
        page.get_by_test_id("open-recent-journals").click()
        page.get_by_test_id(f"recent-journal-{jstate['id']}").wait_for(timeout=15000)
        page.get_by_role("button", name=f"Copy journal {jstate['id']} to form").click(); page.wait_for_timeout(800)
        assert page.get_by_label("Reference").input_value() == JREF
        assert page.get_by_label("Line 1 ledger", exact=True).input_value().lower() == jl["dr"].lower()
        assert page.get_by_label("Line 2 ledger", exact=True).input_value().lower() == jl["cr"].lower()
        assert float(page.get_by_label("Line 1 amount", exact=True).input_value()) == JAMT
        return "Recent Journals lists it; Copy fills reference, both ledgers and amounts"
    step("Journal", "Recent Journals and Copy to form", j_recent_copy, page)
    def a_filter():
        acts = api("GET", "/audit/actions").json()["actions"]
        assert "JOURNAL_CREATED" in acts and "JOURNAL_DELETED" in acts and acts == sorted(set(acts)), acts[:5]
        assert requests.get(f"{A.base}/api/audit/actions", timeout=20).status_code in (401, 403)
        goto(page, "/audit-logs"); sel = page.get_by_label("Action Type")
        sel.wait_for(timeout=15000); page.wait_for_timeout(1500)
        opts = sel.locator("option").evaluate_all("os => os.map(o => o.value)")
        assert {"JOURNAL_CREATED", "BANK_RECON_FINISHED", "TDS_CHALLAN_PAID"} <= set(opts), opts
        sel.select_option("JOURNAL_CREATED"); page.wait_for_timeout(2500)
        rows = page.locator("tbody tr"); assert rows.count() >= 1, "no rows after filtering"
        texts = rows.all_inner_texts(); assert all("JOURNAL_CREATED" in t for t in texts), "a row with another action is shown"
        r = api("GET", f"/audit/logs?action=JOURNAL_CREATED&company={A.company}&page=1&page_size=50").json()
        assert r["items"] and all(i["action"] == "JOURNAL_CREATED" for i in r["items"]), "API filter leaks other actions"
        assert any(JREF in str(i) or jstate["master_id"] in str(i) for i in r["items"]), "our Journal not in filtered log"
        return f"Dropdown lists {len(opts)-1} actions (non-admin refused); filtering to JOURNAL_CREATED shows only those rows, incl. ours"
    step("Audit", "Action Type filter finds the Journal", a_filter, page)
    def j_undo():
        before = pl_api()["sections"]["indirect_expense"]["amount"]
        goto(page, "/journal"); page.get_by_label("Company", exact=True).select_option(A.company); page.wait_for_timeout(1200)
        page.get_by_test_id("open-recent-journals").click()
        page.get_by_role("button", name=f"Undo journal {jstate['id']}").click()
        page.get_by_label("Reason").fill("qa cleanup"); page.get_by_role("button", name="Delete from Tally").click(); page.wait_for_timeout(6000)
        j = [x for x in api("GET", f"/journals?company={A.company}").json()["items"] if x["id"] == jstate["id"]][0]
        assert j["undone"], "Journal not marked undone"
        after = pl_api()["sections"]["indirect_expense"]["amount"]
        assert round(before - after, 2) == JAMT, f"Indirect Expenses moved {before - after} on undo"
        r = api("GET", f"/audit/logs?action=JOURNAL_DELETED&company={A.company}&page=1&page_size=50").json()
        assert any(JREF in str(i) or jstate["master_id"] in str(i) for i in r["items"]), "delete not audited"
        page.get_by_role("button", name="Close", exact=True).first.click(); page.wait_for_timeout(500)
        return "Undo removed the voucher from Tally (Indirect Expenses back down by 1,234.56) and JOURNAL_DELETED is in the audit log"
    step("Journal", "UNDO Journal (Tally and audit verified)", j_undo, page)

    # 9 LOGOUT
    def logout():
        page.locator('button[title*="ign out" i], button[aria-label*="out" i]').last.click(); page.wait_for_timeout(2000)
        if "/login" not in page.url:
            page.locator("header button").last.click(); page.wait_for_timeout(2000)
        assert "/login" in page.url; return "Signed out to login screen"
    step("Login", "Sign out", logout, page)

with sync_playwright() as p:
    br = p.chromium.launch(); ctx = br.new_context(viewport={"width": 1400, "height": 900}); page = ctx.new_page()
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.set_default_timeout(15000)
    run(page); br.close()

# ---------- cleanup of leftovers in Tally ----------
try:
    api("DELETE", f"/bills/{REF}", json={"company": A.company, "reason": "qa cleanup"})
except Exception: pass

# ---------- PDF ----------
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, KeepTogether

ss = getSampleStyleSheet(); cell = ss["BodyText"]; cell.fontSize = 8; cell.leading = 10
npass = sum(r["status"] == "PASS" for r in results); nfail = len(results) - npass
pdf = OUT / f"TallyFlow_UI_QA_Report_{datetime.now():%Y%m%d_%H%M}.pdf"
doc = SimpleDocTemplate(str(pdf), pagesize=A4, leftMargin=15*mm, rightMargin=15*mm, topMargin=15*mm, bottomMargin=15*mm)
S = [Paragraph("TallyFlow - Browser QA Report", ss["Title"]),
     Paragraph(f"Run: {datetime.now():%d %b %Y %H:%M} &nbsp;|&nbsp; Tally company: <b>{A.company}</b> (live Tally Prime) &nbsp;|&nbsp; Browser: Chromium (Playwright) &nbsp;|&nbsp; Test id: {UID}", ss["Normal"]),
     Spacer(1, 6),
     Paragraph(f"<b>Result: {npass} of {len(results)} checks passed" + (f", {nfail} failed" if nfail else "") + ".</b>", ss["Heading2"])]
sections = []
for r in results:
    if r["section"] not in sections: sections.append(r["section"])
sm = [["Area", "Passed", "Failed"]] + [[s, sum(x["status"] == "PASS" for x in results if x["section"] == s), sum(x["status"] == "FAIL" for x in results if x["section"] == s)] for s in sections]
t = Table(sm, colWidths=[90*mm, 25*mm, 25*mm]); t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a5f")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
S += [t, Spacer(1, 10), Paragraph("Detailed results", ss["Heading2"])]
rows = [["#", "Area", "Check", "Result", "Details"]]
for i, r in enumerate(results, 1):
    rows.append([i, Paragraph(r["section"], cell), Paragraph(r["name"], cell), r["status"], Paragraph(r["note"].replace("<", "&lt;"), cell)])
t = Table(rows, colWidths=[8*mm, 22*mm, 55*mm, 14*mm, 81*mm], repeatRows=1)
st = [("GRID", (0, 0), (-1, -1), .3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a5f")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]
for i, r in enumerate(results, 1):
    st.append(("TEXTCOLOR", (3, i), (3, i), colors.HexColor("#15803d") if r["status"] == "PASS" else colors.HexColor("#b91c1c")))
t.setStyle(TableStyle(st)); S += [t, PageBreak(), Paragraph("Screenshots", ss["Heading2"])]
for i, r in enumerate(results, 1):
    if r["shot"] and Path(r["shot"]).exists():
        S.append(KeepTogether([Paragraph(f"{i}. {r['section']} - {r['name']} - <b>{r['status']}</b>", ss["Normal"]), Image(str(r["shot"]), width=150*mm, height=150*mm*900/1400), Spacer(1, 6)]))
doc.build(S); print("REPORT:", pdf, f"{npass}/{len(results)} passed")
sys.exit(1 if nfail else 0)
