"""Credit days / due dates (Tally's credit period first) and the Dashboard."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from backend.app.models import AppSetting, User
from backend.app.routers import bills as bills_router
from backend.app.routers import dashboard as dashboard_router
from backend.app.services import credit_terms, dashboard, supplier_report, tally_gateway
from backend.tests.test_voucher_folders import BILL, env  # noqa: F401  (fixture)
from src import tally_service


# ----------------------------------------------------------------------------- Tally format

def test_credit_period_written_in_the_form_tally_keeps(monkeypatch):
    sent = []
    monkeypatch.setattr(tally_service, "check_tally_online", lambda h=None, p=None: True)
    monkeypatch.setattr(tally_service, "ensure_master_ledger", lambda *a, **k: None)
    monkeypatch.setattr(tally_service, "send_tally_xml", lambda x, h=None, p=None, **k: sent.append(x) or
                        "<ENVELOPE><BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY></ENVELOPE>")
    monkeypatch.setattr(tally_service, "append_bill_to_excel", lambda **k: None, raising=False)
    tally_service.post_single_bill("PK", "2026-11-01", "Blue Star", item_name="Course", amount=100,
                                   invoice_no="B-1", credit_days=45)
    vouchers = [ET.fromstring(x) for x in sent if b"<VOUCHER" in x]
    el = vouchers[-1].find(".//BILLALLOCATIONS.LIST/BILLCREDITPERIOD")
    # as confirmed on a real TallyPrime: JD = bill date as a Tally day number, P = the period
    assert el.attrib == {"JD": "46326", "P": "45 Days"} and el.text == "45 Days"
    tally_service.post_single_bill("PK", "2026-11-01", "Blue Star", item_name="Course", amount=100, invoice_no="B-2")
    last = [ET.fromstring(x) for x in sent if b"<VOUCHER" in x][-1]
    assert last.find(".//REFERENCE").text == "B-2" and last.find(".//BILLCREDITPERIOD") is None  # none given: Tally's own default


@pytest.mark.parametrize("xml,due", [
    ('<BILLCREDITPERIOD JD="46326" P="45 Days">45 Days</BILLCREDITPERIOD>', "2026-12-16"),
    ('<BILLCREDITPERIOD P="30 Days">30 Days</BILLCREDITPERIOD>', "2026-12-01"),       # no JD: from bill date
    ('<BILLCREDITPERIOD JD="46326" P="16-Dec-2026">16-Dec-2026</BILLCREDITPERIOD>', "2026-12-16"),  # fixed date
    ("<BILLCREDITPERIOD/>", ""),
    ('<BILLCREDITPERIOD P="soon">soon</BILLCREDITPERIOD>', ""),
])
def test_due_date_read_from_tally(xml, due):
    assert tally_service.credit_period_due_date(ET.fromstring(xml), "20261101") == due
    assert tally_service.credit_period_due_date(None, "20261101") == ""


# ----------------------------------------------------------------------------- settings

@pytest.fixture
def clean_terms(TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("credit_days|%")).delete(synchronize_session=False)
        db.commit()
    yield
    with TestingSessionLocal() as db:
        db.query(AppSetting).filter(AppSetting.key.like("credit_days|%")).delete(synchronize_session=False)
        db.commit()


def test_credit_days_settings(client, superadmin_headers, customer_a_headers, clean_terms):
    url = "/api/settings/credit-days"
    assert client.get(url + "?company=QA_Company_A", headers=customer_a_headers).json() == {
        "company": "QA_Company_A", "default": 30, "suppliers": {}}
    body = {"company": "QA_Company_A", "default": 45, "suppliers": {"Blue Star": 60, "Kokila": 0}}
    assert client.put(url, json=body, headers=customer_a_headers).status_code == 403  # admins only
    saved = client.put(url, json=body, headers=superadmin_headers).json()
    assert saved == {"company": "QA_Company_A", "default": 45, "suppliers": {"Blue Star": 60, "Kokila": 0}}
    assert client.get(url + "?company=QA_Company_A", headers=customer_a_headers).json()["default"] == 45
    assert client.get(url + "?company=QA_Company_B", headers=superadmin_headers).json()["default"] == 30  # per company
    assert client.get(url + "?company=QA_Company_B", headers=customer_a_headers).status_code == 403
    bad = client.put(url, json={**body, "suppliers": {"X": 400}}, headers=superadmin_headers)
    assert bad.status_code == 422
    from src.audit_service import get_audit_logs
    log = get_audit_logs(company="QA_Company_A", action="CREDIT_DAYS_CHANGED", limit=5)[0]
    assert "default 30 -> 45 days" in log["diff_summary"] and "Blue Star: default -> 60 days" in log["diff_summary"]


def test_days_for_and_due_date():
    terms = {"default": 30, "suppliers": {"Blue Star": 60}}
    assert credit_terms.days_for(terms, "blue star ") == 60 and credit_terms.days_for(terms, "Kokila") == 30
    assert credit_terms.due_date("2026-11-01", "", terms, "Kokila") == ("2026-12-01", "credit days")
    assert credit_terms.due_date("2026-11-01", "2026-11-20", terms, "Blue Star") == ("2026-11-20", "tally")


# ----------------------------------------------------------------------------- posting

@pytest.fixture
def capture(monkeypatch, env):  # noqa: F811
    calls = []
    inner = bills_router.create_bill_transaction

    def wrap(**kw):
        calls.append(kw)
        return inner(**kw)
    monkeypatch.setattr(bills_router, "create_bill_transaction", wrap)
    monkeypatch.setattr(tally_gateway, "create_bill_transaction", wrap)
    return calls


def test_bill_posts_supplier_credit_days_or_the_typed_ones(client, superadmin_headers, capture, clean_terms, TestingSessionLocal):
    with TestingSessionLocal() as db:
        credit_terms.save_terms(db, "QA_Company_A", {"default": 30, "suppliers": {"Blue Star": 60}},
                                db.query(User).filter(User.username == "superadmin").first())
    assert client.post("/api/bills", json={**BILL, "ref": "CD-1"}, headers=superadmin_headers).status_code == 201
    assert capture[-1]["credit_days"] == 60
    assert client.post("/api/bills", json={**BILL, "ref": "CD-2", "vendor": "Kokila"}, headers=superadmin_headers).status_code == 201
    assert capture[-1]["credit_days"] == 30
    assert client.post("/api/bills", json={**BILL, "ref": "CD-3", "credit_days": 15}, headers=superadmin_headers).status_code == 201
    assert capture[-1]["credit_days"] == 15
    assert client.post("/api/bills", json={**BILL, "ref": "CD-4", "credit_days": 400}, headers=superadmin_headers).status_code == 422


def test_bill_saved_offline_posts_with_credit_days(client, superadmin_headers, capture, env, clean_terms):  # noqa: F811
    env.online = False
    res = client.post("/api/bills", json={**BILL, "ref": "CD-OFF", "credit_days": 21}, headers=superadmin_headers).json()
    assert res.get("queued"), res
    env.online = True
    out = client.post("/api/pending/post", json={}, headers=superadmin_headers).json()
    assert out["posted"] and capture[-1]["credit_days"] == 21 and capture[-1]["ref"] == "CD-OFF"


# ----------------------------------------------------------------------------- report + dashboard

def _bill(vno, ref, d, amt, due_xml_due=""):
    return {"type": "Journal", "voucher_no": vno, "ref": ref, "date": d, "bill_amount": amt, "paid_amount": 0.0,
            "narration": f"Bill {ref}", "item": "Course", "ledgers": ["Course", "X"],
            "allocations": [{"name": ref, "type": "New Ref", "amount": amt, "due_date": due_xml_due}]}


def _pay(vno, target, d, amt, cash=False):
    return {"type": "Payment", "voucher_no": vno, "ref": "", "date": d, "bill_amount": 0.0, "paid_amount": amt,
            "narration": f"Payment ({'Cash' if cash else 'UPI'}) [Against Bill: {target}]",
            "item": "Cash" if cash else "Canara Bank", "ledgers": ["X", "Cash" if cash else "Canara Bank"],
            "allocations": [{"name": target, "type": "Agst Ref", "amount": amt}]}


TODAY = "2026-11-24"
DATA = {
    "Blue Star": [
        _bill("1", "BS-1", "20261001", 5000.0, "2026-11-10"),   # Tally due date: overdue 14 days
        _bill("2", "BS-2", "20261101", 3000.0),                  # 60 credit days -> 31-Dec: later
        _pay("1", "BS-1", "20261105", 1000.0),
        _pay("2", "On Account", "20261110", 9000.0, cash=True),  # cash, above day limit
    ],
    "Kokila": [
        _bill("7", "K-1", "20261028", 2500.0),                   # 30 days -> 27-Nov: due this week
        _bill("8", "K-2", "20261029", 800.0, "2026-11-24"),      # Tally: due today
        _bill("9", "K-3", "20261001", 400.0),                    # paid
        _pay("3", "K-3", "20261102", 400.0, cash=True),
        _pay("4", "K-2", "20261120", 200.0, cash=True),
    ],
    "Paid Co": [_bill("5", "P-1", "20261001", 100.0), _pay("5", "P-1", "20261002", 100.0)],
}
TERMS = {"default": 30, "suppliers": {"Blue Star": 60}}


def test_report_rows_have_due_dates():
    rep = supplier_report.compute("PK", DATA, "2026-10-01", "2026-11-30", today=TODAY, terms=TERMS)
    b = {r["bill_ref"]: r for r in rep["bills"]}
    assert (b["BS-1"]["due_date"], b["BS-1"]["due_source"], b["BS-1"]["overdue_days"]) == ("2026-11-10", "tally", 14)
    assert (b["BS-2"]["due_date"], b["BS-2"]["due_source"], b["BS-2"]["overdue_days"]) == ("2026-12-31", "credit days", None)
    assert b["K-3"]["overdue_days"] is None  # paid


def test_dashboard_tiles_and_lists():
    d = dashboard.compute("PK", DATA, TERMS, {"cash"}, 10000.0, today=TODAY)
    assert d["total_unpaid"] == {"amount": 4000.0 + 3000.0 + 2500.0 + 600.0, "count": 4}
    assert d["overdue"] == {"amount": 4000.0, "count": 1}
    assert d["due_this_week"] == {"amount": 2500.0 + 600.0, "count": 2}  # 24-Nov (today) and 27-Nov
    assert [(s["vendor"], s["unpaid"], s["overdue"], s["bills"]) for s in d["top_suppliers"]] == [
        ("Blue Star", 7000.0, 4000.0, 2), ("Kokila", 3100.0, 0.0, 2)]
    assert [(r["bill_ref"], r["due_date"], r["days"]) for r in d["due_next"]] == [
        ("BS-1", "2026-11-10", -14), ("K-2", "2026-11-24", 0), ("K-1", "2026-11-27", 3)]
    # cash to suppliers in November: 9,000 + 400 + 200; one supplier-day above Rs. 10,000? no (9,000)
    assert d["cash_this_month"] == {"amount": 9600.0, "count": 3, "days_above_limit": 0, "day_limit": 10000.0}
    assert dashboard.compute("PK", DATA, TERMS, {"cash"}, 5000.0, today=TODAY)["cash_this_month"]["days_above_limit"] == 1
    assert d["advances"] == 9000.0 and d["month"] == "Nov 2026"


def test_due_next_keeps_room_for_bills_due_this_week():
    many_late = {"Blue Star": [_bill(str(i), f"L-{i}", "20261001", 100.0, "2026-11-01") for i in range(1, 8)]
                 + [_bill("20", "SOON", "20261101", 50.0, "2026-11-26")]}
    d = dashboard.compute("PK", many_late, TERMS, {"cash"}, 10000.0, today=TODAY)
    refs = [r["bill_ref"] for r in d["due_next"]]
    assert len(refs) == 5 and "SOON" in refs and refs[-1] == "SOON"
    assert d["more_due"] == 3  # 7 overdue + 1 soon, 5 shown
    only_late = {"Blue Star": many_late["Blue Star"][:7]}
    assert len(dashboard.compute("PK", only_late, TERMS, {"cash"}, 10000.0, today=TODAY)["due_next"]) == 5


def test_dashboard_with_nothing_due():
    d = dashboard.compute("PK", {"Paid Co": DATA["Paid Co"]}, TERMS, {"cash"}, 10000.0, today=TODAY)
    assert d["total_unpaid"] == {"amount": 0, "count": 0} and d["top_suppliers"] == [] and d["due_next"] == []


@pytest.fixture
def fake_tally(monkeypatch):
    reads = []
    dashboard_router.clear_cache()
    monkeypatch.setattr(tally_gateway, "ensure_tally_online", lambda: None)
    monkeypatch.setattr(tally_gateway, "fetch_open_companies", lambda: ["QA_Company_A"])
    monkeypatch.setattr(tally_gateway, "fetch_masters", lambda c: {"vendors": list(DATA), "cash": ["Cash"]})

    def tx(company, vendors):
        reads.append(company)
        return {v: DATA.get(v, []) for v in vendors}
    monkeypatch.setattr(tally_gateway, "fetch_supplier_transactions", tx)
    yield reads
    dashboard_router.clear_cache()


def test_dashboard_api_cache_refresh_and_permission(client, superadmin_headers, customer_a_headers, fake_tally,
                                                    clean_terms, TestingSessionLocal):
    url = "/api/dashboard?company=QA_Company_A"
    d = client.get(url, headers=superadmin_headers)
    assert d.status_code == 200, d.text
    assert d.json()["total_unpaid"]["count"] == 4 and d.json()["updated_at"]
    client.get(url, headers=superadmin_headers)
    assert len(fake_tally) == 1  # second look within a minute: no new Tally read
    client.get(url + "&refresh=true", headers=superadmin_headers)
    assert len(fake_tally) == 2
    assert client.get("/api/dashboard?company=Not_Open", headers=superadmin_headers).status_code == 409
    with TestingSessionLocal() as db:
        u = db.query(User).filter(User.username == "qa_customer_a").first()
        old, u.permissions = u.permissions, "add_bill"
        db.commit()
    try:
        assert client.get(url, headers=customer_a_headers).status_code == 403
    finally:
        with TestingSessionLocal() as db:
            db.query(User).filter(User.username == "qa_customer_a").first().permissions = old
            db.commit()
    # changing credit days clears the cached dashboard
    client.put("/api/settings/credit-days", json={"company": "QA_Company_A", "default": 10, "suppliers": {}},
               headers=superadmin_headers)
    assert client.get(url, headers=superadmin_headers).json()["credit_days_default"] == 10
    assert len(fake_tally) == 3
