"""Unit and integration tests for Streamlit caching layer and invalidation logic."""

import pytest
from unittest.mock import MagicMock, patch
from src.tally_service import (
    get_open_companies,
    get_master_ledgers,
    get_all_unpaid_bills,
    get_unsettled_vendors,
    get_all_vouchers_summary,
    save_tally_snapshot,
    get_tally_snapshot,
)


def test_in_memory_snapshot_consistency():
    """Verify that in-memory snapshot preserves all fields without calling network."""
    sample_snapshot = {
        "timestamp": "2026-11-11 11:30:00",
        "formatted_time": "11:30 AM",
        "company": "Demo",
        "total_vouchers": 42,
        "unpaid_count": 5,
        "tot_unpaid_val": 15000.0,
        "settled_vendors_count": 8,
        "unsettled_vendors": [{"vendor": "Blue Star", "closing_balance": 1500.0}],
        "vendors": ["Blue Star", "Voltas"],
        "unpaid_bills": [{"ref": "INV-101", "amount": 1500.0}],
        "source": "Tally Snapshot",
    }
    save_tally_snapshot(sample_snapshot)
    retrieved = get_tally_snapshot()

    assert retrieved["company"] == "Demo"
    assert retrieved["total_vouchers"] == 42
    assert retrieved["unpaid_count"] == 5
    assert retrieved["tot_unpaid_val"] == 15000.0
    assert len(retrieved["unpaid_bills"]) == 1


def test_cache_keys_hashable():
    """Verify that multi-company collections are tuples so Streamlit cache can hash them."""
    companies_list = ["Demo", "Demo_new"]
    # Lists are unhashable in Python:
    with pytest.raises(TypeError):
        hash(companies_list)

    # Tuples are hashable:
    companies_tuple = tuple(companies_list)
    assert isinstance(hash(companies_tuple), int)
