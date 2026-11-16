"""Universal Application Paths Manager for TallyFlow Enterprise.
Ensures seamless path resolution whether running in development,
portable mode, or packaged as a frozen PyInstaller Windows executable.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    """Return True if running as a compiled PyInstaller executable."""
    return getattr(sys, "frozen", False)


def get_app_dir() -> Path:
    """Return base directory for read-only static assets (code, templates, frontend/dist)."""
    if is_frozen():
        # In one-folder or one-file PyInstaller builds, _MEIPASS points to the bundled assets
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """Return base directory for writable user data (databases, logs, excel files).
    
    In frozen production mode, defaults to %APPDATA%/TallyFlow so non-admin users
    can read/write even when the app is installed in C:\\Program Files\\TallyFlow.
    In development mode, returns the project root.
    """
    custom_dir = os.environ.get("TALLYFLOW_DATA_DIR")
    if custom_dir:
        d = Path(custom_dir)
    elif is_frozen():
        appdata = os.environ.get("APPDATA")
        if appdata:
            d = Path(appdata) / "TallyFlow"
        else:
            d = Path(sys.executable).parent / "data_storage"
    else:
        d = get_app_dir()

    d.mkdir(parents=True, exist_ok=True)
    return d


def get_state_dir() -> Path:
    """Return the writable .state directory."""
    s = get_data_dir() / ".state"
    s.mkdir(parents=True, exist_ok=True)
    return s


def get_frontend_dist() -> Path:
    """Return the path to compiled React SPA in frontend/dist."""
    # First check in get_app_dir()
    dist1 = get_app_dir() / "frontend" / "dist"
    if dist1.exists():
        return dist1
    # Check directly under app dir (flattened bundle)
    dist2 = get_app_dir() / "dist"
    if dist2.exists():
        return dist2
    return dist1
