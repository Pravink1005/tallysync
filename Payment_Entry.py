"""Convenience root wrapper for src/Payment_Entry.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from src.Payment_Entry import main

if __name__ == "__main__":
    main()
