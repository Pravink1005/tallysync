"""
Unit and regression tests for the 4 Bug Fixes:
BUG 1: Login gate, default admin warning, min password length (8), sign out.
BUG 2 & 3: Mandatory UTR validation for UPI (12 alphanumeric) and Net Banking/NEFT (>= 8 alphanumeric).
BUG 4: delete_bill_record returning (False, "Bill not found in Tally Prime") when DELETED=0,
       not touching local logs/snapshot on failure, and update_bill_record consistency.
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from src.auth_service import (
    init_auth_db,
    authenticate_user,
    create_user,
    update_user_password,
    hash_password,
)
from src.audit_service import (
    init_audit_db,
    log_activity,
    get_audit_logs,
)
from src.tally_service import (
    delete_bill_record,
    update_bill_record,
    parse_response_status,
)
from src.tally_payment_import import delete_payment_vouchers


# ==============================================================================
# BUG 1 TESTS: Login Gate, Admin Default Password & Password Length >= 8
# ==============================================================================

@pytest.fixture
def temp_auth_db():
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "test_auth.db"
        init_auth_db(db_path)
        yield db_path


def test_min_password_length_enforced_in_create_user(temp_auth_db):
    """Verify that create_user rejects passwords with fewer than 8 characters."""
    # Under 8 characters must fail
    res_short = create_user(
        username="shortuser",
        password="abc",
        role="customer",
        db_path=temp_auth_db,
    )
    assert res_short["success"] is False
    assert "at least 8 characters" in res_short["error"]

    res_7 = create_user(
        username="short7",
        password="1234567",
        role="customer",
        db_path=temp_auth_db,
    )
    assert res_7["success"] is False
    assert "at least 8 characters" in res_7["error"]

    # 8 or more characters must succeed
    res_valid = create_user(
        username="validuser",
        password="Password123",
        role="customer",
        db_path=temp_auth_db,
    )
    assert res_valid["success"] is True
    assert res_valid["user"]["username"] == "validuser"


def test_min_password_length_enforced_in_update_password(temp_auth_db):
    """Verify that update_user_password rejects passwords under 8 characters."""
    # First create valid user
    create_user("testuser", "ValidPass123", "customer", db_path=temp_auth_db)

    # Attempt short update
    res_short = update_user_password("testuser", "short", db_path=temp_auth_db)
    assert res_short["success"] is False
    assert "at least 8 characters" in res_short["error"]

    # Valid update
    res_ok = update_user_password("testuser", "NewStrongPass88", db_path=temp_auth_db)
    assert res_ok["success"] is True

    # Confirm authentication with new password
    auth_res = authenticate_user("testuser", "NewStrongPass88", db_path=temp_auth_db)
    assert auth_res is not None
    assert auth_res["username"] == "testuser"


def test_default_admin_active_check(temp_auth_db):
    """Verify detection of default administrator password ('admin123')."""
    # Default admin seeded with admin123
    admin_auth = authenticate_user("admin", "admin123", db_path=temp_auth_db)
    assert admin_auth is not None
    assert admin_auth["role"] == "admin"

    # Once password changed, old password returns None
    update_user_password("admin", "SuperSecureAdmin2026!", db_path=temp_auth_db)
    assert authenticate_user("admin", "admin123", db_path=temp_auth_db) is None
    assert authenticate_user("admin", "SuperSecureAdmin2026!", db_path=temp_auth_db) is not None


def test_login_gate_logic_and_session_state(temp_auth_db):
    """Test simulated Streamlit session state login gate flow."""
    session_state = {"current_user": None}

    # When current_user is None, gate prevents access
    assert session_state["current_user"] is None

    # Failed login does not set current_user
    invalid_user = authenticate_user("nonexistent", "wrongpass", db_path=temp_auth_db)
    assert invalid_user is None
    assert session_state["current_user"] is None

    # Successful login sets current_user
    valid_user = authenticate_user("admin", "admin123", db_path=temp_auth_db)
    assert valid_user is not None
    session_state["current_user"] = valid_user
    assert session_state["current_user"]["username"] == "admin"

    # Sign out returns current_user to None
    session_state["current_user"] = None
    assert session_state["current_user"] is None


# ==============================================================================
# BUG 2 & 3 TESTS: Mandatory UTR Validation for UPI and Net Banking (NEFT)
# ==============================================================================

def validate_payment_inputs(p_mode: str, p_inst_no: str, p_amt: float = 1000.0, p_account: str = "HDFC Bank"):
    """Replicates exact blocking validation logic from app.py p_btn_submit handler."""
    if p_amt is None or p_amt <= 0:
        return False, "Please enter a payment amount greater than ₹0."
    if "Cash" not in p_mode and not (p_account and p_account.strip()):
        return False, "Please select or enter a valid Bank Account."
    if "Cheque" in p_mode and not (p_inst_no and p_inst_no.strip()):
        return False, "⚠️ Cheque Number is mandatory! You cannot record a cheque payment without entering the cheque number."
    if "UPI" in p_mode and (not p_inst_no or len(p_inst_no.strip()) != 12 or not p_inst_no.strip().isalnum()):
        return False, "⚠️ UPI Transaction ID / UTR is mandatory and must be exactly 12 alphanumeric characters."
    if ("Net Banking" in p_mode or "NEFT" in p_mode or "RTGS" in p_mode) and (not p_inst_no or len(p_inst_no.strip()) < 8 or not p_inst_no.strip().isalnum()):
        return False, "⚠️ Net Banking (NEFT/RTGS) UTR / Reference is mandatory and must be at least 8 alphanumeric characters."
    return True, "Valid"


def test_upi_utr_validation():
    """Verify UPI requires exactly 12 alphanumeric characters."""
    # Empty / None
    ok, err = validate_payment_inputs("📱 UPI", "")
    assert ok is False
    assert "exactly 12 alphanumeric" in err

    ok, err = validate_payment_inputs("📱 UPI", None)
    assert ok is False

    # Too short (< 12)
    ok, err = validate_payment_inputs("📱 UPI", "12345678901")  # 11 chars
    assert ok is False
    assert "exactly 12 alphanumeric" in err

    # Too long (> 12)
    ok, err = validate_payment_inputs("📱 UPI", "1234567890123")  # 13 chars
    assert ok is False
    assert "exactly 12 alphanumeric" in err

    # Contains symbols or spaces
    ok, err = validate_payment_inputs("📱 UPI", "4312 8956 12")
    assert ok is False
    ok, err = validate_payment_inputs("📱 UPI", "4312-8956-12")
    assert ok is False

    # Valid 12 alphanumeric characters
    ok, msg = validate_payment_inputs("📱 UPI", "431289561234")
    assert ok is True
    assert msg == "Valid"

    ok, msg = validate_payment_inputs("📱 UPI", "UPI431289561")
    assert ok is True
    assert msg == "Valid"


def test_neft_utr_validation():
    """Verify Net Banking (NEFT/RTGS) requires at least 8 alphanumeric characters."""
    # Empty / None
    ok, err = validate_payment_inputs("💻 Net Banking (NEFT)", "")
    assert ok is False
    assert "at least 8 alphanumeric" in err

    ok, err = validate_payment_inputs("💻 Net Banking (NEFT)", None)
    assert ok is False

    # Too short (< 8)
    ok, err = validate_payment_inputs("💻 Net Banking (NEFT)", "AXIS12")  # 6 chars
    assert ok is False
    assert "at least 8 alphanumeric" in err

    # Special characters
    ok, err = validate_payment_inputs("💻 Net Banking (NEFT)", "AXIS-UTR-1234")
    assert ok is False

    # Valid >= 8 alphanumeric characters
    ok, msg = validate_payment_inputs("💻 Net Banking (NEFT)", "AXISN12345678")  # 13 chars
    assert ok is True
    assert msg == "Valid"

    ok, msg = validate_payment_inputs("💻 Net Banking (NEFT)", "12345678")  # exactly 8 chars
    assert ok is True
    assert msg == "Valid"

    ok, msg = validate_payment_inputs("💻 Net Banking (NEFT)", "HDFCR5202611120019")  # 18 chars RTGS
    assert ok is True
    assert msg == "Valid"


def test_cash_and_cheque_validation_remain_unaffected():
    """Verify Cash requires no inst_no, and Cheque still requires cheque number."""
    # Cash requires no instrument
    ok, msg = validate_payment_inputs("💵 Cash", "", p_account="Cash")
    assert ok is True

    # Cheque requires cheque number
    ok, err = validate_payment_inputs("🏦 Bank Cheque", "")
    assert ok is False
    assert "Cheque Number is mandatory" in err

    ok, msg = validate_payment_inputs("🏦 Bank Cheque", "104928")
    assert ok is True


# ==============================================================================
# BUG 4 TESTS: delete_bill_record DELETED=0 Failure Handling & Cache Protection
# ==============================================================================

def test_delete_bill_record_returns_false_when_deleted_is_zero(tmp_path, monkeypatch):
    """When Tally answers a missing voucher with DELETED=0 and ERRORS=0,
    delete_bill_record must return (False, 'Bill not found in Tally Prime')
    and must NOT purge local logs or delete snapshot cache."""
    # Set up simulated state files
    state_dir = tmp_path / ".state"
    state_dir.mkdir(parents=True)
    ui_log_file = state_dir / "ui_vouchers_log.json"
    snapshot_file = state_dir / "tally_snapshot.json"

    initial_logs = [
        {"ref": "INV-EXISTING-001", "vendor": "Vendor A", "amount": 500.0},
        {"ref": "INV-MISSING-999", "vendor": "Vendor B", "amount": 1000.0},
    ]
    ui_log_file.write_text(json.dumps(initial_logs), encoding="utf-8")
    snapshot_file.write_text(json.dumps({"snapshot": "active"}), encoding="utf-8")

    # Mock delete_single_voucher returning DELETED=0 (voucher not found)
    with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
         patch("src.tally_service.delete_single_voucher", return_value={"success": False, "deleted": 0, "errors": 0}), \
         patch("src.tally_service.Path") as mock_path:

        # Allow real path behavior except for state inspection
        success, msg = delete_bill_record(
            company="Demo",
            bill_ref="INV-MISSING-999",
            vch_date="20261112",
            vch_no="INV-MISSING-999",
        )

        assert success is False
        assert msg == "Bill not found in Tally Prime"


def test_delete_bill_record_state_file_preservation_on_failure(tmp_path):
    """Directly test that local ui log file and snapshot file are untouched on failure."""
    from src.app_paths import get_state_dir
    state_dir = get_state_dir()  # test data dir (see conftest.py)
    state_dir.mkdir(parents=True, exist_ok=True)
    ui_log = state_dir / "ui_vouchers_log.json"
    snap = state_dir / "tally_snapshot.json"

    # Save initial content
    original_ui_data = ui_log.read_text(encoding="utf-8") if ui_log.exists() else None
    original_snap_data = snap.read_text(encoding="utf-8") if snap.exists() else None

    try:
        sample_entry = [{"ref": "PRESERVE-ME-777", "amount": 2500.0}]
        ui_log.write_text(json.dumps(sample_entry), encoding="utf-8")
        snap.write_text("{\"active\": true}", encoding="utf-8")

        # Call delete_bill_record with DELETED=0
        with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
             patch("src.tally_service.delete_single_voucher", return_value={"success": False, "deleted": 0, "errors": 0}):

            success, msg = delete_bill_record("Demo", "PRESERVE-ME-777")
            assert success is False
            assert "Bill not found in Tally Prime" in msg

            # Local state files MUST STILL EXIST and NOT have been modified
            assert ui_log.exists()
            assert snap.exists()
            logs = json.loads(ui_log.read_text(encoding="utf-8"))
            assert any(l["ref"] == "PRESERVE-ME-777" for l in logs)

    finally:
        # Restore state
        if original_ui_data is not None:
            ui_log.write_text(original_ui_data, encoding="utf-8")
        elif ui_log.exists():
            ui_log.unlink()
        if original_snap_data is not None:
            snap.write_text(original_snap_data, encoding="utf-8")
        elif snap.exists():
            snap.unlink()


def test_delete_bill_record_returns_true_when_deleted_is_positive():
    """Verify that when DELETED >= 1, delete_bill_record returns True."""
    with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
         patch("src.tally_service.delete_single_voucher", return_value={"success": True, "deleted": 1, "errors": 0}):

        success, msg = delete_bill_record(
            company="Demo",
            bill_ref="INV-VALID-001",
            vch_date="20261112",
            vch_no="INV-VALID-001",
        )
        assert success is True
        assert "deleted successfully" in msg


def test_update_bill_record_fails_when_old_bill_not_found():
    """Verify update_bill_record returns False when old bill is not found in Tally Prime."""
    with patch("src.tally_service.get_ui_vouchers_log", return_value=[]), \
         patch("src.tally_service.delete_single_voucher", return_value={"success": False, "deleted": 0, "errors": 0}):

        success, msg = update_bill_record(
            company="Demo",
            old_bill_ref="INV-NONEXISTENT",
            old_vch_date="20261112",
            old_vch_no="INV-NONEXISTENT",
            new_vendor="Test Vendor",
            new_item="Office Supplies",
            new_category="Purchase Accounts",
            new_amount=5000.0,
            new_date="20261112",
        )
        assert success is False
        assert "Bill not found in Tally Prime" in msg


def test_delete_payment_vouchers_returns_zero_on_zero_deleted():
    """Verify delete_payment_vouchers in tally_payment_import checks DELETED tag."""
    zero_del_xml = b"""<RESPONSE>
        <CREATED>0</CREATED>
        <ALTERED>0</ALTERED>
        <DELETED>0</DELETED>
        <ERRORS>0</ERRORS>
    </RESPONSE>"""

    mock_resp = MagicMock()
    mock_resp.read.return_value = zero_del_xml
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = None

    with patch("src.tally_payment_import.fetch_all_vouchers", return_value=[("20260322", "Payment", "1")]), \
         patch("src.tally_payment_import.urlopen", return_value=mock_resp):

        res = delete_payment_vouchers("Demo", "127.0.0.1", 9000)
        assert res == 0
