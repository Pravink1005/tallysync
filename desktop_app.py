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


def _redirect_missing_std_streams() -> Path:
    """Give windowed builds a real stdout/stderr.

    A PyInstaller app built with console=False and started from Explorer (a
    double-click) has sys.stdout and sys.stderr set to None. Uvicorn's logging
    setup writes to them, crashes inside its background thread, and the API
    server silently never starts. Send both streams to a log file instead.
    """
    log_dir = get_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"
    try:  # keep the log small: start fresh when it passes 2 MB
        if log_file.exists() and log_file.stat().st_size > 2 * 1024 * 1024:
            log_file.unlink()
    except OSError:
        pass
    if sys.stdout is None or sys.stderr is None:
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    return log_file


APP_LOG = _redirect_missing_std_streams()

from src.tally_service import check_tally_online
from src.tally_sync import find_tally_executable, launch_tally
from src.update_ui import UpdateController
from src.version import __version__
from src import updater

PORT = 8000
HOST = "127.0.0.1"

LOADING_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>TallyFlow</title>
<style>body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
font-family:Segoe UI,system-ui,sans-serif;background:#f8fafc;color:#0f172a}
.s{width:36px;height:36px;border:4px solid #cbd5e1;border-top-color:#2563eb;border-radius:50%;
animation:r 1s linear infinite;margin:0 auto 16px}@keyframes r{to{transform:rotate(360deg)}}
p{color:#475569;font-size:14px;text-align:center;margin:6px 0}</style></head>
<body><div><div class="s"></div><p style="font-size:18px;color:#0f172a">Starting TallyFlow...</p>
<p>The first start after an install or update can take up to a minute.</p></div>
<script>(function poll(){fetch('__APP_URL__/',{mode:'no-cors',cache:'no-store'})
.then(function(){location.replace('__APP_URL__/')}).catch(function(){setTimeout(poll,1000)});})();</script>
</body></html>"""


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
    import traceback
    try:
        import uvicorn
        from backend.app.main import app

        uvicorn.run(
            app,
            host=HOST,
            port=PORT,
            log_level="warning",
            access_log=False,
        )
    except BaseException:
        # Never fail silently: the window would load but every API call fails.
        with open(APP_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] API server crashed:\n")
            f.write(traceback.format_exc())
        raise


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


def check_update_without_webview():
    """Browser-fallback mode: ask with a native dialog instead of the overlay."""
    info = updater.check_for_update()
    if info and updater.ask_native(info):
        try:
            updater.apply_update(updater.download_update(info))
        except Exception as e:
            updater.logger.error("Update failed: %s", e)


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
    update_ctl = UpdateController()
    try:
        import webview

        # If the server is still starting (slow first launch while antivirus scans
        # new files), show a loading page that switches over once it answers.
        server_ready = is_port_in_use(PORT, HOST)
        window = webview.create_window(
            title=f"TallyFlow Enterprise v{__version__} - MCA Statutory ERP Automation",
            url=app_url if server_ready else None,
            html=None if server_ready else LOADING_HTML.replace("__APP_URL__", app_url),
            width=1440,
            height=900,
            min_size=(1024, 700),
            text_select=True,
            confirm_close=True,
            js_api=update_ctl.js_api,
        )
        update_ctl.attach(window)
        update_ctl.start_background_check()
        webview_launched = True
        webview.start()
    except Exception as e:
        print(f"[Notice] Native window unavailable ({e}), opening default browser...")

    # Fallback: If pywebview couldn't launch, open system browser and keep alive
    if not webview_launched:
        check_update_without_webview()
        webbrowser.open(app_url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            sys.exit(0)


if __name__ == "__main__":
    main()
