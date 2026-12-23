"""
Create a company in Tally Prime (Tally's XML interface cannot create companies).

All input is posted to the Tally window itself (never to whatever window is in
front), so nothing can be typed into another program. The old helpers that
sent global keystrokes were removed in v2.0.8.
"""

import base64
import ctypes
import logging
import os
import re
import subprocess
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

try:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
except (AttributeError, ValueError):
    user32 = None
    kernel32 = None

INDIAN_STATES = [
    "Andaman and Nicobar Islands",
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chandigarh",
    "Chhattisgarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Ladakh",
    "Lakshadweep",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Puducherry",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal"
]


def check_tally_online(host: str | None = None, port: int | None = None) -> bool:
    """True if the chosen Tally Prime (Settings) answers on its XML port."""
    try:
        from src.tally_connection import resolve
        from src.tally_service import check_tally_online as _online
        host, port = resolve(host, port)
        return _online(host, port, timeout=2.0)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Window-targeted input: keys are posted to the Tally window itself, so they
# can never land in another program, and Tally does not need to be in front.
# (Tested on TallyPrime: typing, Enter, Esc, Alt+K and Ctrl+A all work this way.)
# ---------------------------------------------------------------------------
WM_KEYDOWN, WM_KEYUP, WM_CHAR, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x102, 0x104, 0x105
VK_RETURN, VK_ESCAPE, VK_CONTROL, VK_MENU, VK_LCONTROL, VK_LMENU = 0x0D, 0x1B, 0x11, 0x12, 0xA2, 0xA4


