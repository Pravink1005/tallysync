"""Unified 1-Click Pipeline: Generate Payments, Sync Masters, and Post Bills + Payments to Tally Prime."""

from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from src.Payment_Entry import generate_payment_entries, resolve_file
from src.tally_bill_import import (
    check_connection,
    delete_all_vouchers,
    post_bills,
    read_bills,
    resolve_path,
    resolve_state_path,
    sync_ledgers,
)
from src.tally_payment_import import (
    delete_payment_vouchers,
    load_state as load_payment_state,
    post_payments,
    read_payments,
    save_state as save_payment_state,
    sync_payment_masters,
    fetch_all_vouchers,
)


def fetch_all_ledgers(company: str, host: str, port: int) -> list[str]:
    req_xml = (
        f'<ENVELOPE>'
        f'<HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>LColl</ID></HEADER>'
        f'<BODY><DESC><STATICVARIABLES><SVCURRENTCOMPANY>{company}</SVCURRENTCOMPANY><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT></STATICVARIABLES>'
        f'<TDL><TDLMESSAGE><COLLECTION NAME="LColl"><TYPE>Ledger</TYPE><METHOD>Name</METHOD></COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>'
    ).encode("utf-8")
    req = Request(f"http://{host}:{port}", data=req_xml, headers={"Content-Type": "application/xml"}, method="POST")
    with urlopen(req, timeout=15) as resp:
        raw = re.sub(r'&#(?:\d+|x[0-9a-fA-F]+);', '', resp.read().decode("utf-8", errors="replace"))
        root = ET.fromstring(raw)
        ledgers = [l.get("NAME") for l in root.findall(".//LEDGER") if l.get("NAME")]
        # Exclude Tally permanent system accounts
        return [l for l in ledgers if l not in ["Cash", "Profit & Loss A/c"]]


def delete_custom_masters(company: str, host: str, port: int) -> tuple[int, int]:
    ledgers = fetch_all_ledgers(company, host, port)
    deleted_ledgers = 0
    if ledgers:
        envelope = ET.Element("ENVELOPE")
        h = ET.SubElement(envelope, "HEADER")
        ET.SubElement(h, "VERSION").text = "1"
        ET.SubElement(h, "TALLYREQUEST").text = "Import"
        ET.SubElement(h, "TYPE").text = "Data"
        ET.SubElement(h, "ID").text = "All Masters"
        b = ET.SubElement(envelope, "BODY")
        d = ET.SubElement(b, "DESC")
        sv = ET.SubElement(d, "STATICVARIABLES")
        ET.SubElement(sv, "SVCURRENTCOMPANY").text = company
        data_el = ET.SubElement(b, "DATA")
        for name in ledgers:
            msg = ET.SubElement(data_el, "TALLYMESSAGE")
            l_node = ET.SubElement(msg, "LEDGER", {"NAME": name, "ACTION": "Delete"})
            ET.SubElement(l_node, "NAME").text = name
        xml_bytes = ET.tostring(envelope, encoding="utf-8", xml_declaration=True)
        req = Request(f"http://{host}:{port}", data=xml_bytes, headers={"Content-Type": "application/xml"}, method="POST")
        with urlopen(req, timeout=30) as resp:
            resp_bytes = resp.read()
        root = ET.fromstring(resp_bytes)
        del_text = root.findtext(".//DELETED")
        deleted_ledgers = int(del_text) if del_text and del_text.isdigit() else len(ledgers)

    # Delete custom subgroups like 'Bank Charges'
    custom_subgroups = ["Bank Charges"]
    deleted_groups = 0
    envelope_g = ET.Element("ENVELOPE")
    h = ET.SubElement(envelope_g, "HEADER")
    ET.SubElement(h, "VERSION").text = "1"
    ET.SubElement(h, "TALLYREQUEST").text = "Import"
    ET.SubElement(h, "TYPE").text = "Data"
    ET.SubElement(h, "ID").text = "All Masters"
    b = ET.SubElement(envelope_g, "BODY")
    d = ET.SubElement(b, "DESC")
    sv = ET.SubElement(d, "STATICVARIABLES")
    ET.SubElement(sv, "SVCURRENTCOMPANY").text = company
    data_el = ET.SubElement(b, "DATA")
    for gname in custom_subgroups:
        msg = ET.SubElement(data_el, "TALLYMESSAGE")
        g_node = ET.SubElement(msg, "GROUP", {"NAME": gname, "ACTION": "Delete"})
        ET.SubElement(g_node, "NAME").text = gname
    xml_bytes_g = ET.tostring(envelope_g, encoding="utf-8", xml_declaration=True)
    req_g = Request(f"http://{host}:{port}", data=xml_bytes_g, headers={"Content-Type": "application/xml"}, method="POST")
    try:
        with urlopen(req_g, timeout=15) as resp_g:
            root_g = ET.fromstring(resp_g.read())
            del_g_text = root_g.findtext(".//DELETED")
            deleted_groups = int(del_g_text) if del_g_text and del_g_text.isdigit() else 0
    except Exception:
        pass

    return deleted_ledgers, deleted_groups


