"""
Tally RPA Automator Module
Enables safe, native creation of company databases directly inside Tally Prime
using Windows desktop automation, avoiding unsupported XML schema errors.
"""

import ctypes
from ctypes import wintypes
import time
import urllib.request
import xml.etree.ElementTree as ET
import re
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


def send_key(vk, shift=False, ctrl=False, alt=False, hold=0.08):
    """Sends a single virtual key event with optional modifiers."""
    if alt:
        user32.keybd_event(0x12, 0, 0, 0)
        time.sleep(0.04)
    if ctrl:
        user32.keybd_event(0x11, 0, 0, 0)
        time.sleep(0.04)
    if shift:
        user32.keybd_event(0x10, 0, 0, 0)
        time.sleep(0.04)

    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(hold)
    user32.keybd_event(vk, 0, 2, 0)
    time.sleep(0.04)

    if shift:
        user32.keybd_event(0x10, 0, 2, 0)
    if ctrl:
        user32.keybd_event(0x11, 0, 2, 0)
    if alt:
        user32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.05)


def type_text(text):
    """Types a unicode string using Windows VkKeyScanW."""
    for ch in text:
        res = user32.VkKeyScanW(ord(ch))
        vk = res & 0xFF
        shift = bool((res >> 8) & 1)
        send_key(vk, shift=shift, hold=0.04)


def find_tally_hwnd(hdesk):
    """Finds the main Tally Prime HWND on the specified desktop."""
    tally_hwnd = [None]
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def enum_proc(hwnd, lparam):
        class_buff = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buff, 256)
        if class_buff.value == 'Ganeshji' and user32.IsWindowVisible(hwnd):
            tally_hwnd[0] = hwnd
            return False
        return True

    user32.EnumDesktopWindows(hdesk, WNDENUMPROC(enum_proc), 0)
    return tally_hwnd[0]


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

    state = (state or "").strip()
    use_state = bool(state) and state.lower() != "not applicable"

    # Company > Create
    post_combo(hwnd, "alt", "K")
    post_text(hwnd, "C", pause=1.2)

    # Name, then Mailing Name (Tally fills it with the name)
    post_text(hwnd, company_name)
    post_key(hwnd, VK_RETURN)
    post_key(hwnd, VK_RETURN)

    # Address: one line per Enter; an empty line moves on to State
    for line in (address or "").replace("\r", "").split("\n")[:4]:
        if line.strip():
            post_text(hwnd, line.strip()[:60])
            post_key(hwnd, VK_RETURN)
    post_key(hwnd, VK_RETURN, pause=0.8)  # opens the List of States

    if use_state:
        post_text(hwnd, state, pause=0.5)  # filters the list
        post_key(hwnd, VK_RETURN, pause=0.6)  # picks it; cursor moves to Pincode
        if pincode and str(pincode).strip():
            post_text(hwnd, str(pincode).strip()[:10])
    else:
        post_key(hwnd, VK_RETURN, pause=0.6)  # keep "Not Applicable"

    # Save the company (Ctrl+A accepts at once)
    post_combo(hwnd, "ctrl", "A", pause=2.0)

    # Confirm with Tally itself
    created = False
    for _ in range(20):
        try:
            if _company_open(company_name, host, port):
                created = True
                break
        except Exception:
            pass
        time.sleep(1)

    if not created:
        return False, (f"Tally did not confirm that '{company_name}' was created. Please look at the Tally Prime "
                       "window: the Company Creation screen may still be open (for example if the State was not "
                       "found). Finish or close it there, then click Refresh in TallyFlow.")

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


def load_company_via_rpa(company_name: str) -> tuple[bool, str]:
    """Automates Tally Prime to open/load an existing company into memory via Alt + F3."""
    if user32 is None or kernel32 is None:
        return False, "Tally RPA is only supported on Windows operating systems."

    if not company_name or not company_name.strip():
        return False, "Company Name cannot be empty."

    company_name = company_name.strip()

    if not check_tally_online():
        return False, "Tally Prime is not running. Please start Tally Prime first."

    hdesk = user32.OpenDesktopW("Default", 0, False, 0x01FF)
    if not hdesk:
        return False, "Could not access Windows Default interactive desktop."
    user32.SetThreadDesktop(hdesk)

    hwnd = find_tally_hwnd(hdesk)
    if not hwnd:
        user32.CloseDesktop(hdesk)
        return False, "Tally Prime window not found on screen."

    orig_fg = user32.GetForegroundWindow()

    try:
        # Bring Tally to foreground
        VK_MENU = 0x12
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, 2, 0)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.3)

        # Send Alt + F3 (Select Company) - VK_F3 is 0x72
        send_key(0x72, alt=True, hold=0.1)
        time.sleep(0.7)

        # Type the company name to filter the list
        type_text(company_name)
        time.sleep(0.3)

        # Press Enter to load the company
        send_key(0x0D, hold=0.1)
        time.sleep(1.0)
    finally:
        if orig_fg and orig_fg != hwnd:
            user32.keybd_event(VK_MENU, 0, 0, 0)
            user32.keybd_event(VK_MENU, 0, 2, 0)
            user32.SetForegroundWindow(orig_fg)
        user32.CloseDesktop(hdesk)

    # Verification via HTTP port 9000
    from src.tally_service import get_open_companies
    for _ in range(6):
        time.sleep(0.5)
        open_comps = get_open_companies()
        if any(company_name.lower() == c.lower() or company_name.lower() in c.lower() for c in open_comps):
            try:
                sync_tally_ini_companies()
            except Exception:
                pass
            return True, f"Company '{company_name}' successfully loaded into Tally Prime!"

    return False, f"Attempted to load '{company_name}', but it did not appear in open companies."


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
