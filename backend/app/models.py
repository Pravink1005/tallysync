"""SQLAlchemy models mapped 1:1 to existing TallyFlow tables."""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, func
from backend.app.db import Base


class User(Base):
    """User account model matching the existing 'users' table."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)  # 'admin' or 'customer'
    full_name = Column(String, nullable=False)
    email = Column(String, nullable=True)
    assigned_companies = Column(String, default="ALL")
    permissions = Column(String, default="ALL")
    is_active = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow, server_default=func.now())
    created_by = Column(String, default="system")


class AuditLog(Base):
    """Audit log entry matching the existing 'audit_logs' table."""

    __tablename__ = "audit_logs"

    log_id = Column(String, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, server_default=func.now(), index=True)
    user_id = Column(Integer, nullable=True)
    username = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False)
    action = Column(String, nullable=False, index=True)
    company = Column(String, nullable=False, index=True)
    target_ref = Column(String, nullable=True)
    old_values = Column(Text, nullable=True)
    new_values = Column(Text, nullable=True)
    diff_summary = Column(Text, nullable=True)
    ip_workstation = Column(String, default="127.0.0.1")
    status = Column(String, nullable=False, default="SUCCESS")


class PendingEntry(Base):
    """A bill or payment saved while Tally Prime was offline, waiting to be posted.

    status: waiting -> posting -> posted | failed;  cancelled when deleted.
    `tag` (e.g. TF-1A2B3C4D) is written into the Tally narration so a retry can
    see whether the entry already reached Tally (never posted twice).
    """

    __tablename__ = "pending_entries"

    id = Column(String, primary_key=True, index=True)  # also used for the tag
    kind = Column(String, nullable=False)  # 'bill' or 'payment'
    company = Column(String, nullable=False, index=True)
    payload = Column(Text, nullable=False)  # JSON of the original request
    status = Column(String, nullable=False, default="waiting", index=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    tally_host = Column(String, nullable=False)
    tally_port = Column(Integer, nullable=False)
    created_by = Column(String, nullable=False, index=True)
    created_role = Column(String, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=True)
    posted_at = Column(DateTime, nullable=True)
    posted_by = Column(String, nullable=True)
    result_message = Column(Text, nullable=True)
