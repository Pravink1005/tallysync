"""Convenience root wrapper for src/tally_bill_import.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from src.tally_bill_import import *

if __name__ == "__main__":
    sys.exit(main())
