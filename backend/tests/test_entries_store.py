"""Every entry in SQLite (a readable `entries` view) and in Excel (TallyFlow_Entries.xlsx, Invoice_Entry.xlsx, Receipt_Entry.xlsx)."""

from __future__ import annotations

import io
import json
from datetime import datetime

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from backend.app.models import VoucherRecord
from backend.app.services import entries
from src import tally_service

CO = "QA_Entries_Co"


def rec(i, kind, ref, vendor, details, status="posted", vch_no="1"):
    return VoucherRecord(id=i, company=CO, kind=kind, ref=ref, vendor=vendor, vch_type={"bill": "Journal", "payment": "Payment", "invoice": "Sales", "receipt": "Receipt"}[kind],
                         vch_no=vch_no, vch_date="20261202", folder="x", details=json.dumps(details), status=status, created_by="admin", created_at=datetime(2026, 12, 2, 10, 30))


@pytest.fixture
def data(TestingSessionLocal, engine, tmp_path, monkeypatch):
    monkeypatch.setattr(tally_service, "get_data_dir", lambda: tmp_path)
    entries.ensure_view(engine)
    with TestingSessionLocal() as db:
        db.query(VoucherRecord).filter(VoucherRecord.company == CO).delete()
        db.add_all([
            rec("TF-E1", "bill", "B-1", "Blue Star", {"amount": 126000, "gst_amount": 6000, "gst_kind": "intra", "tds_amount": 2400, "tds_section": "Rent - Sl. 2(ii)(a)", "item": "Laptop", "group": "Fixed Assets"}),
            rec("TF-E2", "payment", "B-1", "Blue Star", {"amount": 123600, "mode": "UPI", "account": "Canara Bank", "instrument_ref": "512345678901"}),
            rec("TF-E3", "invoice", "INV/1", "Asha Stores", {"amount": 10000, "total": 11800, "item": "Course fee", "group": "Sales"}),
            rec("TF-E4", "receipt", "INV/1", "Asha Stores", {"amount": 5000, "tds": 100, "mode": "NEFT/RTGS", "account": "HDFC Bank", "instrument_ref": "UTR123456"}),
            rec("TF-E5", "bill", "B-2", "Kokila", {"amount": 500, "item": "Tea"}, status="deleted", vch_no="2"),
        ])
        db.commit()
    yield tmp_path
    with TestingSessionLocal() as db:
        db.query(VoucherRecord).filter(VoucherRecord.company == CO).delete()
        db.commit()


def test_the_entries_view_lays_every_kind_out_as_plain_columns(data, TestingSessionLocal):
    with TestingSessionLocal() as db:
        got = {r["tally_tag"]: r for r in entries.rows(db, CO)}
        raw = db.execute(text("SELECT party, gst_amount, tds_amount FROM entries WHERE tally_tag = 'TF-E1'")).one()   # any SQLite tool can do this
    assert tuple(raw) == ("Blue Star", 6000, 2400)
    b = got["TF-E1"]
    assert (b["entry_date"], b["amount"], b["amount_before_gst"], b["gst_amount"], b["gst_type"], b["tds_amount"], b["tds_section"]) == \
        ("2026-12-02", 126000, 120000, 6000, "intra", 2400, "Rent - Sl. 2(ii)(a)")
    p = got["TF-E2"]
    assert (p["amount"], p["mode"], p["bank_or_cash"], p["utr_or_cheque"]) == (123600, "UPI", "Canara Bank", "512345678901")
    i = got["TF-E3"]
    assert (i["amount"], i["amount_before_gst"], i["gst_amount"], i["party"]) == (11800, 10000, 1800, "Asha Stores")
    r = got["TF-E4"]
    assert (r["amount"], r["tds_amount"], r["bank_or_cash"]) == (5000, 100, "HDFC Bank")
    assert got["TF-E5"]["status"] == "deleted"


