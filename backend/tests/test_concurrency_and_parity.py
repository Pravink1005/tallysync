"""Concurrency (20 parallel writers) and Parity verification between src/ and API."""

from __future__ import annotations
import os

import concurrent.futures
import json
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from src.tally_service import post_single_bill, get_vendor_statement

COMPANY = os.environ.get("TALLYFLOW_TEST_COMPANY", "Demo_new")


def test_concurrency_20_parallel_bills(client: TestClient, customer_demo_headers: dict):
    """Concurrency verification: 20 parallel POST /api/bills serialize cleanly and preserve JSON state."""
    worker_count = 20
    batch_id = int(time.time()) % 10000

    def _post_bill(idx: int):
        ref = f"INV-QA-C{batch_id}-{idx:02d}"
        payload = {
            "company": COMPANY,
            "vendor": f"QA-Vendor-Concur-{batch_id}",
            "ref": ref,
            "date": "2026-11-13",
            "amount": float(1000 + idx * 50),
            "item": f"QA-Concur-Part-{batch_id}",
        }
        res = client.post("/api/bills", json=payload, headers=customer_demo_headers)
        return idx, res.status_code, res.json()

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = [executor.submit(_post_bill, i) for i in range(1, worker_count + 1)]
        for f in concurrent.futures.as_completed(futures):
            results.append(f.result())

    # 1. Verify every single request succeeded with 201 Created
    for idx, status_code, body in results:
        assert status_code == 201, f"Worker {idx} failed with {status_code}: {body}"
        assert body.get("success") is True

    # 2. Verify all local JSON state files remain valid JSON
    from src.app_paths import get_state_dir
    state_dir = get_state_dir()  # test data dir (see conftest.py)
    if state_dir.exists():
        for json_file in state_dir.glob("*.json"):
            try:
                with open(json_file, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if content:
                        json.loads(content)
            except Exception as e:
                pytest.fail(f"State file {json_file.name} corrupted during concurrency test: {e}")


def test_parity_direct_src_vs_api(client: TestClient, customer_demo_headers: dict):
    """Parity verification: Same inputs through src/ directly and API produce identical Tally vouchers."""
    batch_id = int(time.time()) % 10000
    vendor = f"QA-Vendor-Parity-{batch_id}"
    item = f"QA-Parity-Item-{batch_id}"
    amount = 14500.0

    # 1. Post through direct src/
    ref_src = f"INV-QA-SRC-{batch_id}"
    res_src = post_single_bill(
        company=COMPANY,
        date_str="20261113",
        vendor_name=vendor,
        vendor_group="Sundry Creditors",
        item_name=item,
        item_group="Fixed Assets",
        amount=amount,
        invoice_no=ref_src,
    )
    assert res_src.get("success") is True, f"Direct src post failed: {res_src}"

    # 2. Post through API
    ref_api = f"INV-QA-API-{batch_id}"
    res_api = client.post(
        "/api/bills",
        json={
            "company": COMPANY,
            "vendor": vendor,
            "ref": ref_api,
            "date": "2026-11-13",
            "amount": amount,
            "item": item,
        },
        headers=customer_demo_headers,
    )
    assert res_api.status_code == 201
    assert res_api.json()["success"] is True

    # 3. Retrieve vendor ledger statement from Tally Prime
    stmt = get_vendor_statement(company=COMPANY, vendor_name=vendor)
    txs = stmt.get("transactions", [])

    src_tx = [t for t in txs if t.get("ref") == ref_src or t.get("reference") == ref_src or t.get("voucher_no") == ref_src]
    api_tx = [t for t in txs if t.get("ref") == ref_api or t.get("reference") == ref_api or t.get("voucher_no") == ref_api]

    assert len(src_tx) >= 1, f"Direct src voucher {ref_src} missing from Tally statement"
    assert len(api_tx) >= 1, f"API voucher {ref_api} missing from Tally statement"

    # Compare voucher properties
    s_vch = src_tx[0]
    a_vch = api_tx[0]
    assert s_vch.get("type") == a_vch.get("type") == "Journal"
    assert float(s_vch.get("bill_amount", 0.0)) == float(a_vch.get("bill_amount", 0.0)) == amount
