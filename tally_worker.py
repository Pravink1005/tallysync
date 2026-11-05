"""Automated Background Worker Daemon: Watches Excel input files and syncs changes to Tally Prime.

Implements the Smart Owner Rule:
- When a file change is detected, invokes run_sync().
- If Tally is closed, auto-launches Tally Prime, posts entries, and gracefully closes.
- If Tally is already running, posts entries and leaves Tally open for the accountant.
- Handles partial updates:
    * New bill only -> Posts Journal voucher, records pending vendor liability.
    * Later cheque added -> Posts Payment voucher, clears vendor liability to Rs. 0.00.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

WORKSPACE_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(WORKSPACE_ROOT / "src"))
sys.path.insert(0, str(WORKSPACE_ROOT))

from src.tally_sync import resolve_path, run_sync


def get_file_mtimes(files: list[Path]) -> dict[Path, float]:
    """Get the latest modification timestamp for all watched files."""
    mtimes: dict[Path, float] = {}
    for f in files:
        if f.exists():
            try:
                mtimes[f] = f.stat().st_mtime
            except OSError:
                mtimes[f] = 0.0
        else:
            mtimes[f] = 0.0
    return mtimes


def watch_and_sync(
    company: str = "Demo",
    poll_interval: float = 3.0,
    once: bool = False,
    auto_launch: bool = True,
    auto_close: bool = True,
    tally_path: Path | str | None = None,
) -> None:
    bills_file = resolve_path("Bill_Entry.xlsx")
    cheques_file = resolve_path("Cheque_Issue_with_Groups.xlsx")
    watched_files = [bills_file, cheques_file]

    print("=" * 64)
    print("      TALLYSYNC AUTOMATED BACKGROUND WORKER ACTIVATED")
    print("=" * 64)
    print(f"  Target Company:      {company}")
    print(f"  Watching:            {bills_file}")
    print(f"                       {cheques_file}")
    print(f"  Polling Interval:    {poll_interval}s")
    print(f"  Owner Rule:          Auto-Launch (Closed) / Preserve (Open)")
    print("=" * 64)
    print("\n[WORKER READY] Listening for Excel modifications... (Press Ctrl+C to stop)\n")

    last_mtimes = get_file_mtimes(watched_files)

    try:
        while True:
            time.sleep(poll_interval)
            current_mtimes = get_file_mtimes(watched_files)

            changed = []
            for f in watched_files:
                if current_mtimes.get(f, 0) > last_mtimes.get(f, 0):
                    changed.append(f)

            if changed:
                changed_names = ", ".join(f.name for f in changed)
                timestamp = time.strftime("%H:%M:%S")
                print(f"\n[{timestamp}] Modification detected in: {changed_names}")
                print(f"[{timestamp}] Waiting 1.5s for Excel to release file lock...")
                time.sleep(1.5)

                # Update recorded timestamps
                last_mtimes = get_file_mtimes(watched_files)

                print(f"[{timestamp}] Starting automated Tally sync...")
                try:
                    run_sync(
                        company=company,
                        bills_file=bills_file,
                        cheques_file=cheques_file,
                        auto_launch=auto_launch,
                        auto_close=auto_close,
                        tally_path=tally_path,
                    )
                except Exception as exc:
                    print(f"[{timestamp}] Worker sync encountered error: {exc}", file=sys.stderr)

                print(f"\n[WORKER LISTENING] Monitoring for next update...\n")

            if once:
                break

    except KeyboardInterrupt:
        print("\n[WORKER STOPPED] Background watcher terminated gracefully.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", default="Demo", help="Tally company name (default: Demo)")
    parser.add_argument("--poll-interval", type=float, default=3.0, help="Check interval in seconds (default: 3.0)")
    parser.add_argument("--once", action="store_true", help="Run once without looping")
    parser.add_argument("--no-auto-launch", dest="auto_launch", action="store_false", default=True)
    parser.add_argument("--keep-open", "--no-auto-close", dest="auto_close", action="store_false", default=True)
    parser.add_argument("--tally-path", type=Path, default=None)
    args = parser.parse_args()

    watch_and_sync(
        company=args.company,
        poll_interval=args.poll_interval,
        once=args.once,
        auto_launch=args.auto_launch,
        auto_close=args.auto_close,
        tally_path=args.tally_path,
    )


if __name__ == "__main__":
    main()