def test_the_workbook_has_a_sheet_per_kind_with_the_status(data, TestingSessionLocal):
    with TestingSessionLocal() as db:
        assert entries.refresh(db, CO) is True
    path = data / "data" / "input" / CO / "TallyFlow_Entries.xlsx"
    wb = load_workbook(path)
    assert wb.sheetnames == ["Bills", "Payments", "Invoices", "Receipts"]
    bills = [r for r in wb["Bills"].iter_rows(values_only=True) if r[1] in ("Blue Star", "Kokila")]
    assert [(r[1], r[2], r[5], r[7], r[16]) for r in bills] == [("Blue Star", "B-1", 126000, 6000, "In Tally"), ("Kokila", "B-2", 500, None, "Deleted")]


def test_a_new_voucher_record_rewrites_the_workbook(data, TestingSessionLocal, monkeypatch):
    from backend.app.models import User
    from backend.app.services import voucher_folders
    monkeypatch.setattr(voucher_folders, "lookup", lambda c, d, t: None)
    monkeypatch.setattr(voucher_folders, "vouchers_root", lambda: data / "vouchers")
    with TestingSessionLocal() as db:
        user = db.query(User).first()
        voucher_folders.record(db, tag="TF-E9", company=CO, kind="invoice", user=user, posted=True,
                               details={"company": CO, "date": "20261203", "vendor": "New Cust", "ref": "INV/9", "amount": 100, "total": 118})
    wb = load_workbook(data / "data" / "input" / CO / "TallyFlow_Entries.xlsx")
    assert "New Cust" in [r[1] for r in wb["Invoices"].iter_rows(values_only=True)]


def test_a_workbook_open_in_excel_never_stops_anything(data, TestingSessionLocal, monkeypatch):
    def locked(*a, **k):
        raise PermissionError("open in Excel")
    monkeypatch.setattr(entries, "workbook_bytes", locked)
    with TestingSessionLocal() as db:
        assert entries.refresh(db, CO) is False


def test_invoice_and_receipt_registers_use_the_bill_register_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(tally_service, "get_data_dir", lambda: tmp_path)
    assert tally_service.append_entry_to_excel(CO, "invoice", "2026-12-02", [("Asha Stores", 11800, None), ("Sales", None, 10000), ("Output CGST", None, 900), ("Output SGST", None, 900)])["success"]
    assert tally_service.append_entry_to_excel(CO, "receipt", "2026-12-05", [("HDFC Bank", 5000, None), ("Asha Stores", None, 5000)])["success"]
    inv = load_workbook(tmp_path / "data" / "input" / CO / "Invoice_Entry.xlsx")
    rows = list(inv[inv.sheetnames[0]].iter_rows(values_only=True))
    assert rows[0] == ("Date", "Particulars", "Debit", "Credit")
    assert rows[1][1:] == ("Asha Stores", 11800, None) and rows[2][1:] == ("To Sales", None, 10000) and rows[4][1:] == ("To Output SGST", None, 900)
    assert sum((r[2] or 0) for r in rows[1:]) == sum((r[3] or 0) for r in rows[1:])        # debits = credits
    rec_wb = load_workbook(tmp_path / "data" / "input" / CO / "Receipt_Entry.xlsx")
    assert list(rec_wb[rec_wb.sheetnames[0]].iter_rows(values_only=True))[2][1] == "To Asha Stores"


def test_download_of_all_entries(client, superadmin_headers, customer_a_headers, data):
    r = client.get(f"/api/reports/entries-export?company={CO}", headers=superadmin_headers)
    assert r.status_code == 200 and r.content[:2] == b"PK" and "TallyFlow_Entries_QA_Entries_Co.xlsx" in r.headers["content-disposition"]
    assert load_workbook(io.BytesIO(r.content)).sheetnames == ["Bills", "Payments", "Invoices", "Receipts"]
    assert client.get(f"/api/reports/entries-export?company={CO}", headers=customer_a_headers).status_code == 403
