"""Shared SQLite helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path


class ClosingConnection(sqlite3.Connection):
    """sqlite3 connection that also closes when its ``with`` block ends.

    A plain ``with sqlite3.connect(...) as conn:`` only commits or rolls back;
    the connection (and the file handle) stays open until garbage collection.
    On Windows that keeps the database file locked, which breaks deleting,
    backing up or replacing it.
    """

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def connect_wal(target_path: Path) -> sqlite3.Connection:
    """Open a WAL-mode connection that closes at the end of a ``with`` block."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target_path), factory=ClosingConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn
