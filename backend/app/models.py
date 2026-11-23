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


class AppSetting(Base):
    """Small JSON settings set by administrators (e.g. the cash limit rule)."""

    __tablename__ = "app_settings"

    key = Column(String, primary_key=True)
    value = Column(Text, nullable=False)  # JSON
    updated_at = Column(DateTime, nullable=True)
    updated_by = Column(String, nullable=True)


class Attachment(Base):
    """A bill image/PDF or payment proof stored in <data dir>/attachments.

    status: unlinked (uploaded, form not saved yet) -> active; replaced (a newer
    version exists); bill_deleted (its bill was deleted; file kept for audit).
    Files are never deleted by TallyFlow.
    """

    __tablename__ = "attachments"

    id = Column(String, primary_key=True)  # TF-ATT-XXXXXXXX
    company = Column(String, nullable=False, index=True)
    kind = Column(String, nullable=True)  # 'bill' or 'payment'
    ref = Column(String, nullable=True, index=True)  # bill number (payments: the bill paid)
    vendor = Column(String, nullable=True)
    pending_id = Column(String, nullable=True)  # saved while Tally was offline
    original_name = Column(String, nullable=False)
    stored_path = Column(String, nullable=False)  # relative to the attachments folder
    mime = Column(String, nullable=False)
    size = Column(Integer, nullable=False)
    sha256 = Column(String, nullable=False)
    original_sha256 = Column(String, nullable=False)  # before any photo shrinking
    status = Column(String, nullable=False, default="unlinked", index=True)
    replaces = Column(String, nullable=True)
    uploaded_by = Column(String, nullable=False)
    uploaded_at = Column(DateTime, nullable=False, default=datetime.now)
    linked_at = Column(DateTime, nullable=True)


class VoucherRecord(Base):
    """A bill or payment posted (or saved) through TallyFlow and its folder
    <data dir>/vouchers/<Company>/<YYYY-MM-DD>/<VoucherType>_Vch-<No>/.

    `id` is the TF-xxxxxxxx tag written into the Tally narration, so the
    voucher can always be found again even if Tally renumbers it.
    """

    __tablename__ = "voucher_records"

    id = Column(String, primary_key=True)            # TF-XXXXXXXX
    company = Column(String, nullable=False, index=True)
    kind = Column(String, nullable=False)              # 'bill' or 'payment'
    ref = Column(String, nullable=True, index=True)     # bill number (payments: bill paid)
    vendor = Column(String, nullable=True)
    vch_type = Column(String, nullable=True)           # as in Tally: Journal, Payment, ...
    vch_no = Column(String, nullable=True)             # as in Tally (None until known)
    vch_date = Column(String, nullable=True)           # YYYYMMDD
    folder = Column(String, nullable=False)            # relative to the vouchers folder
    details = Column(Text, nullable=False)             # JSON
    status = Column(String, nullable=False, default="posted")  # pending / posted / deleted
    pending_id = Column(String, nullable=True)
    created_by = Column(String, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=True)
