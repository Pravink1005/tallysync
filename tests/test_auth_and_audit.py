"""Unit tests for Stage 1: Auth & Audit Services (TallyFlow Enterprise)."""

from pathlib import Path
import tempfile
import pytest

from src.auth_service import (
    hash_password,
    verify_password,
    init_auth_db,
    authenticate_user,
    create_user,
    get_all_users,
    get_user_by_username,
    update_user_password,
    update_user_companies,
    update_user_permissions,
    has_permission,
    toggle_user_status,
    delete_user,
)
from src.audit_service import (
    init_audit_db,
    log_activity,
    compute_field_diff,
    get_audit_logs,
    get_audit_kpis,
)


@pytest.fixture
def temp_db_and_jsonl():
    """Create isolated temporary database and jsonl files for testing."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_file = Path(tmp_dir) / "test_system.db"
        jsonl_file = Path(tmp_dir) / "test_audit.jsonl"
        yield db_file, jsonl_file


def test_password_hashing():
    pw = "SuperSecret123!"
    h1 = hash_password(pw)
    h2 = hash_password(pw)

    # Different salts must produce different hashes
    assert h1 != h2
    assert "$" in h1

    # Verification must succeed for correct password
    assert verify_password(pw, h1) is True
    assert verify_password(pw, h2) is True

    # Verification must fail for wrong password
    assert verify_password("WrongPassword", h1) is False


def test_auth_db_seeding_and_admin_login(temp_db_and_jsonl):
    db_file, _ = temp_db_and_jsonl

    # Initializing auth db must seed default admin
    init_auth_db(db_file)
    users = get_all_users(db_file)
    assert len(users) == 1
    assert users[0]["username"] == "admin"
    assert users[0]["role"] == "admin"

    # Authenticate default admin
    admin_user = authenticate_user("admin", "admin123", db_file)
    assert admin_user is not None
    assert admin_user["username"] == "admin"
    assert admin_user["role"] == "admin"

    # Wrong password fails
    assert authenticate_user("admin", "wrong_pass", db_file) is None


def test_create_and_manage_customer(temp_db_and_jsonl):
    db_file, _ = temp_db_and_jsonl
    init_auth_db(db_file)

    # 1. Admin creates a Customer account
    res = create_user(
        username="ramesh",
        password="customer_pass_123",
        role="customer",
        full_name="Ramesh Kumar",
        email="ramesh@company.com",
        assigned_companies=["Demo_new"],
        created_by="admin",
        db_path=db_file,
    )
    assert res["success"] is True
    assert res["user"]["username"] == "ramesh"
    assert res["user"]["role"] == "customer"

    # 2. Customer can authenticate
    cust = authenticate_user("ramesh", "customer_pass_123", db_file)
    assert cust is not None
    assert cust["full_name"] == "Ramesh Kumar"
    assert cust["assigned_companies"] == ["Demo_new"]

    # 3. Update companies
    update_res = update_user_companies("ramesh", ["Demo", "Demo_new"], db_file)
    assert update_res["success"] is True
    updated_cust = get_user_by_username("ramesh", db_file)
    assert "Demo" in updated_cust["assigned_companies"]
    assert "Demo_new" in updated_cust["assigned_companies"]

    # 4. Deactivate customer -> login must fail
    toggle_res = toggle_user_status("ramesh", is_active=False, db_path=db_file)
    assert toggle_res["success"] is True
    assert authenticate_user("ramesh", "customer_pass_123", db_file) is None

    # 5. Reactivate customer -> login succeeds
    toggle_res = toggle_user_status("ramesh", is_active=True, db_path=db_file)
    assert toggle_res["success"] is True
    assert authenticate_user("ramesh", "customer_pass_123", db_file) is not None

    # 6. Cannot delete the only admin
    del_admin_res = delete_user("admin", db_file)
    assert del_admin_res["success"] is False

    # 7. Delete customer succeeds
    del_cust_res = delete_user("ramesh", db_file)
    assert del_cust_res["success"] is True
    assert get_user_by_username("ramesh", db_file) is None


def test_audit_logging_and_diff_calculation(temp_db_and_jsonl):
    db_file, jsonl_file = temp_db_and_jsonl
    init_audit_db(db_file)

    # 1. Test Field Diff Calculation
    old_state = {"amount": 10000.0, "date": "20261111", "item": "HP Laptop"}
    new_state = {"amount": 12000.0, "date": "20261111", "item": "HP Laptop 16GB"}

    changed_old, changed_new, diff_str = compute_field_diff(old_state, new_state)
    assert "amount" in changed_old
    assert "item" in changed_old
    assert "date" not in changed_old  # Date didn't change
    assert "Amount: ₹10,000.00 ➔ ₹12,000.00" in diff_str
    assert "Item: 'HP Laptop' ➔ 'HP Laptop 16GB'" in diff_str

    # 2. Log Activity Event
    log_res = log_activity(
        username="ramesh",
        role="customer",
        action="BILL_EDIT",
        company="Demo_new",
        target_ref="66364",
        old_values=old_state,
        new_values=new_state,
        diff_summary=diff_str,
        db_path=db_file,
        jsonl_path=jsonl_file,
    )
    assert log_res["log_id"].startswith("LOG-")
    assert log_res["action"] == "BILL_EDIT"

    # 3. Verify SQLite persistence & query
    logs = get_audit_logs(company="Demo_new", db_path=db_file)
    assert len(logs) == 1
    assert logs[0]["username"] == "ramesh"
    assert logs[0]["target_ref"] == "66364"
    assert logs[0]["diff_summary"] == diff_str

    # 4. Verify JSONL dual-write
    assert jsonl_file.exists()
    content = jsonl_file.read_text(encoding="utf-8")
    assert "BILL_EDIT" in content
    assert "66364" in content

    # 5. Verify KPIs
    kpis = get_audit_kpis(company="Demo_new", db_path=db_file)
    assert kpis["total_today"] == 1
    assert kpis["edits_today"] == 1
    assert kpis["deletions_today"] == 0
    assert kpis["users_today"] == 1


def test_full_lifecycle_audit_and_filtering(temp_db_and_jsonl):
    """Test full multi-event lifecycle and multi-dimensional filtering."""
    db_file, jsonl_file = temp_db_and_jsonl
    init_audit_db(db_file)

    # 1. Log multiple diverse events
    log_activity("admin", "admin", "BILL_CREATE", "Demo", "INV-100", new_values={"amount": 5000.0}, db_path=db_file, jsonl_path=jsonl_file)
    log_activity("ramesh", "customer", "BILL_CREATE", "Demo_new", "INV-200", new_values={"amount": 10000.0}, db_path=db_file, jsonl_path=jsonl_file)
    log_activity("ramesh", "customer", "BILL_EDIT", "Demo_new", "INV-200", old_values={"amount": 10000.0}, new_values={"amount": 12000.0}, db_path=db_file, jsonl_path=jsonl_file)
    log_activity("ramesh", "customer", "PAYMENT_RECORDED", "Demo_new", "INV-200", new_values={"amount": 12000.0, "mode": "Cash"}, db_path=db_file, jsonl_path=jsonl_file)
    log_activity("admin", "admin", "BILL_DELETE", "Demo", "INV-100", old_values={"amount": 5000.0}, diff_summary="Purged duplicate", db_path=db_file, jsonl_path=jsonl_file)

    # 2. Filter by Company
    demo_logs = get_audit_logs(company="Demo", db_path=db_file)
    assert len(demo_logs) == 2
    demo_new_logs = get_audit_logs(company="Demo_new", db_path=db_file)
    assert len(demo_new_logs) == 3

    # 3. Filter by User
    ramesh_logs = get_audit_logs(username="ramesh", db_path=db_file)
    assert len(ramesh_logs) == 3
    admin_logs = get_audit_logs(username="admin", db_path=db_file)
    assert len(admin_logs) == 2

    # 4. Filter by Action
    edit_logs = get_audit_logs(action="BILL_EDIT", db_path=db_file)
    assert len(edit_logs) == 1
    assert edit_logs[0]["target_ref"] == "INV-200"

    del_logs = get_audit_logs(action="BILL_DELETE", db_path=db_file)
    assert len(del_logs) == 1
    assert "Purged duplicate" in del_logs[0]["diff_summary"]

    # 5. Global KPIs across Demo_new
    kpis = get_audit_kpis(company="Demo_new", db_path=db_file)
    assert kpis["total_today"] == 3
    assert kpis["edits_today"] == 1
    assert kpis["deletions_today"] == 0
    assert kpis["users_today"] == 1
    assert "MCA Compliant" in kpis["compliance_score"]


def test_granular_permissions_and_rbac(temp_db_and_jsonl):
    db_file, _ = temp_db_and_jsonl
    init_auth_db(db_file)

    # 1. Admin creates customer with only 'add_bill' and 'unpaid_bills' access
    res = create_user(
        username="bill_entry_clerk",
        password="SecureClerkPass123",
        role="customer",
        full_name="Entry Clerk",
        email="clerk@tallyflow.local",
        assigned_companies=["Demo_new"],
        permissions=["add_bill", "unpaid_bills"],
        created_by="admin",
        db_path=db_file,
    )
    assert res["success"] is True
    assert res["user"]["permissions"] == "add_bill,unpaid_bills"

    # 2. Authenticate user and verify permission checks
    user = authenticate_user("bill_entry_clerk", "SecureClerkPass123", db_path=db_file)
    assert user is not None
    assert has_permission(user, "add_bill") is True
    assert has_permission(user, "unpaid_bills") is True
    assert has_permission(user, "pay_bill") is False
    assert has_permission(user, "all_suppliers") is False

    # 3. Admin user always has full permissions
    admin_u = authenticate_user("admin", "admin123", db_path=db_file)
    assert has_permission(admin_u, "add_bill") is True
    assert has_permission(admin_u, "pay_bill") is True
    assert has_permission(admin_u, "unpaid_bills") is True
    assert has_permission(admin_u, "all_suppliers") is True
    assert has_permission(admin_u, "any_custom_feature") is True

    # 4. Update user permissions to grant 'pay_bill'
    upd_res = update_user_permissions("bill_entry_clerk", ["add_bill", "pay_bill", "all_suppliers"], db_path=db_file)
    assert upd_res["success"] is True

    # 5. Verify updated permissions take effect
    updated_user = get_user_by_username("bill_entry_clerk", db_path=db_file)
    assert updated_user is not None
    assert "pay_bill" in updated_user["permissions"]
    assert "all_suppliers" in updated_user["permissions"]
    user_auth = authenticate_user("bill_entry_clerk", "SecureClerkPass123", db_path=db_file)
    assert has_permission(user_auth, "pay_bill") is True
    assert has_permission(user_auth, "all_suppliers") is True
    assert has_permission(user_auth, "unpaid_bills") is False

    # 6. Delete user permanently
    del_res = delete_user("bill_entry_clerk", db_path=db_file)
    assert del_res["success"] is True
    assert get_user_by_username("bill_entry_clerk", db_path=db_file) is None


def test_generate_audit_pdf_report():
    """Verify detailed MCA-compliant PDF audit report generation."""
    from src.audit_pdf import generate_audit_pdf

    sample_records = [
        {
            "timestamp": "2026-11-12 10:15:30",
            "username": "pravin",
            "role": "customer",
            "action": "BILL_CREATE",
            "company": "Demo",
            "target_ref": "#B-2026-001",
            "diff_summary": "Created bill for ₹15,000.00 (Vendor: Blue Star India)",
            "status": "SUCCESS",
        },
        {
            "timestamp": "2026-11-12 11:20:00",
            "username": "admin",
            "role": "admin",
            "action": "PAYMENT_SETTLED",
            "company": "Demo",
            "target_ref": "#B-2026-001",
            "diff_summary": "Settled ₹15,000.00 via UPI (Ref: 998877665544)",
            "status": "SUCCESS",
        },
        {
            "timestamp": "2026-11-12 12:45:10",
            "username": "admin",
            "role": "admin",
            "action": "BILL_EDIT",
            "company": "Demo",
            "target_ref": "#B-2026-002",
            "diff_summary": "Amount: ₹10,000.00 ➔ ₹12,500.00",
            "status": "SUCCESS",
        },
    ]

    pdf_bytes = generate_audit_pdf(
        audit_records=sample_records,
        company_filter="Demo",
        user_filter="All Users",
        action_filter="All Actions",
        date_filter="2026-11-12",
        generated_by="admin",
    )

    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 2000
    assert pdf_bytes.startswith(b"%PDF")

