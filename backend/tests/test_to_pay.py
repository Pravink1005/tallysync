"""What to pay: open supplier bills plus TDS deducted but not yet paid to the government."""

from __future__ import annotations

from datetime import datetime

import pytest

from backend.app.models import TdsDeposit, TdsEntry
from backend.app.services import to_pay

CO = "QA_Company_A"


def _entry(i: str, bill_date: str, tds: float, outcome: str = "DEDUCTED", status: str = "posted", supplier: str = "S", pan: str = None) -> TdsEntry:
    return TdsEntry(id=i, company=CO, supplier=supplier, pan=pan, invoice_no="INV-" + i, group_key=supplier.lower(), tax_year="2026-27", bill_date=bill_date, gross_amount=1000, gst_amount=0,
                    base_amount=1000, mode="DEDUCT", outcome=outcome, rate=10, reason="r", tds_amount=tds, net_payable=1000 - tds,
                    choice="{}", warnings="[]", snapshot="{}", status=status, created_by="t", created_at=datetime.now())


@pytest.fixture
def clean(TestingSessionLocal, monkeypatch):
    from backend.app.services import tally_gateway
    bills = [
        {"company": CO, "vendor": "Late Ltd", "ref": "L-1", "date": "20261001", "amount": 500.0, "original_amount": 500.0, "tally_due": "20261101"},
        {"company": CO, "vendor": "Soon Ltd", "ref": "S-1", "date": "20261101", "amount": 700.0, "original_amount": 700.0, "tally_due": "20261203"},
        {"company": CO, "vendor": "Far Ltd", "ref": "F-1", "date": "20261120", "amount": 900.0, "original_amount": 900.0, "tally_due": "20270301"},
    ]
    monkeypatch.setattr(tally_gateway, "fetch_unpaid_bills_or_last_known", lambda c: ([dict(b) for b in bills], None))
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.query(TdsDeposit).delete()
        db.commit()
    yield
    with TestingSessionLocal() as db:
        db.query(TdsEntry).filter(TdsEntry.company == CO).delete()
        db.query(TdsDeposit).delete()
        db.commit()


def test_tds_due_dates():
    assert to_pay.tds_due_date("2026-10") == "2026-11-07"
    assert to_pay.tds_due_date("2026-12") == "2027-01-07"
    assert to_pay.tds_due_date("2027-03") == "2027-04-30"   # March is the exception


def test_bills_are_grouped_by_how_soon_they_are_due(client, superadmin_headers, clean, TestingSessionLocal):
    with TestingSessionLocal() as db:
        rep = to_pay.build(db, CO, today="2026-11-30")
    by = {i["ref"]: i for i in rep["items"]}
    assert by["L-1"]["due_date"] == "2026-11-01" and by["L-1"]["status"] == "late" and by["L-1"]["overdue_days"] == 29
    assert by["S-1"]["status"] == "week" and by["F-1"]["status"] == "later"
    t = rep["totals"]
    assert (t["total"], t["late"], t["week"], t["later"], t["suppliers"], t["government"]) == (2100.0, 500.0, 700.0, 900.0, 2100.0, 0)
    b = by["L-1"]["bill"]                                                      # what Edit / Delete need
    assert (b["vendor"], b["ref"], b["amount"], b["company"], b["pending"], b["partially_paid"]) == ("Late Ltd", "L-1", 500.0, CO, False, False)
    assert b["item"] == "Goods/Services" and b["group"] == "Fixed Assets" and b["tds_outcome"] is None
    assert [i["ref"] for i in rep["items"]] == ["L-1", "S-1", "F-1"]  # soonest due first


def test_tds_is_listed_per_month_and_can_be_ticked_paid(client, superadmin_headers, clean, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.add_all([_entry("TDS-A", "2026-10-05", 100), _entry("TDS-B", "2026-10-20", 50), _entry("TDS-C", "2026-11-02", 70),
                    _entry("TDS-D", "2026-11-03", 999, outcome="BELOW_THRESHOLD"), _entry("TDS-E", "2026-11-04", 999, status="void")])
        db.commit()
        rep = to_pay.build(db, CO, kind="government", today="2026-11-30")
    tds = {i["ref"]: i for i in rep["items"]}
    assert set(tds) == {"2026-10", "2026-11"}
    assert tds["2026-10"]["amount"] == 150 and tds["2026-10"]["status"] == "late" and tds["2026-10"]["due_date"] == "2026-11-07"
    assert tds["2026-11"]["amount"] == 70 and tds["2026-11"]["due_date"] == "2026-12-07" and tds["2026-11"]["status"] == "later"
    r = client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-10", "paid": True}, headers=superadmin_headers)
    assert r.status_code == 200
    with TestingSessionLocal() as db:
        rep = to_pay.build(db, CO, kind="government", today="2026-11-30")
    assert {i["ref"]: i["status"] for i in rep["items"]}["2026-10"] == "paid" and rep["totals"]["total"] == 70   # paid is left out of the totals
    client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-10", "paid": False}, headers=superadmin_headers)
    with TestingSessionLocal() as db:
        assert to_pay.build(db, CO, kind="government", today="2026-11-30")["totals"]["total"] == 220
    assert client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "Oct", "paid": True}, headers=superadmin_headers).status_code == 422


