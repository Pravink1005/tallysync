"""Authentication & User Management Service for TallyFlow.

Provides secure role-based access control (Admin vs Customer), password hashing using
standard PBKDF2-HMAC-SHA256 with cryptographically secure random salts, and SQLite-backed
persistence with WAL mode.
"""

from __future__ import annotations

import hashlib
import hmac
from pathlib import Path
import secrets
import sqlite3
from typing import Any
from src.app_paths import get_state_dir
from src.sqlite_utils import connect_wal

# Default database location in .state
DEFAULT_DB_PATH = get_state_dir() / "tallyflow_system.db"

# Available Granular Feature Permissions
AVAILABLE_PERMISSIONS = {
    "add_bill": "📥 Add Bill (Record new supplier bills)",
    "pay_bill": "💵 Pay Bill (Settle bills & record payments)",
    "unpaid_bills": "🔴 Unpaid Bills (View pending unpaid bills)",
    "all_suppliers": "🟢 All Supplier Statements (View supplier statements & history)",
    "add_invoice": "🧾 Add Invoice (customers: create sales invoices in Tally, new customers created automatically)",
    "receive_payment": "🧾 Receive Payment (customers: record money received against sales invoices)",
    "customers": "👥 Customers (unpaid invoices and customer statements)",
    "pending": "🕒 Pending (bills / payments saved while Tally was offline: view, post, edit, delete)",
    "reports": "📊 Reports & Dashboard (bills and payments by date and supplier, paid and remaining, dues, PDF / Excel)",
}


def get_db_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open or initialize a SQLite connection with WAL mode enabled (closes at the end of a ``with`` block)."""
    return connect_wal(Path(db_path) if db_path else DEFAULT_DB_PATH)


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    if salt is None:
        salt = secrets.token_bytes(16)
    pw_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return f"{salt.hex()}${pw_hash.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plain password against a stored 'salt$hash' string."""
    try:
        salt_hex, hash_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
        return hmac.compare_digest(expected_hash.hex(), hash_hex)
    except Exception:
        return False


