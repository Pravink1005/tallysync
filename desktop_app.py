"""TallyFlow - Universal Windows Desktop Application Entrypoint.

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
from src.tally_sync import launch_tally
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
    """At startup, open the chosen Tally Prime if no Tally is running at all.

    Only the install that served the chosen Tally before (or the only one on
    this PC) is started; with several installs and no remembered choice,
    nothing is started rather than guessing. See tally_connection.tally_to_launch.
    """
    _, _, online = scan_tally_ports()
    if online:
        return
    try:
        from src.tally_connection import get_active, tally_to_launch
        exe, _reason = tally_to_launch()
        if exe:
            host, port = get_active()
            launch_tally(exe, host=host, port=port, timeout_seconds=30)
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


SINGLE_INSTANCE_MUTEX = "Local\\TallyFlowEnterprise_SingleInstance"
# Old builds titled the window "TallyFlow Enterprise v..."; match both.
WINDOW_TITLE_PREFIX = ("TallyFlow v", "TallyFlow Enterprise v")
_instance_mutex = None  # kept for the whole process lifetime


def acquire_single_instance() -> bool:
    """True if this is the only running TallyFlow (Windows named mutex)."""
    global _instance_mutex
    if os.name != "nt":
        return True
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _instance_mutex = kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def _find_tallyflow_window():
    """Handle of the open TallyFlow window (its title starts with WINDOW_TITLE_PREFIX)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if buf.value.startswith(WINDOW_TITLE_PREFIX):
                    found.append(hwnd)
                    return False
        return True

    user32.EnumWindows(callback, 0)
    return found[0] if found else None


def focus_existing_window(wait_seconds: float = 20.0) -> bool:
    """Bring the already-running TallyFlow window to the front."""
    import ctypes
    user32 = ctypes.windll.user32
    deadline = time.time() + wait_seconds
    while time.time() < deadline:  # the other copy may still be starting up
        hwnd = _find_tallyflow_window()
        if hwnd:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            else:
                user32.ShowWindow(hwnd, 5)  # SW_SHOW
            user32.SetForegroundWindow(hwnd)
            return True
        time.sleep(0.5)
    return False


def _stop_other_instances() -> None:
    """Kill other TallyFlow.exe processes (used when the open copy is stuck)."""
    if not getattr(sys, "frozen", False):
        return
    import psutil
    me = os.getpid()
    exe_name = Path(sys.executable).name.lower()
    for p in psutil.process_iter(["pid", "name"]):
        if p.info["pid"] != me and (p.info.get("name") or "").lower() == exe_name:
            try:
                p.kill()
                p.wait(5)
            except Exception:
                pass


def handle_second_launch() -> None:
    """Called when TallyFlow is already running: show it instead of starting again."""
    if focus_existing_window():
        sys.exit(0)
    # Running but no window after 20 s: the other copy is stuck.
    import ctypes
    answer = ctypes.windll.user32.MessageBoxW(
        None,
        "TallyFlow is already running but its window is not responding.\n\n"
        "Yes = restart TallyFlow\nNo = keep waiting",
        "TallyFlow",
        0x00000004 | 0x00000030 | 0x00040000,  # MB_YESNO | MB_ICONWARNING | MB_TOPMOST
    )
    if answer != 6:  # IDYES
        sys.exit(0)
    _stop_other_instances()


def main():
    """Main desktop application lifecycle."""
    # Only one TallyFlow at a time: a second launch just shows the open window.
    if not acquire_single_instance():
        handle_second_launch()

    # Ensure all data directories exist in AppData
    get_state_dir()

    # Smart auto-launch Tally Prime if found locally. Runs in the background:
    # Tally can take a minute to open its XML port, and TallyFlow's own window
    # must not wait for it (the header shows "online" once Tally is ready).
    threading.Thread(target=auto_launch_tally_if_needed, daemon=True, name="tally-autolaunch").start()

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
        # pywebview cancels every download unless this is on (Audit PDF / Excel,
        # attached files, cash report). With it, Windows' "Save As" window opens.
        webview.settings["ALLOW_DOWNLOADS"] = True
        window = webview.create_window(
            title=f"TallyFlow v{__version__}",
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
