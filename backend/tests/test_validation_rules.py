"""Unit tests for Bill and Payment validation rules (fails fast before Tally)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_bill_validation_rejects_empty_vendor(client: TestClient, superadmin_headers: dict):
    """POST /api/bills requires non-empty vendor."""
    res = client.post(
        "/api/bills",
        json={
            "company": "QA_Company_A",
            "vendor": "",
            "ref": "INV-QA-101",
            "date": "2026-11-12",
            "amount": 5000.0,
            "item": "Test Item",
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 422


def test_bill_validation_rejects_short_item(client: TestClient, superadmin_headers: dict):
    """POST /api/bills requires item to be at least 2 characters."""
    res = client.post(
        "/api/bills",
        json={
            "company": "QA_Company_A",
            "vendor": "QA Supplier",
            "ref": "INV-QA-102",
            "date": "2026-11-12",
            "amount": 5000.0,
            "item": "A",
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 422


def test_bill_validation_rejects_non_positive_amount(client: TestClient, superadmin_headers: dict):
    """POST /api/bills requires amount > 0."""
    res = client.post(
        "/api/bills",
        json={
            "company": "QA_Company_A",
            "vendor": "QA Supplier",
            "ref": "INV-QA-103",
            "date": "2026-11-12",
            "amount": 0.0,
            "item": "Office Supplies",
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 422


def test_payment_validation_upi_rules(client: TestClient, customer_b_headers: dict):
    """UPI payments strictly enforce 12-char alphanumeric UTR."""
    # Blank UTR
    res1 = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_B",
            "ref": "INV-001",
            "vendor": "QA Supplier",
            "payment_mode": "UPI",
            "payment_date": "2026-11-12",
            "amount": 1000.0,
            "bank_account": "HDFC Bank",
            "instrument_ref": "",
        },
        headers=customer_b_headers,
    )
    assert res1.status_code == 422
    assert "mandatory" in res1.json()["detail"].lower()

    # 11 characters
    res2 = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_B",
            "ref": "INV-001",
            "vendor": "QA Supplier",
            "payment_mode": "UPI",
            "payment_date": "2026-11-12",
            "amount": 1000.0,
            "bank_account": "HDFC Bank",
            "instrument_ref": "12345678901",
        },
        headers=customer_b_headers,
    )
    assert res2.status_code == 422
    assert "exactly 12" in res2.json()["detail"].lower()

    # Special characters
    res3 = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_B",
            "ref": "INV-001",
            "vendor": "QA Supplier",
            "payment_mode": "UPI",
            "payment_date": "2026-11-12",
            "amount": 1000.0,
            "bank_account": "HDFC Bank",
            "instrument_ref": "12345678901@",
        },
        headers=customer_b_headers,
    )
    assert res3.status_code == 422
    assert "alphanumeric" in res3.json()["detail"].lower()


def test_payment_validation_neft_rules(client: TestClient, customer_b_headers: dict):
    """NEFT payments strictly enforce at least 8 alphanumeric characters."""
    # Blank
    res1 = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_B",
            "ref": "INV-001",
            "vendor": "QA Supplier",
            "payment_mode": "Net Banking (NEFT)",
            "payment_date": "2026-11-12",
            "amount": 1000.0,
            "bank_account": "HDFC Bank",
            "instrument_ref": "",
        },
        headers=customer_b_headers,
    )
    assert res1.status_code == 422
    assert "mandatory" in res1.json()["detail"].lower()

    # 5 characters
    res2 = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_B",
            "ref": "INV-001",
            "vendor": "QA Supplier",
            "payment_mode": "Net Banking (NEFT)",
            "payment_date": "2026-11-12",
            "amount": 1000.0,
            "bank_account": "HDFC Bank",
            "instrument_ref": "UTR12",
        },
        headers=customer_b_headers,
    )
    assert res2.status_code == 422
    assert "at least 8" in res2.json()["detail"].lower()


def test_payment_validation_cheque_rules(client: TestClient, customer_b_headers: dict):
    """Cheque disbursements require a cheque number."""
    res = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_B",
            "ref": "INV-001",
            "vendor": "QA Supplier",
            "payment_mode": "Bank Cheque",
            "payment_date": "2026-11-12",
            "amount": 1000.0,
            "bank_account": "Canara Bank",
            "instrument_ref": "",
        },
        headers=customer_b_headers,
    )
    assert res.status_code == 422
    assert "cheque number is mandatory" in res.json()["detail"].lower()


def test_payment_validation_missing_bank_account(client: TestClient, customer_b_headers: dict):
    """Non-cash disbursements require a bank account."""
    res = client.post(
        "/api/payments",
        json={
            "company": "QA_Company_B",
            "ref": "INV-001",
            "vendor": "QA Supplier",
            "payment_mode": "Net Banking (NEFT)",
            "payment_date": "2026-11-12",
            "amount": 1000.0,
            "instrument_ref": "HDFCN12345678",
        },
        headers=customer_b_headers,
    )
    assert res.status_code == 422
    assert "bank account ledger selection is mandatory" in res.json()["detail"].lower()