def find_tally_window(port: int):
    """Main window of the Tally Prime that serves `port` (title "TallyPrime:<port>")."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_proc(hwnd, _):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value == "Ganeshji":
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, 256)
            found.append((hwnd, title.value))
        return True

    user32.EnumWindows(enum_proc, 0)
    exact = [h for h, t in found if t.strip().endswith(f":{port}")]
    if exact:
        return exact[0]
    return found[0][0] if len(found) == 1 else None


def _lparam(vk: int, up: bool = False, alt: bool = False) -> int:
    lp = 1 | (user32.MapVirtualKeyW(vk, 0) << 16)
    if alt:
        lp |= 1 << 29
    if up:
        lp |= (1 << 30) | (1 << 31)
    return lp


def post_key(hwnd, vk: int, pause: float = 0.25) -> None:
    user32.PostMessageW(hwnd, WM_KEYDOWN, vk, _lparam(vk))
    user32.PostMessageW(hwnd, WM_KEYUP, vk, _lparam(vk, up=True))
    time.sleep(pause)


VK_SPACE = 0x20


def post_text(hwnd, text: str, pause: float = 0.3) -> None:
    for ch in text:
        if ch == " ":
            # Tally ignores a posted space character; it needs the Space key itself.
            user32.PostMessageW(hwnd, WM_KEYDOWN, VK_SPACE, _lparam(VK_SPACE))
            user32.PostMessageW(hwnd, WM_KEYUP, VK_SPACE, _lparam(VK_SPACE, up=True))
        else:
            user32.PostMessageW(hwnd, WM_CHAR, ord(ch), 1)
        time.sleep(0.02)
    time.sleep(pause)


def post_combo(hwnd, modifier: str, letter: str, pause: float = 0.8) -> None:
    """Alt+letter or Ctrl+letter for the Tally window only.

    Tally reads the modifier from the keyboard state, so it is set for Tally's
    input thread just for this key, then released (and Tally is told so).
    """
    alt = modifier == "alt"
    mods = (VK_MENU, VK_LMENU) if alt else (VK_CONTROL, VK_LCONTROL)
    vk = ord(letter.upper())
    tally_thread = user32.GetWindowThreadProcessId(hwnd, None)
    me = kernel32.GetCurrentThreadId()
    attached = user32.AttachThreadInput(me, tally_thread, True)
    state = (ctypes.c_ubyte * 256)()
    try:
        user32.GetKeyboardState(state)
        for m in mods:
            state[m] |= 0x80
        user32.SetKeyboardState(state)
        down_msg, up_msg = (WM_SYSKEYDOWN, WM_SYSKEYUP) if alt else (WM_KEYDOWN, WM_KEYUP)
        user32.PostMessageW(hwnd, down_msg, vk, _lparam(vk, alt=alt))
        time.sleep(0.15)
        user32.PostMessageW(hwnd, up_msg, vk, _lparam(vk, up=True, alt=alt))
        time.sleep(0.4)
    finally:
        for m in mods:
            state[m] &= 0x7F
        user32.SetKeyboardState(state)
        if attached:
            user32.AttachThreadInput(me, tally_thread, False)
        # Without this Tally keeps showing the Ctrl/Alt variants of its menus.
        user32.PostMessageW(hwnd, WM_SYSKEYUP if alt else WM_KEYUP, mods[0], _lparam(mods[0], up=True))
    time.sleep(pause)


def _company_open(name: str, host: str, port: int) -> bool:
    from src.tally_service import get_open_companies

    def norm(s: str) -> str:
        return " ".join(s.split()).lower()

    wanted = norm(name)
    return any(norm(c) == wanted for c in get_open_companies(host, port))



# ---------------------------------------------------------------------------
# Checks and diagnostics
# ---------------------------------------------------------------------------
_log = logging.getLogger("tallyflow_api")


def _is_elevated(pid: int | None = None) -> bool | None:
    """True if the process (default: this one) runs as administrator; None if unknown."""
    try:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                 wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        if pid is None:
            hproc = k32.GetCurrentProcess()
        else:
            hproc = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not hproc:
                return None
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(hproc, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            # Not allowed to look at its token: that only happens when it runs as administrator.
            return True if ctypes.get_last_error() == 5 else None
        elevation = wintypes.DWORD()
        size = wintypes.DWORD()
        ok = advapi32.GetTokenInformation(token, 20, ctypes.byref(elevation), 4, ctypes.byref(size))  # TokenElevation
        k32.CloseHandle(token)
        if pid is not None:
            k32.CloseHandle(hproc)
        return bool(elevation.value) if ok else None
    except Exception:
        return None


def _window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _capture(hwnd):
    """Picture of the Tally window (PIL image), or None. Works while Tally is in the background."""
    try:
        from PIL import Image
        gdi32 = ctypes.windll.gdi32
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w < 200 or h < 100:
            return None
        hdc = user32.GetWindowDC(hwnd)
        mdc = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        gdi32.SelectObject(mdc, bmp)
        user32.PrintWindow(hwnd, mdc, 2)  # PW_RENDERFULLCONTENT

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                        ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                        ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = w, -h, 1, 32
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)
        return Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    except Exception:
        return None


def _changed(before, after) -> bool:
    """Did the Tally screen visibly change? (Unknown pictures count as changed.)"""
    if before is None or after is None or before.size != after.size:
        return True
    from PIL import ImageChops
    diff = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v > 24 else 0)
    changed_pixels = diff.histogram()[255]
    return changed_pixels > (before.size[0] * before.size[1]) * 0.002


def _wait_screen(hwnd, ref, timeout: float):
    """The Tally screen once it has changed from `ref` and stopped changing (two equal pictures in a row). When it never changes the
    last picture is returned (the caller sees 'not changed'). When pictures cannot be taken, the old fixed wait is used."""
    end = time.time() + timeout
    prev = None
    while True:
        time.sleep(0.4)
        img = _capture(hwnd)
        if img is None or ref is None:
            time.sleep(1.2)
            return img
        if _changed(ref, img):
            if prev is not None and not _changed(prev, img):
                return img
            prev = img
        else:
            prev = None
        if time.time() > end:
            return img


_BLOCKING_TALLY_POPUPS = (
    "specify company/folder path",
    "incorrect file/folder path",
    "incorrect file",
    "oops!",
    "quit?",
    "quit yes",
)

_WRONG_CREATION_SCREENS = (
    "specify company/folder path",
    "incorrect file/folder path",
    "specify path",
    "specify company",
    "folder path",
    "incorrect file",
    "oops!",
    "select company",
    "select remote company",
    "select from drive",
    "list of companies",
    "company alteration",
    "select company to alter",
    "change company",
    "gateway of tally",
    "list of masters",
    "master creation",
    "quit?",
    "quit yes",
)

_WINRT_OCR_SCRIPT = """
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
$m = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethodDefinition
} | Select-Object -First 1
function Await($op, $t) {
    $task = $m.MakeGenericMethod($t).Invoke($null, @($op))
    $task.Wait()
    return $task.Result
}
$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $eng) {
    $lang = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Select-Object -First 1
    if ($lang) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang) }
}
if (-not $eng) { exit 0 }
$f = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:TALLY_OCR_IMG)) ([Windows.Storage.StorageFile])
$s = Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$d = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
$b = Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$r = Await ($eng.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Write-Output $r.Text
""".strip()

_WINRT_OCR_ENCODED = base64.b64encode(_WINRT_OCR_SCRIPT.encode("utf-16-le")).decode("ascii")


def _read_screen_text(img) -> str | None:
    """Extract visible text from a captured Tally window image via Windows OCR, or None."""
    if img is None or not hasattr(img, "save") or user32 is None:
        return None
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = Path(tmpdir) / "tally_screen.png"
            img.save(img_path, format="PNG")
            env = dict(os.environ, TALLY_OCR_IMG=str(img_path))
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", _WINRT_OCR_ENCODED],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if res.returncode != 0:
                return None
            return res.stdout.strip()
    except Exception:
        return None


def _has_wrong_screen(text: str, ignore: str = "") -> bool:
    """True when recognized Tally text matches a non-Company-Creation dialog or screen."""
    low = " ".join((text or "").lower().split())
    if ignore:
        ig = " ".join(ignore.lower().split())
        if ig:
            low = low.replace(ig, " ")
    return any(marker in low for marker in _WRONG_CREATION_SCREENS)


def _looks_like_company_creation(img, company_name: str = "") -> bool:
    """Verify via OCR that Tally actually opened/stayed on Company Creation.

    Returns True when OCR cannot inspect the frame (e.g. headless tests where `_capture`
    returns None, or OCR returned no readable text) so pixel-diff checks remain authoritative.
    """
    text = _read_screen_text(img)
    if not text:
        return True
    if _has_wrong_screen(text, ignore=company_name):
        return False
    low = " ".join(text.lower().split())
    return (
        "company creation" in low
        or ("company name" in low and ("mailing" in low or "pincode" in low or "state" in low))
        or ("company data path" in low and "mailing" in low)
    )


def _clear_blocking_popup(hwnd) -> None:
    """Dismiss a leftover modal/error popup (e.g. Specify Path / Oops!) before Alt+K."""
    for _ in range(3):
        text = _read_screen_text(_capture(hwnd))
        if not text:
            return
        low = " ".join(text.lower().split())
        if not any(marker in low for marker in _BLOCKING_TALLY_POPUPS):
            return
        post_key(hwnd, VK_ESCAPE, pause=0.5)


def _save_failure_picture(hwnd, company_name: str) -> str:
    """Save what the Tally window shows now; returns a short hint for the message."""
    img = _capture(hwnd)
    if img is None:
        return ""
    try:
        from src.app_paths import get_data_dir
        folder = get_data_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch for ch in company_name if ch.isalnum())[:30] or "company"
        path = folder / f"create_company_{safe}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        img.save(path)
        _log.warning("Create company '%s' failed; Tally screen saved to %s", company_name, path)
        return f" A picture of the Tally screen was saved as logs\\{path.name} in the TallyFlow data folder."
    except Exception:
        return ""


def _show_without_focus(hwnd) -> None:
    """Un-minimize Tally without taking the keyboard (needed to see its screen)."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        time.sleep(0.8)


ADMIN_HELP = ("Tally Prime is running as administrator, so Windows does not let TallyFlow type into it. "
              "Close Tally Prime and open it normally (not with 'Run as administrator'), then try again. "
              "Or create the company in Tally (Alt+K > Create); TallyFlow shows it automatically.")


def create_company_via_rpa(company_name, state="Tamil Nadu", pincode=None, address=None):
    """Create a company in Tally Prime by filling its Company Creation screen.

    Safety:
    * Only the Tally TallyFlow is connected to (Settings) is used, and only on this PC.
    * Every key is posted to that Tally window only: nothing can be typed into
      another program, even if the user clicks elsewhere meanwhile.
    * Success is confirmed by asking Tally (XML) whether the company now exists.

    Steps (as on TallyPrime): Alt+K > C (Create) > Name > Enter (mailing name
    is filled in) > address lines > State list > Pincode > Ctrl+A (save). Tally
    then shows "Company created successfully" with the Company Features screen,
    which is closed with Esc, Esc, Y (defaults kept).
    Returns (success, message).
    """
    if user32 is None or kernel32 is None:
        return False, "Creating a company from TallyFlow works only on Windows."

    if not company_name or not company_name.strip():
        return False, "Company Name cannot be empty."
    company_name = company_name.strip()

    from src.tally_connection import get_active
    host, port = get_active()
    if host not in ("127.0.0.1", "localhost", "::1"):
        return False, (f"The chosen Tally Prime runs on another computer ({host}). "
                       "Create the company in Tally on that computer.")
    if not check_tally_online(host, port):
        return False, f"Tally Prime is not running on port {port}. Please open Tally Prime first."

    try:
        if _company_open(company_name, host, port):
            return False, f"A company named '{company_name}' is already open in Tally Prime."
    except Exception:
        pass

    hwnd = find_tally_window(port)
    if not hwnd:
        return False, f"The Tally Prime window for port {port} was not found. Please make sure Tally Prime is open."

    # Windows blocks a normal program from sending keys to one run as administrator.
    if _is_elevated(_window_pid(hwnd)) and not _is_elevated():
        return False, ADMIN_HELP

    state = (state or "").strip()
    use_state = bool(state) and state.lower() != "not applicable"
    _show_without_focus(hwnd)

    _clear_blocking_popup(hwnd)

    # Company > Create, checking that Tally reacts before typing anything. Tally can be slow to draw the Company menu and the Company
    # Creation screen (a busy PC, a big company list): each step waits until the screen has changed AND stopped changing, and the whole
    # thing is tried twice, so a key is never sent into a screen that has not appeared yet.
    form = menu = before = None
    menu_opened = False
    for attempt in (1, 2):
        before = _capture(hwnd)
        post_combo(hwnd, "alt", "K", pause=0.3)
        menu = _wait_screen(hwnd, before, 6.0)
        if not _changed(before, menu):
            post_key(hwnd, VK_ESCAPE, pause=0.6)
            continue
        menu_opened = True
        post_text(hwnd, "C", pause=0.3)
        form = _wait_screen(hwnd, menu, 8.0)
        # Must differ from BOTH the dropdown menu AND the screen before it (otherwise
        # the menu merely dismissed back to `before`), AND show Company Creation via OCR.
        if _changed(menu, form) and _changed(before, form) and _looks_like_company_creation(form):
            break
        post_key(hwnd, VK_ESCAPE, pause=0.6)   # close the menu again, then try once more
        post_key(hwnd, VK_ESCAPE, pause=0.6)
    else:
        hint = _save_failure_picture(hwnd, company_name)
        if not menu_opened:
            return False, ("Tally Prime did not react to TallyFlow (its Company menu did not open). Nothing was typed. "
                           "If Tally runs as administrator, open it normally; otherwise close any message shown in "
                           "Tally and try again." + hint)
        return False, ("Tally Prime did not open the Company Creation screen. Nothing was typed." + hint)

    # Name, then Mailing Name (Tally fills it with the name)
    post_text(hwnd, company_name)
    post_key(hwnd, VK_RETURN)
    post_key(hwnd, VK_RETURN)

    # Address: one line per Enter; an empty line moves on to State
    for line in (address or "").replace("\r", "").split("\n")[:4]:
        if line.strip():
            post_text(hwnd, line.strip()[:60])
            post_key(hwnd, VK_RETURN)
    post_key(hwnd, VK_RETURN, pause=1.0)  # opens the List of States

    if use_state:
        post_text(hwnd, state, pause=0.8)  # filters the list
        post_key(hwnd, VK_RETURN, pause=0.8)  # picks it; cursor moves to Pincode
    else:
        post_key(hwnd, VK_RETURN, pause=0.8)  # keep "Not Applicable"

    # Re-verify Tally is still on Company Creation before typing Pincode or saving (Ctrl+A),
    # so a Pincode can never be entered into Select Company / Specify Path or an error popup.
    if not _looks_like_company_creation(_capture(hwnd), company_name=company_name):
        hint = _save_failure_picture(hwnd, company_name)
        return False, (f"Tally Prime left the Company Creation screen before finishing '{company_name}'. "
                       "Nothing further was typed." + hint)

    if use_state and pincode and str(pincode).strip():
        post_text(hwnd, str(pincode).strip()[:10])

    # Save the company (Ctrl+A accepts at once)
    post_combo(hwnd, "ctrl", "A", pause=2.0)

    # Confirm with Tally itself (a slow PC can take a while to create the data files)
    created = False
    for _ in range(60):
        try:
            if _company_open(company_name, host, port):
                created = True
                break
        except Exception:
            pass
        time.sleep(1)

    if not created:
        hint = _save_failure_picture(hwnd, company_name)
        return False, (f"Tally did not confirm that '{company_name}' was created. Please look at the Tally Prime "
                       "window: the Company Creation screen may still be open, or Tally may show a message "
                       "(for example that the company already exists). Finish or close it there, then click "
                       "Refresh in TallyFlow." + hint)

    # Close the "Company Features" screen that follows (defaults are kept)
    post_key(hwnd, VK_ESCAPE, pause=0.5)
    post_key(hwnd, VK_ESCAPE, pause=0.6)
    post_text(hwnd, "y", pause=0.8)

    try:
        sync_tally_ini_companies()  # load this company automatically next time Tally starts
    except Exception:
        pass
    return True, f"Company '{company_name}' successfully created & loaded in Tally Prime!"


def sync_tally_ini_companies(ini_path=None) -> list[str]:
    """Auto-detects all company databases in Tally's data directory and configures tally.ini
    so that every company automatically preloads into memory whenever Tally Prime launches.
    Returns list of company IDs added.
    """
    candidate_paths = [
        Path(ini_path) if ini_path else None,
        Path(r"C:\Program Files\TallyPrime\tally.ini"),
        Path(r"C:\Program Files (x86)\TallyPrime\tally.ini"),
        Path(r"C:\TallyPrime\tally.ini"),
        Path(r"D:\TallyPrime\tally.ini"),
    ]
    ini_file = next((p for p in candidate_paths if p and p.is_file()), None)
    if not ini_file:
        return []

    try:
        text = ini_file.read_text(encoding="utf-8")
        # Extract Data directory
        m = re.search(r"^[ \t]*Data=(.*)$", text, re.MULTILINE)
        data_dir = Path(m.group(1).strip()) if m else Path(r"C:\Users\Public\TallyPrime\data")
        if not data_dir.exists():
            return []

        company_ids = sorted([d.name for d in data_dir.iterdir() if d.is_dir() and d.name.isdigit()])
        if not company_ids:
            return []

        lines = text.splitlines()
        new_lines = []
        inserted = False

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("Default Companies="):
                continue
            if stripped.startswith("Load="):
                continue
            if ";;Specify list of companies to preload" in line and not inserted:
                new_lines.append(line)
                new_lines.append(";; ** TO STOP DEFAULT LOADING set the following line to NO")
                new_lines.append("Default Companies=Yes")
                for cid in company_ids:
                    new_lines.append(f"Load={cid}")
                inserted = True
                continue
            new_lines.append(line)

        if not inserted:
            new_lines.append("Default Companies=Yes")
            for cid in company_ids:
                new_lines.append(f"Load={cid}")

        new_text = "\n".join(new_lines) + "\n"
        ini_file.write_text(new_text, encoding="utf-8")
        return company_ids
    except Exception:
        return []


def smart_sync_companies(known_companies: list[str] = None) -> list[str]:
    """Silent, non-intrusive sync:
    1. Updates tally.ini with all company folders on disk so all companies auto-load on startup.
    2. Fetches active open companies via XML without sending intrusive keyboard events.
    3. Returns the list of active open companies.
    """
    try:
        sync_tally_ini_companies()
    except Exception:
        pass

    from src.tally_service import check_tally_online, get_open_companies
    if not check_tally_online():
        return []

    return get_open_companies()
