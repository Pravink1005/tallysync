"""Test Bill Number Lookup & Redirect to Pay Bill Flow.

Validates:
1. Lookup of bill details (Supplier, Amount, Date, Company) by Bill/Invoice #
2. Setting target_tab and pay_target_ref simulates smooth redirect from Tab 3 to Tab 2
3. End-to-end payment posting against the looked-up Bill #
"""

import uuid
import pytest
from src.tally_service import (
    post_single_bill,
    post_single_payment,
    delete_bill_record,
    get_all_unpaid_bills,
    get_vendor_statement,
    check_tally_online,
    ensure_tally_running,
)

COMPANY = "Demo"
VENDOR = "Blue Star India Pvt Ltd"
BILL_AMT = 1500.0
DATE_STR = "20261110"


@pytest.fixture(autouse=True)
def ensure_tally():
    """Ensure Tally Prime is active before running tests."""
    if not check_tally_online():
        ensure_tally_running()


def test_bill_lookup_by_invoice_number():
    """Test that a bill can be located purely by its Bill / Invoice # and details extracted."""
    bill_ref = f"B-LOOKUP-{uuid.uuid4().hex[:5].upper()}"
    # 1. Post a test bill
    post_res = post_single_bill(
        company=COMPANY,
        date_str=DATE_STR,
        vendor_name=VENDOR,
        vendor_group="Sundry Creditors",
        item_name="Smart Air Conditioner",
        item_group="Purchase Accounts",
        amount=BILL_AMT,
        invoice_no=bill_ref,
        narration="Test bill for bill # lookup flow",
    )
    assert post_res.get("success") is True, f"Failed to post bill: {post_res}"

    # 2. Fetch all unpaid bills
    unpaid = get_all_unpaid_bills(company=COMPANY)
    assert any(b["ref"] == bill_ref for b in unpaid), f"Bill {bill_ref} not found in unpaid bills"

    # 3. Simulate Tab 2 Bill # lookup mapping
    ref_to_bill = {str(b["ref"]).strip(): b for b in unpaid}
    assert bill_ref in ref_to_bill

    found_bill = ref_to_bill[bill_ref]
    assert found_bill["vendor"] == VENDOR
    assert float(found_bill["amount"]) == BILL_AMT
    assert found_bill["company"] == COMPANY
    assert found_bill["date"] == DATE_STR

    # Cleanup
    delete_bill_record(COMPANY, bill_ref, DATE_STR)


def test_settle_redirect_and_payment_flow():
    """Test the complete redirect from Tab 3 to Tab 2 and subsequent payment settlement."""
    bill_ref = f"B-SETTLE-{uuid.uuid4().hex[:5].upper()}"
    # 1. Post bill
    post_single_bill(
        company=COMPANY,
        date_str=DATE_STR,
        vendor_name=VENDOR,
        vendor_group="Sundry Creditors",
        item_name="Smart Air Conditioner",
        item_group="Purchase Accounts",
        amount=BILL_AMT,
        invoice_no=bill_ref,
    )

    unpaid = get_all_unpaid_bills(company=COMPANY)
    target_bill = next((b for b in unpaid if b["ref"] == bill_ref), None)
    assert target_bill is not None

    # 2. Simulate clicking "Settle This Bill" in Tab 3:
    session_target_tab = "💵 2. Pay Bill"
    session_pay_target_ref = target_bill["ref"]

    assert session_target_tab == "💵 2. Pay Bill"
    assert session_pay_target_ref == bill_ref

    # 3. Simulate Tab 2 receiving the redirect:
    # Tab 2 selects the target ref
    ref_to_bill = {str(b["ref"]).strip(): b for b in unpaid}
    unique_refs = [str(b["ref"]).strip() for b in unpaid]

    # Matching logic from Tab 2:
    def_idx = 0
    tgt_ref = session_pay_target_ref.strip().lower()
    for idx, r in enumerate(unique_refs):
        if r.lower() == tgt_ref:
            def_idx = idx
            break

    chosen_ref = unique_refs[def_idx]
    assert chosen_ref == bill_ref

    chosen_b = ref_to_bill[chosen_ref]
    pay_company = chosen_b.get("company", COMPANY)
    pay_vendor = chosen_b["vendor"]
    pay_amt = chosen_b["amount"]

    assert pay_vendor == VENDOR
    assert pay_amt == BILL_AMT

    # 4. Post Payment via Cash in Tab 2
    pay_res = post_single_payment(
        company=pay_company,
        date_str=DATE_STR,
        vendor_name=pay_vendor,
        amount=pay_amt,
        payment_mode="Cash",
        bank_or_cash_ledger="Cash",
        linked_bill_ref=chosen_ref,
        narration=f"Settlement for {chosen_ref}",
    )
    assert pay_res.get("success") is True, f"Failed to post payment: {pay_res}"

    # 5. Verify the bill is now settled in Tally and removed from unpaid list
    unpaid_after = get_all_unpaid_bills(company=COMPANY)
    assert not any(b["ref"] == bill_ref for b in unpaid_after), f"Bill {bill_ref} should be settled!"
