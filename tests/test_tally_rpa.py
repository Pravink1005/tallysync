import pytest
from unittest.mock import patch, MagicMock
from src.tally_rpa import create_company_via_rpa, check_tally_online, INDIAN_STATES

def test_indian_states_list():
    assert "Tamil Nadu" in INDIAN_STATES
    assert "Karnataka" in INDIAN_STATES
    assert "Maharashtra" in INDIAN_STATES
    assert len(INDIAN_STATES) >= 28

def test_create_company_empty_name():
    success, msg = create_company_via_rpa("   ")
    assert success is False
    assert "cannot be empty" in msg

def test_create_company_tally_offline():
    with patch("src.tally_rpa.check_tally_online", return_value=False):
        success, msg = create_company_via_rpa("Test Co")
        assert success is False
        assert "not running on port 9000" in msg

def test_create_company_rpa_mocked_success():
    with patch("src.tally_rpa.check_tally_online", return_value=True), \
         patch("src.tally_rpa.find_tally_hwnd", return_value=12345), \
         patch("src.tally_rpa.user32") as mock_user32, \
         patch("src.tally_rpa.time.sleep"), \
         patch("src.tally_service.get_open_companies", return_value=["Demo", "NewCo Pvt Ltd"]), \
         patch("src.tally_rpa.sync_tally_ini_companies", return_value=[]):  # never touch the real tally.ini
        
        mock_user32.OpenDesktopW.return_value = 999
        mock_user32.GetForegroundWindow.return_value = 555
        
        success, msg = create_company_via_rpa(
            company_name="NewCo Pvt Ltd",
            state="Tamil Nadu",
            pincode="600001",
            address="123 Anna Salai"
        )
        assert success is True
        assert "NewCo Pvt Ltd" in msg
        assert "successfully created" in msg