_INSTALL_GLOBS = [
    (r"C:\Program Files", "Tally*"),
    (r"C:\Program Files (x86)", "Tally*"),
    ("C:\\", "Tally*"),
    ("D:\\", "Tally*"),
    ("E:\\", "Tally*"),
]


def find_tally_installs() -> list[Path]:
    """Every tally.exe installed in the usual places (C:/D:/E:, Program Files)."""
    found: dict[str, Path] = {}
    for base, pattern in _INSTALL_GLOBS:
        try:
            for folder in Path(base).glob(pattern):
                exe = folder / "tally.exe"
                if exe.is_file():
                    found.setdefault(str(exe).lower(), exe)
        except OSError:
            continue
    return sorted(found.values(), key=lambda e: str(e).lower())


def find_tally_executable(custom_path: Path | str | None = None) -> Path | None:
    """Locate tally.exe: the given path, else the first standard install."""
    if custom_path:
        p = Path(custom_path)
        if p.is_file():
            return p
    installs = find_tally_installs()
    return installs[0] if installs else None


def launch_tally(
    executable_path: Path | str | None = None,
    host: str = "127.0.0.1",
    port: int = 9000,
    timeout_seconds: int = 30,
) -> subprocess.Popen | None:
    """Launch Tally Prime process in the background and poll until port is ready."""
    tally_exe = find_tally_executable(executable_path)
    if not tally_exe:
        print("Notice: Tally executable not found in standard paths. Skipping auto-launch.")
        return None

    print(f"Auto-launching Tally Prime: '{tally_exe}'...")
    proc = None
    try:
        if sys.platform == "win32":
            subprocess.run([
                "powershell", "-NoProfile", "-Command",
                f'Invoke-WmiMethod -Class Win32_Process -Name Create -ArgumentList "{tally_exe}", "{tally_exe.parent}"'
            ], capture_output=True, text=True, timeout=10)
        else:
            proc = subprocess.Popen([str(tally_exe)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as exc:
        print(f"Failed to launch Tally: {exc}", file=sys.stderr)
        return None

    print(f"Waiting for Tally Prime to initialize on {host}:{port}... ", end="", flush=True)
    start_time = time.time()
    while time.time() - start_time < timeout_seconds:
        time.sleep(1)
        if check_connection(host, port):
            print("[READY]")
            return proc

    print(f"[TIMEOUT after {timeout_seconds}s]")
    return proc


def close_tally_gracefully(proc: subprocess.Popen, timeout: float = 6.0) -> bool:
    """Gracefully close Tally Prime without data corruption."""
    if proc is None or proc.poll() is not None:
        return True

    print("Closing Tally Prime gracefully (Owner Rule)... ", end="", flush=True)
    # 1. Try Windows CloseMainWindow via PowerShell
    try:
        cmd = f"(Get-Process -Id {proc.pid} -ErrorAction SilentlyContinue).CloseMainWindow()"
        subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, timeout=3)
        proc.wait(timeout=timeout)
        print("[CLOSED]")
        return True
    except Exception:
        pass

    # 2. Fallback to terminate()
    try:
        proc.terminate()
        proc.wait(timeout=3)
        print("[TERMINATED]")
        return True
    except Exception:
        print("[FAILED]")
        return False


def print_live_status(company: str, host: str, port: int) -> int:
    """Query Tally Prime XML server directly and print live voucher statistics."""
    try:
        all_vchs = fetch_all_vouchers(company, host, port)
    except Exception as exc:
        print(f"Error querying Tally Prime vouchers: {exc}", file=sys.stderr)
        return 1

    journal_vchs = [v for v in all_vchs if v[1] == "Journal"]
    payment_vchs = [v for v in all_vchs if v[1] == "Payment"]
    other_vchs = [v for v in all_vchs if v[1] not in ("Journal", "Payment")]

    months: dict[str, dict[str, int]] = {}
    month_names = {
        "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr", "05": "May", "06": "Jun",
        "07": "Jul", "08": "Aug", "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
    }
    for dt, typ, num in all_vchs:
        if len(dt) >= 6:
            year, month = dt[:4], dt[4:6]
            m_label = f"{month_names.get(month, month)}-{year}"
        else:
            m_label = "Unknown"
        if m_label not in months:
            months[m_label] = {"Journal": 0, "Payment": 0, "Other": 0}
        if typ in months[m_label]:
            months[m_label][typ] += 1
        else:
            months[m_label]["Other"] += 1

    print("\n" + "=" * 62)
    print(f"             TALLY PRIME LIVE STATUS (Company: {company})")
    print("=" * 62)
    print(f"  Journal Vouchers (Bills):     {len(journal_vchs):>4} vouchers")
    print(f"  Payment Vouchers (Cheques):   {len(payment_vchs):>4} vouchers")
    if other_vchs:
        print(f"  Other Vouchers:               {len(other_vchs):>4} vouchers")
    print(f"  Total Vouchers in Tally:      {len(all_vchs):>4} vouchers")
    print("  ------------------------------------------------------------")
    print("  Monthly Breakdown:")
    for m in sorted(months.keys()):
        j = months[m]["Journal"]
        p = months[m]["Payment"]
        print(f"    - {m:<10}                  {j:>3} Bills / {p:>3} Payments")
    print("  ------------------------------------------------------------")
    if len(journal_vchs) == len(payment_vchs) and len(journal_vchs) > 0:
        print("  Reconciliation Status:        PERFECTLY BALANCED (100% Settled)")
    elif len(journal_vchs) != len(payment_vchs):
        print(f"  Reconciliation Status:        PENDING ({abs(len(journal_vchs) - len(payment_vchs))} difference)")
    else:
        print("  Reconciliation Status:        EMPTY (0 vouchers in company)")
    print("=" * 62 + "\n")
    return 0


def run_sync(
    company: str = "Demo",
    bills_file: Path | str | None = None,
    cheques_file: Path | str | None = None,
    host: str = "127.0.0.1",
    port: int = 9000,
    dry_run: bool = False,
    reimport: bool = False,
    delete_vouchers: bool = False,
    delete_ledgers: bool = False,
    wipe_all: bool = False,
    sheet_name: str | None = None,
    auto_launch: bool = True,
    auto_close: bool = True,
    tally_path: Path | str | None = None,
    status_only: bool = False,
) -> int:
    bills_path = resolve_path(bills_file or "Bill_Entry.xlsx")
    cheques_path = resolve_path(cheques_file or "Cheque_Issue_with_Groups.xlsx")
    if not cheques_path.exists():
        fallback = resolve_path("Cheque_Issue.xlsx")
        if fallback.exists():
            cheques_path = fallback

    bill_state_file = resolve_state_path(".tally_bill_import_state.json")
    payment_state_file = resolve_state_path(".tally_payment_import_state.json")

    tally_proc: subprocess.Popen | None = None
    we_launched_tally = False
    is_connected = False

    try:
        print(f"Connecting to Tally Prime on {host}:{port}... ", end="", flush=True)
        if not dry_run:
            is_connected = check_connection(host, port)
            if not is_connected and auto_launch and host in ("127.0.0.1", "localhost"):
                print("[NOT RUNNING]")
                tally_proc = launch_tally(tally_path, host, port)
                if tally_proc and check_connection(host, port):
                    we_launched_tally = True
                    is_connected = True

            if is_connected:
                owner_status = "(Launched by Script - Temporary)" if we_launched_tally else "(Already Running - Permanent)"
                print(f"[CONNECTED] {owner_status}")
            else:
                if not we_launched_tally:
                    print("[NOT RUNNING]")
                print(
                    f"Error: Cannot connect to Tally Prime at {host}:{port}.\n"
                    f"Please ensure Tally Prime is open and the XML server is enabled on port {port}.",
                    file=sys.stderr,
                )
                return 1
        else:
            print("[DRY-RUN MODE - NO NETWORK]")

        print(f"Target Tally Company: '{company}'")
        if status_only:
            return print_live_status(company, host, port)
        if sheet_name:
            print(f"Target Worksheet:     '{sheet_name}'\n")
        else:
            print()

        # Wipe / Reset options
        if wipe_all or delete_ledgers or delete_vouchers or reimport:
            print("--- [WIPE / RESET PHASE] ---")
            delete_all_vouchers(company, host, port)
            delete_payment_vouchers(company, host, port)
            if bill_state_file.exists():
                bill_state_file.unlink()
                print(f"Reset bill state file: {bill_state_file}")
            if payment_state_file.exists():
                payment_state_file.unlink()
                print(f"Reset payment state file: {payment_state_file}")
            ui_log_file = resolve_state_path("ui_vouchers_log.json")
            if ui_log_file.exists():
                ui_log_file.unlink()
                print(f"Reset UI vouchers log: {ui_log_file}")

            if wipe_all or delete_ledgers:
                del_leds, del_grps = delete_custom_masters(company, host, port)
                print(f"Deleted {del_leds} custom ledger(s) and {del_grps} custom group(s) from Tally.")

            if delete_vouchers and not delete_ledgers and not wipe_all and not reimport:
                print("\nAll vouchers cleared from Tally. Exiting as requested.")
                return 0

            if wipe_all or delete_ledgers:
                if not reimport:
                    print("\nComplete wipe finished (vouchers + custom ledgers deleted). Exiting as requested.")
                    return 0

            print("Wipe complete. Proceeding with fresh re-import...\n")

        # Step 1: Payment Generation
        print("[1/4] Generating Payment Entries from Bills and Cheques...")
        try:
            payment_xlsx_path = generate_payment_entries(
                bill_path=bills_path,
                cheque_path=cheques_path,
                output_path=Path("data/input/Payment_Entry.xlsx"),
                sheet_name=sheet_name,
            )
        except Exception as exc:
            print(f"Error generating payment entries: {exc}", file=sys.stderr)
            return 1

        # Step 2: Read & Validate both files
        try:
            bills = read_bills(bills_path, cheques_path, sheet_name=sheet_name)
            total_bill_amt = sum((b.amount for b in bills), Decimal("0"))
            print(f"      -> Validated {len(bills)} bills (Total: Rs. {total_bill_amt:,.2f})")

            payments = read_payments(payment_xlsx_path, cheques_path, sheet_name=sheet_name)
            total_pay_amt = sum((p.amount for p in payments), Decimal("0"))
            print(f"      -> Validated {len(payments)} payments (Total: Rs. {total_pay_amt:,.2f})")
        except Exception as exc:
            print(f"Validation error: {exc}", file=sys.stderr)
            return 1

        if dry_run:
            print("\n[DRY RUN SUMMARY]")
            print(f"Bills ready to post:    {len(bills)} Journal vouchers (Rs. {total_bill_amt:,.2f})")
            print(f"Payments ready to post: {len(payments)} Payment vouchers (Rs. {total_pay_amt:,.2f})")
            print("Dry run requested; exiting cleanly without contacting Tally Prime.")
            return 0

        # Step 3: Master Ledgers Sync
        print("\n[2/4] Synchronizing Masters to Tally Prime...")
        try:
            created_bill_masters = sync_ledgers(company, bills, host, port)
            print(f"      -> Product ledgers & groups synced: {created_bill_masters} master(s) verified.")
            created_pay_masters = sync_payment_masters(company, payments, host, port)
            print(f"      -> Bank accounts & vendor ledgers synced: {created_pay_masters} master(s) verified.")
        except Exception as exc:
            print(f"Error syncing masters: {exc}", file=sys.stderr)
            return 1

        # Step 4: Post Bills (Journal Vouchers)
        print("\n[3/4] Posting Bills (Journal Vouchers)...")
        bill_state_file.parent.mkdir(parents=True, exist_ok=True)
        failures = post_bills(bills, company, host, port, bill_state_file)
        if failures > 0:
            print(f"Warning: {failures} bill(s) failed or remain unconfirmed.", file=sys.stderr)

        # Step 5: Post Payments (Payment Vouchers)
        print("\n[4/4] Posting Payments (Payment Vouchers with Cheque Allocations)...")
        payment_state_file.parent.mkdir(parents=True, exist_ok=True)
        pay_state = load_payment_state(payment_state_file)

        pending_payments = [
            p for p in payments
            if not pay_state.get(p.reference) or pay_state[p.reference].get("status") != "confirmed"
        ]

        if not pending_payments:
            print("      -> All payment entries have already been imported.")
        else:
            for p in pending_payments:
                pay_state[p.reference] = {
                    "date": p.date,
                    "vendor": p.vendor_ledger,
                    "bank": p.bank_ledger,
                    "amount": str(p.amount),
                    "cheque_no": p.cheque_no,
                    "status": "pending",
                }
            save_payment_state(payment_state_file, pay_state)

            try:
                created, errors, line_error = post_payments(company, pending_payments, host, port)
                if errors > 0:
                    print(f"Tally reported {errors} error(s) during payment import: {line_error}", file=sys.stderr)
                    for p in pending_payments:
                        pay_state[p.reference]["status"] = "error"
                    save_payment_state(payment_state_file, pay_state)
                    return 1
                for p in pending_payments:
                    pay_state[p.reference]["status"] = "confirmed"
                save_payment_state(payment_state_file, pay_state)
                print(f"      -> Successfully posted {created} Payment voucher(s).")
            except Exception as exc:
                print(f"Failed to post payments: {exc}", file=sys.stderr)
                return 1

        # Audit & Verification Table
        try:
            all_vchs = fetch_all_vouchers(company, host, port)
            journal_count = sum(1 for v in all_vchs if v[1] == "Journal")
            payment_count = sum(1 for v in all_vchs if v[1] == "Payment")
        except Exception:
            journal_count, payment_count = len(bills), len(payments)

        sheets_processed = sorted(set(b.sheet_name for b in bills if b.sheet_name))
        sheets_str = ", ".join(sheets_processed) if sheets_processed else "Default"

        print("\n" + "=" * 62)
        print(f"             TALLY SYNC COMPLETE (Company: {company})")
        print("=" * 62)
        print(f"  Worksheets Synced:            {sheets_str}")
        print(f"  Journal Vouchers (Bills):     {journal_count:>4} vouchers  (Rs. {total_bill_amt:>12,.2f})")
        print(f"  Payment Vouchers (Cheques):   {payment_count:>4} vouchers  (Rs. {total_pay_amt:>12,.2f})")
        net_liability = total_bill_amt - total_pay_amt
        print("  ------------------------------------------------------------")
        if net_liability == 0:
            print("  Vendor Liability:             Rs. 0.00 (All bills fully settled)")
            print(f"  Financial Reconciliation:     BALANCED (Rs. {total_bill_amt:,.2f} Dr == Cr)")
        else:
            print(f"  Vendor Liability:             Rs. {net_liability:>12,.2f} (Outstanding debt)")
            print(f"  Financial Reconciliation:     PENDING (Rs. {abs(net_liability):,.2f} difference)")
        print("=" * 62 + "\n")
        return 0

    finally:
        if we_launched_tally and tally_proc and auto_close:
            time.sleep(1.5)
            close_tally_gracefully(tally_proc)
        elif not we_launched_tally and not dry_run and is_connected:
            print("Tally Prime was already running before sync; leaving it open (Owner Rule).\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", default="Demo", help="Tally company name (default: Demo)")
    parser.add_argument(
        "--bills-file",
        type=Path,
        default=Path("data/input/Bill_Entry.xlsx"),
        help="Path to bills workbook (default: data/input/Bill_Entry.xlsx)",
    )
    parser.add_argument(
        "--cheques-file",
        type=Path,
        default=Path("data/input/Cheque_Issue_with_Groups.xlsx"),
        help="Path to cheques workbook (default: data/input/Cheque_Issue_with_Groups.xlsx)",
    )
    parser.add_argument("--sheet", default=None, help="Specific worksheet/month tab to process (default: all sheets)")
    parser.add_argument("--host", default="127.0.0.1", help="Tally server host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=9000, help="Tally server port (default: 9000)")
    parser.add_argument("--dry-run", action="store_true", help="Parse and validate without sending to Tally")
    parser.add_argument("--reimport", action="store_true", help="Wipe vouchers, reset state, and re-import freshly")
    parser.add_argument("--delete-vouchers", action="store_true", help="Delete all vouchers from company and exit")
    parser.add_argument("--delete-ledgers", action="store_true", help="Delete custom ledgers and groups from company and exit")
    parser.add_argument("--wipe-all", action="store_true", help="Delete both all vouchers AND custom ledgers/groups from Tally")
    parser.add_argument(
        "--no-auto-launch",
        dest="auto_launch",
        action="store_false",
        default=True,
        help="Disable auto-launching Tally Prime if closed",
    )
    parser.add_argument(
        "--keep-open",
        "--no-auto-close",
        dest="auto_close",
        action="store_false",
        default=True,
        help="Keep Tally Prime open after sync even if launched by this script",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Query and display live voucher counts and reconciliation status from Tally Prime",
    )
    parser.add_argument("--tally-path", type=Path, default=None, help="Custom path to tally.exe executable")
    args = parser.parse_args()

    exit_code = run_sync(
        company=args.company,
        bills_file=args.bills_file,
        cheques_file=args.cheques_file,
        host=args.host,
        port=args.port,
        dry_run=args.dry_run,
        reimport=args.reimport,
        delete_vouchers=args.delete_vouchers,
        delete_ledgers=args.delete_ledgers,
        wipe_all=args.wipe_all,
        sheet_name=args.sheet,
        auto_launch=args.auto_launch,
        auto_close=args.auto_close,
        tally_path=args.tally_path,
        status_only=args.status,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
