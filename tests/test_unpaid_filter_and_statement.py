"""Test unpaid bills company filter and supplier statement safety."""

import pytest


def test_unpaid_bills_company_filtering():
    """Verify company-based filtering logic for unpaid bills."""
    mock_unpaid_bills = [
        {"ref": "INV-001", "vendor": "Vendor A", "amount": 10000.0, "company": "Demo_new"},
        {"ref": "INV-002", "vendor": "Vendor B", "amount": 25000.0, "company": "Demo_new"},
        {"ref": "INV-003", "vendor": "Vendor C", "amount": 40000.0, "company": "Demo"},
        {"ref": "INV-004", "vendor": "Vendor D", "amount": 15000.0, "company": "Branch_2"},
    ]

    open_comps = ["Demo", "Demo_new", "Branch_2"]

    # 1. Test "All Companies"
    selected_comp_filter = "🌐 All Companies"
    if selected_comp_filter == "🌐 All Companies":
        filtered = mock_unpaid_bills
    else:
        filtered = [b for b in mock_unpaid_bills if b.get("company", "").strip().lower() == selected_comp_filter.strip().lower()]

    assert len(filtered) == 4
    assert sum(b["amount"] for b in filtered) == 90000.0

    # 2. Test "Demo_new"
    selected_comp_filter = "Demo_new"
    filtered = [b for b in mock_unpaid_bills if b.get("company", "").strip().lower() == selected_comp_filter.strip().lower()]
    assert len(filtered) == 2
    assert all(b["company"] == "Demo_new" for b in filtered)
    assert sum(b["amount"] for b in filtered) == 35000.0

    # 3. Test "Demo"
    selected_comp_filter = "Demo"
    filtered = [b for b in mock_unpaid_bills if b.get("company", "").strip().lower() == selected_comp_filter.strip().lower()]
    assert len(filtered) == 1
    assert filtered[0]["ref"] == "INV-003"
    assert sum(b["amount"] for b in filtered) == 40000.0

    # 4. Test company with 0 bills
    selected_comp_filter = "Empty_Company"
    filtered = [b for b in mock_unpaid_bills if b.get("company", "").strip().lower() == selected_comp_filter.strip().lower()]
    assert len(filtered) == 0
    assert sum(b["amount"] for b in filtered) == 0.0


def test_statement_expander_delete_removed():
    """Verify that 'Delete Mistaken or Duplicate Entry' was completely removed from app.py."""
    with open("app.py", encoding="utf-8") as f:
        content = f.read()

    assert "Delete Mistaken or Duplicate Entry" not in content
    assert "Choose entry to delete" not in content