def test_endpoint_filters_and_excel(client, superadmin_headers, clean):
    url = f"/api/reports/to-pay?company={CO}"
    body = client.get(url, headers=superadmin_headers).json()
    assert body["totals"]["suppliers"] == 2100.0 and len(body["items"]) == 3
    assert client.get(url + "&kind=government", headers=superadmin_headers).json()["items"] == []
    x = client.get(url + "&format=xlsx", headers=superadmin_headers)
    assert x.status_code == 200 and x.content[:2] == b"PK" and "What_to_pay_" in x.headers["content-disposition"]
    assert client.get(url + "&kind=nonsense", headers=superadmin_headers).status_code == 422


def test_needs_the_reports_permission(client, clean):
    assert client.get(f"/api/reports/to-pay?company={CO}").status_code == 401


def test_unpaid_bills_permission_is_enough_but_shows_only_supplier_bills(client, clean, TestingSessionLocal):
    """What to Pay replaces Unpaid Bills: someone who only had that permission sees the supplier bills, never the TDS rows."""
    from backend.app.models import User
    from src.auth_service import hash_password
    from datetime import datetime
    with TestingSessionLocal() as db:
        db.query(User).filter(User.username == "bills_only").delete()
        db.add(User(username="bills_only", password_hash=hash_password("Bills@2026test!"), role="user", full_name="Bills Only", email="b@example.test",
                    assigned_companies="ALL", permissions="unpaid_bills", is_active=1, created_by="system"))
        db.add(_entry("TDS-P1", "2026-10-05", 100))
        db.commit()
    try:
        tok = client.post("/api/auth/login", json={"username": "bills_only", "password": "Bills@2026test!"}).json()["access_token"]
        H = {"Authorization": f"Bearer {tok}"}
        body = client.get(f"/api/reports/to-pay?company={CO}", headers=H).json()
        assert {i["kind"] for i in body["items"]} == {"bill"} and body["totals"]["government"] == 0
        assert client.get(f"/api/reports/to-pay?company={CO}&kind=government", headers=H).status_code == 403
        assert client.put("/api/reports/to-pay/tds-paid", json={"company": CO, "month": "2026-10", "paid": True}, headers=H).status_code == 403
    finally:
        with TestingSessionLocal() as db:
            db.query(User).filter(User.username == "bills_only").delete()
            db.commit()


def test_government_tds_shows_which_supplier_it_belongs_to_and_can_be_filtered(client, superadmin_headers, clean, TestingSessionLocal):
    with TestingSessionLocal() as db:
        db.add_all([_entry("T1", "2026-11-05", 100, supplier="Blue Star", pan="AAACB1234C"), _entry("T2", "2026-11-09", 40, supplier="Blue Star", pan="AAACB1234C"),
                    _entry("T3", "2026-11-12", 300, supplier="Kokila"), _entry("T4", "2026-10-02", 25, supplier="Kokila")])
        db.commit()
    url = f"/api/reports/to-pay?company={CO}&kind=government"
    body = client.get(url, headers=superadmin_headers).json()
    assert body["vendors"] == ["Blue Star", "Kokila"]                                    # the drop-down
    nov = next(i for i in body["items"] if i["ref"] == "2026-11")
    assert nov["amount"] == 440
    assert [(r["supplier"], r["pan"], r["bills"], r["tds"]) for r in nov["suppliers"]] == [("Kokila", "", 1, 300.0), ("Blue Star", "AAACB1234C", 2, 140.0)]
    assert sorted(nov["suppliers"][1]["refs"]) == ["INV-T1", "INV-T2"]
    one = client.get(url + "&supplier=Blue Star", headers=superadmin_headers).json()
    assert [i["ref"] for i in one["items"]] == ["2026-11"] and one["items"][0]["amount"] == 140 and one["totals"]["total"] == 140
    assert one["vendors"] == ["Blue Star", "Kokila"]                                     # the drop-down still lists everyone
    assert client.get(url + "&supplier=Nobody", headers=superadmin_headers).json()["items"] == []


def test_supplier_filter_on_unpaid_bills(client, superadmin_headers, clean):
    body = client.get(f"/api/reports/to-pay?company={CO}&kind=suppliers&supplier=Soon Ltd", headers=superadmin_headers).json()
    assert [i["party"] for i in body["items"]] == ["Soon Ltd"] and body["totals"]["suppliers"] == 700.0
    assert body["vendors"] == ["Far Ltd", "Late Ltd", "Soon Ltd"]


def test_excel_has_a_tds_by_supplier_sheet(client, superadmin_headers, clean, TestingSessionLocal):
    import io
    from openpyxl import load_workbook
    with TestingSessionLocal() as db:
        db.add_all([_entry("T1", "2026-11-05", 100, supplier="Blue Star", pan="AAACB1234C"), _entry("T3", "2026-11-12", 300, supplier="Kokila")])
        db.commit()
    x = client.get(f"/api/reports/to-pay?company={CO}&kind=government&format=xlsx", headers=superadmin_headers)
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["To pay", "TDS by supplier"]
    rows = [r for r in wb["TDS by supplier"].iter_rows(values_only=True) if r[2] in ("Kokila", "Blue Star")]
    assert [(r[2], r[3], r[6]) for r in rows] == [("Kokila", "none", 300), ("Blue Star", "AAACB1234C", 100)]
