"""TallyFlow Enterprise - Universal Windows Desktop Application Entrypoint.

Bundles FastAPI backend + React SPA into a native Windows desktop window using
Microsoft Edge WebView2, with background Uvicorn daemon, Tally auto-detection,
and graceful fallback to system browser.
"""

from __future__ import annotations

import os
import sys
import time
import socket
import threading
import webbrowser
from pathlib import Path

# Pin application root directory to sys.path
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.app_paths import get_app_dir, get_data_dir, get_state_dir
from src.tally_service import check_tally_online
from src.tally_sync import find_tally_executable, launch_tally

PORT = 8000
HOST = "127.0.0.1"


def is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    """Check if local port is currently occupied."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((host, port)) == 0


def scan_tally_ports() -> tuple[str, int, bool]:
    """Auto-detect Tally Prime on standard and alternative ports."""
    ports_to_check = [9000, 9001, 9002, 9080]
    for p in ports_to_check:
        if check_tally_online("127.0.0.1", p, timeout=0.8):
            return "127.0.0.1", p, True
    return "127.0.0.1", 9000, False


def start_uvicorn():
    """Start Uvicorn FastAPI server in background thread."""
    import uvicorn
    from backend.app.main import app

    uvicorn.run(
        app,
        host=HOST,
        port=PORT,
        log_level="warning",
        access_log=False,
    )


def auto_launch_tally_if_needed():
    """If Tally Prime is not running, detect tally.exe and launch it."""
    _, _, online = scan_tally_ports()
    if not online:
        tally_exe = find_tally_executable()
        if tally_exe:
            try:
                launch_tally(tally_exe)
                # Wait briefly for Tally to open XML port
                time.sleep(3)
            except Exception:
                pass


def main():
    """Main desktop application lifecycle."""
    # Ensure all data directories exist in AppData
    get_state_dir()

    # Smart auto-launch Tally Prime if found locally
    auto_launch_tally_if_needed()

    # Start FastAPI backend in a daemon thread
    server_thread = threading.Thread(target=start_uvicorn, daemon=True)
    server_thread.start()

    # Wait until FastAPI starts listening
    app_url = f"http://{HOST}:{PORT}"
    for _ in range(50):
        if is_port_in_use(PORT, HOST):
            break
        time.sleep(0.1)

    # Attempt native desktop window via pywebview (Edge WebView2)
    webview_launched = False
    try:
        import webview

        window = webview.create_window(
            title="TallyFlow Enterprise - MCA Statutory ERP Automation",
            url=app_url,
            width=1440,
            height=900,
            min_size=(1024, 700),
            text_select=True,
            confirm_close=True,
        )
        webview_launched = True
        webview.start()
    except Exception as e:
        print(f"[Notice] Native window unavailable ({e}), opening default browser...")

    # Fallback: If pywebview couldn't launch, open system browser and keep alive
    if not webview_launched:
        webbrowser.open(app_url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            sys.exit(0)


if __name__ == "__main__":
    main()
