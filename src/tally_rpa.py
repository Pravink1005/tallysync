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

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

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


def check_tally_online():
    """Checks if Tally HTTP XML port is responding."""
    try:
        req = urllib.request.urlopen("http://localhost:9000", timeout=2)
        return req.status == 200
    except Exception:
        return False


def create_company_via_rpa(company_name, state="Tamil Nadu", pincode=None, address=None):
    """
    Automates Tally Prime to create a new company database natively.
    Returns (success: bool, message: str).
    """
    if not company_name or not company_name.strip():
        return False, "Company Name cannot be empty."

    company_name = company_name.strip()

    # 1. Pre-flight check: Is Tally Prime running on port 9000?
    if not check_tally_online():
        return False, "Tally Prime is not running on port 9000. Please start Tally Prime first."

    # 2. Attach to Default desktop
    hdesk = user32.OpenDesktopW("Default", 0, False, 0x01FF)
    if not hdesk:
        return False, "Could not access Windows Default interactive desktop."
    user32.SetThreadDesktop(hdesk)

    hwnd = find_tally_hwnd(hdesk)
    if not hwnd:
        user32.CloseDesktop(hdesk)
        return False, "Tally Prime window not found on screen. Please ensure Tally Prime is open."

    orig_fg = user32.GetForegroundWindow()

    try:
        # 3. Bring Tally to foreground with Alt-unlock trick
        VK_MENU = 0x12
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, 2, 0)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.3)

        # 4. Open Company Menu: Alt + K
        send_key(ord('K'), alt=True, hold=0.1)
        time.sleep(0.6)

        # 5. Select 'Create Company' (Hotkey 'C')
        send_key(ord('C'), hold=0.1)
        time.sleep(1.0)

        # 6. Type Company Name
        type_text(company_name)
        time.sleep(0.2)
        send_key(0x0D)  # Enter -> Mailing Name
        time.sleep(0.1)

        # 7. Mailing Name -> accept default by pressing Enter
        send_key(0x0D)  # Enter -> Address line 1
        time.sleep(0.1)

        # 8. Address
        if address and address.strip():
            lines = address.strip().split("\n")
            for line in lines[:3]:
                if line.strip():
                    type_text(line.strip())
                send_key(0x0D)  # Enter
                time.sleep(0.08)
        # Empty line Enter moves cursor to State
        send_key(0x0D)  # Enter -> State
        time.sleep(0.2)

        # 9. State Selection (Crucial for GST)
        if state and state.strip().lower() != "not applicable":
            type_text(state.strip())
            time.sleep(0.2)
            send_key(0x0D)  # Enter -> Select from list
            time.sleep(0.1)

        # 10. Country is defaulted to India; Enter to Pincode
        if pincode and str(pincode).strip():
            send_key(0x0D)  # Enter pass Country
            time.sleep(0.08)
            type_text(str(pincode).strip())
            time.sleep(0.08)

        # 11. Save Company: Ctrl + A
        send_key(ord('A'), ctrl=True, hold=0.1)
        time.sleep(1.2)

        # 12. Save F11 Features: Ctrl + A
        send_key(ord('A'), ctrl=True, hold=0.1)
        time.sleep(0.8)

    finally:
        # Restore user's original active window
        if orig_fg and orig_fg != hwnd:
            user32.keybd_event(VK_MENU, 0, 0, 0)
            user32.keybd_event(VK_MENU, 0, 2, 0)
            user32.SetForegroundWindow(orig_fg)
        user32.CloseDesktop(hdesk)

    # 13. Verification via HTTP port 9000
    from src.tally_service import get_open_companies
    for _ in range(8):
        time.sleep(1)
        open_comps = get_open_companies()
        if any(company_name.lower() == c.lower() or company_name.lower() in c.lower() for c in open_comps):
            return True, f"Company '{company_name}' successfully created & loaded in Tally Prime!"

    return False, f"Company creation command sent, but '{company_name}' did not appear in Tally yet. Click Refresh."
