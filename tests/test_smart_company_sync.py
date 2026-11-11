"""Unit tests for Smart Company Discovery & Tally Startup Sync."""

import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from src.tally_rpa import sync_tally_ini_companies, smart_sync_companies, load_company_via_rpa


def test_sync_tally_ini_companies_mocked(tmp_path):
    """Verify that sync_tally_ini_companies writes all disk company folders into tally.ini."""
    data_dir = tmp_path / "tally_data"
    data_dir.mkdir()
    (data_dir / "100000").mkdir()
    (data_dir / "100001").mkdir()
    (data_dir / "100002").mkdir()

    fake_ini = tmp_path / "tally.ini"
    fake_ini.write_text(
        f"[TALLY]\n;;Specify list of companies to preload\nDefault Companies=No\nLoad=100000\nData={data_dir.as_posix()}\n",
        encoding="utf-8"
    )

    synced_ids = sync_tally_ini_companies(str(fake_ini))
    assert synced_ids == ["100000", "100001", "100002"]

    content = fake_ini.read_text(encoding="utf-8")
    assert "Default Companies=Yes" in content
    assert "Load=100000" in content
    assert "Load=100001" in content
    assert "Load=100002" in content


def test_smart_sync_companies_silent(monkeypatch):
    """Verify smart_sync_companies executes non-intrusively and returns open companies."""
    with patch("src.tally_service.check_tally_online", return_value=True), \
         patch("src.tally_service.get_open_companies", return_value=["Demo", "Demo_new"]), \
         patch("src.tally_rpa.sync_tally_ini_companies", return_value=["100000", "100001"]):
        res = smart_sync_companies()
        assert res == ["Demo", "Demo_new"]