def init_auth_db(db_path: Path | str | None = None) -> None:
    """Initialize the users table and seed default admin account if not present."""
    with get_db_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'customer')),
                full_name TEXT NOT NULL,
                email TEXT,
                assigned_companies TEXT DEFAULT 'ALL',
                permissions TEXT DEFAULT 'ALL',
                is_active INTEGER DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                created_by TEXT DEFAULT 'system'
            );
            """
        )
        conn.commit()

        # Migration: ensure 'permissions' column exists for existing databases
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(users)")
        cols = [c["name"] for c in cursor.fetchall()]
        if "permissions" not in cols:
            cursor.execute("ALTER TABLE users ADD COLUMN permissions TEXT DEFAULT 'ALL'")
            conn.commit()

        # Seed default admin if table is empty
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'")
        admin_count = cursor.fetchone()["count"]
        if admin_count == 0:
            default_admin_hash = hash_password("admin123")
            conn.execute(
                """
                INSERT INTO users (username, password_hash, role, full_name, email, assigned_companies, permissions, is_active, created_by)
                VALUES (?, ?, ?, ?, ?, ?, 'ALL', 1, 'system');
                """,
                ("admin", default_admin_hash, "admin", "System Administrator", "admin@tallyflow.local", "ALL"),
            )
            conn.commit()


def authenticate_user(username: str, password: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    """Authenticate credentials. Returns user dict on success, None on failure."""
    init_auth_db(db_path)
    u_clean = username.strip().lower()
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, password_hash, role, full_name, email, assigned_companies, permissions, is_active, created_at FROM users WHERE lower(username) = ?",
            (u_clean,),
        )
        row = cursor.fetchone()
        if not row:
            return None

        if not row["is_active"]:
            return None

        if verify_password(password, row["password_hash"]):
            raw_comps = row["assigned_companies"] or "ALL"
            comps_list = [c.strip() for c in raw_comps.split(",") if c.strip()] if raw_comps != "ALL" else ["ALL"]
            raw_perms = row["permissions"] if "permissions" in row.keys() and row["permissions"] else "ALL"
            perms_list = [p.strip() for p in raw_perms.split(",") if p.strip()] if raw_perms != "ALL" else ["ALL"]
            return {
                "id": row["id"],
                "username": row["username"],
                "role": row["role"],
                "full_name": row["full_name"],
                "email": row["email"] or "",
                "assigned_companies": comps_list,
                "permissions": perms_list,
                "created_at": row["created_at"],
            }
    return None


def create_user(
    username: str,
    password: str,
    role: str = "customer",
    full_name: str = "",
    email: str = "",
    assigned_companies: str | list[str] = "ALL",
    permissions: str | list[str] = "ALL",
    created_by: str = "admin",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Create a new user account (Admin or Customer)."""
    init_auth_db(db_path)
    u_clean = username.strip().lower()
    if not u_clean:
        return {"success": False, "error": "Username cannot be blank"}
    if len(password) < 8:
        return {"success": False, "error": "Password must be at least 8 characters long"}
    if role not in ["admin", "customer"]:
        return {"success": False, "error": f"Invalid role '{role}'. Must be 'admin' or 'customer'"}

    if isinstance(assigned_companies, list):
        comps_str = ",".join(c.strip() for c in assigned_companies) if assigned_companies else "ALL"
    else:
        comps_str = str(assigned_companies).strip() or "ALL"

    if isinstance(permissions, list):
        perms_str = ",".join(p.strip() for p in permissions) if permissions else "ALL"
    else:
        perms_str = str(permissions).strip() or "ALL"

    fn = full_name.strip() or u_clean.capitalize()
    p_hash = hash_password(password)

    try:
        with get_db_connection(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO users (username, password_hash, role, full_name, email, assigned_companies, permissions, is_active, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?);
                """,
                (u_clean, p_hash, role, fn, email.strip(), comps_str, perms_str, created_by),
            )
            new_id = cursor.lastrowid
            conn.commit()
            return {
                "success": True,
                "user": {
                    "id": new_id,
                    "username": u_clean,
                    "role": role,
                    "full_name": fn,
                    "email": email.strip(),
                    "assigned_companies": comps_str,
                    "permissions": perms_str,
                },
            }
    except sqlite3.IntegrityError:
        return {"success": False, "error": f"User '{u_clean}' already exists"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def get_all_users(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return all users formatted for display in the Admin User Management panel."""
    init_auth_db(db_path)
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, username, role, full_name, email, assigned_companies, permissions, is_active, created_at, created_by
            FROM users
            ORDER BY role ASC, created_at DESC;
            """
        )
        rows = cursor.fetchall()
        users = []
        for r in rows:
            users.append({
                "id": r["id"],
                "username": r["username"],
                "role": r["role"],
                "full_name": r["full_name"],
                "email": r["email"] or "",
                "assigned_companies": r["assigned_companies"] or "ALL",
                "permissions": r["permissions"] or "ALL",
                "is_active": bool(r["is_active"]),
                "created_at": r["created_at"],
                "created_by": r["created_by"],
            })
        return users


def get_user_by_username(username: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    """Retrieve user record by username."""
    init_auth_db(db_path)
    u_clean = username.strip().lower()
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, role, full_name, email, assigned_companies, permissions, is_active, created_at FROM users WHERE lower(username) = ?",
            (u_clean,),
        )
        r = cursor.fetchone()
        if not r:
            return None
        return {
            "id": r["id"],
            "username": r["username"],
            "role": r["role"],
            "full_name": r["full_name"],
            "email": r["email"] or "",
            "assigned_companies": r["assigned_companies"] or "ALL",
            "permissions": r["permissions"] or "ALL",
            "is_active": bool(r["is_active"]),
            "created_at": r["created_at"],
        }


def update_user_password(username: str, new_password: str, db_path: Path | str | None = None) -> dict[str, Any]:
    """Change/reset a user's password."""
    if len(new_password) < 8:
        return {"success": False, "error": "New password must be at least 8 characters long"}
    u_clean = username.strip().lower()
    new_hash = hash_password(new_password)
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password_hash = ? WHERE lower(username) = ?", (new_hash, u_clean))
        conn.commit()
        if cursor.rowcount > 0:
            return {"success": True}
        return {"success": False, "error": f"User '{u_clean}' not found"}


def update_user_companies(username: str, assigned_companies: str | list[str], db_path: Path | str | None = None) -> dict[str, Any]:
    """Update assigned company permissions for a Customer."""
    u_clean = username.strip().lower()
    if isinstance(assigned_companies, list):
        comps_str = ",".join(c.strip() for c in assigned_companies) if assigned_companies else "ALL"
    else:
        comps_str = str(assigned_companies).strip() or "ALL"

    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET assigned_companies = ? WHERE lower(username) = ?", (comps_str, u_clean))
        conn.commit()
        if cursor.rowcount > 0:
            return {"success": True}
        return {"success": False, "error": f"User '{u_clean}' not found"}


def update_user_permissions(username: str, permissions: str | list[str], db_path: Path | str | None = None) -> dict[str, Any]:
    """Update feature permissions for a Customer user."""
    u_clean = username.strip().lower()
    if isinstance(permissions, list):
        perms_str = ",".join(p.strip() for p in permissions) if permissions else "ALL"
    else:
        perms_str = str(permissions).strip() or "ALL"

    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET permissions = ? WHERE lower(username) = ?", (perms_str, u_clean))
        conn.commit()
        if cursor.rowcount > 0:
            return {"success": True}
        return {"success": False, "error": f"User '{u_clean}' not found"}


def has_permission(user: dict[str, Any] | None, permission_key: str) -> bool:
    """Check if user has permission for a specific feature. Admins always have all permissions."""
    if not user:
        return False
    if user.get("role") == "admin":
        return True
    user_perms = user.get("permissions", ["ALL"])
    if isinstance(user_perms, str):
        user_perms = [p.strip() for p in user_perms.split(",") if p.strip()]
    return "ALL" in user_perms or permission_key in user_perms


def toggle_user_status(username: str, is_active: bool, db_path: Path | str | None = None) -> dict[str, Any]:
    """Activate or suspend a user account."""
    u_clean = username.strip().lower()
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        # Prevent deactivating the last active admin
        if not is_active:
            cursor.execute("SELECT role FROM users WHERE lower(username) = ?", (u_clean,))
            r = cursor.fetchone()
            if r and r["role"] == "admin":
                cursor.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin' AND is_active = 1")
                if cursor.fetchone()["count"] <= 1:
                    return {"success": False, "error": "Cannot deactivate the only active Admin account"}

        cursor.execute("UPDATE users SET is_active = ? WHERE lower(username) = ?", (1 if is_active else 0, u_clean))
        conn.commit()
        if cursor.rowcount > 0:
            return {"success": True}
        return {"success": False, "error": f"User '{u_clean}' not found"}


def delete_user(username: str, db_path: Path | str | None = None) -> dict[str, Any]:
    """Delete a user account permanently."""
    u_clean = username.strip().lower()
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        # Prevent deleting the last admin
        cursor.execute("SELECT role FROM users WHERE lower(username) = ?", (u_clean,))
        r = cursor.fetchone()
        if not r:
            return {"success": False, "error": f"User '{u_clean}' not found"}

        if r["role"] == "admin":
            cursor.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'")
            if cursor.fetchone()["count"] <= 1:
                return {"success": False, "error": "Cannot delete the primary/only Admin account"}

        cursor.execute("DELETE FROM users WHERE lower(username) = ?", (u_clean,))
        conn.commit()
        return {"success": True}
