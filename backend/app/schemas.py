"""Pydantic schemas for request and response validation in TallyFlow."""

from __future__ import annotations

from typing import List, Optional, Any, Dict
from pydantic import BaseModel, Field, EmailStr


# ==============================================================================
# Health & Status
# ==============================================================================
class HealthResponse(BaseModel):
    status: str
    tally_online: bool
    tally_host: str
    tally_port: int
    environment: str


# ==============================================================================
# Authentication & User
# ==============================================================================
class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, description="Username / Login ID")
    password: str = Field(..., min_length=1, description="Password")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    permissions: List[str]
    assigned_companies: List[str]
    full_name: str
    username: str
    must_change_password: bool


class UserMeResponse(BaseModel):
    id: int
    username: str
    role: str
    full_name: str
    email: Optional[str] = None
    assigned_companies: List[str]
    permissions: List[str]
    is_active: bool
    must_change_password: bool


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, description="Minimum 8 characters")


# ==============================================================================
# User Administration
# ==============================================================================
class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=8)
    role: str = Field(default="customer", pattern="^(admin|customer)$")
    full_name: str = Field(..., min_length=2)
    email: Optional[EmailStr] = None
    company_scope_mode: str = Field(default="all", pattern="^(all|specific)$")
    assigned_companies: List[str] = Field(default_factory=list)
    feature_access_mode: str = Field(default="all", pattern="^(all|specific)$")
    permissions: List[str] = Field(default_factory=list)


class UserUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = Field(None, pattern="^(admin|customer)$")
    company_scope_mode: Optional[str] = Field(None, pattern="^(all|specific)$")
    assigned_companies: Optional[List[str]] = None
    feature_access_mode: Optional[str] = Field(None, pattern="^(all|specific)$")
    permissions: Optional[List[str]] = None
    is_active: Optional[bool] = None


class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    full_name: str
    email: Optional[str]
    assigned_companies: List[str]
    permissions: List[str]
    is_active: bool
    created_at: Optional[str]
    created_by: Optional[str]


# ==============================================================================
# Masters & Companies
# ==============================================================================
class CompanyResponse(BaseModel):
    companies: List[str]


class CompanyCreateRequest(BaseModel):
    company_name: str = Field(..., min_length=2)
    state: Optional[str] = "Tamil Nadu"
    pincode: Optional[str] = None
    address: Optional[str] = None


class MastersResponse(BaseModel):
    company: str
    vendors: List[str]
    items: List[str]
    banks: List[str]
    cash_ledgers: List[str]


class BankCreateRequest(BaseModel):
    company: str
    bank_name: str = Field(..., min_length=2)


# ==============================================================================
# Bills
# ==============================================================================
class BillItem(BaseModel):
    company: str
    vendor: str
    ref: str
    date: str
    amount: float
    original_amount: Optional[float] = None
    item: Optional[str] = "Goods/Services"
    partially_paid: bool = False
    created_at: Optional[str] = None
    time: Optional[str] = None


class PagedBillsResponse(BaseModel):
    items: List[BillItem]
    total: int
    page: int
    pages: int
    page_size: int
    total_amount: float


class BillCreateRequest(BaseModel):
    company: str
    vendor: str = Field(..., min_length=1, description="Supplier name is required")
    ref: str = Field(..., min_length=1, description="Invoice / Bill reference is required")
    date: str = Field(..., description="Date (YYYY-MM-DD or DD-MMM-YYYY)")
    amount: float = Field(..., gt=0, description="Amount must be greater than zero")
    item: str = Field(..., min_length=2, description="Item / Service description must be at least 2 characters")


class BillEditRequest(BaseModel):
    company: str
    vendor: str = Field(..., min_length=1)
    date: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)
    item: str = Field(..., min_length=2)


class BillDeleteRequest(BaseModel):
    company: str
    reason: str = Field(default="Purged via API", min_length=3)


# ==============================================================================
# Payments
# ==============================================================================
class PaymentRequest(BaseModel):
    company: str
    ref: str = Field(default="On Account", description="Bill reference to settle or 'On Account'")
    vendor: str = Field(..., min_length=1)
    payment_mode: str = Field(..., pattern="^(Cash|UPI|Bank Cheque|Net Banking \\(NEFT\\))$")
    payment_date: str
    amount: float = Field(..., gt=0)
    bank_account: Optional[str] = None
    instrument_ref: Optional[str] = Field(None, description="UTR / Cheque number")
    instrument_date: Optional[str] = Field(None, description="Cheque / Instrument Issue Date (YYYY-MM-DD)")


class SmartSplitInfo(BaseModel):
    bill_amount_cleared: float
    advance_amount: float
    advance_ref: Optional[str] = None


class PaymentResponse(BaseModel):
    success: bool
    message: str
    voucher_no: Optional[str] = None
    smart_split: SmartSplitInfo


# ==============================================================================
# Vendor Statement & Invoice Journey
# ==============================================================================
class PaymentDisbursementDetail(BaseModel):
    voucher_no: str
    date: str
    amount: float
    instrument: str
    bank_account: Optional[str] = None
    reference: Optional[str] = None
    narration: Optional[str] = None


class BillJourneyItem(BaseModel):
    bill_id: str
    voucher_no: str
    voucher_type: str = "Journal"
    bill_date: str
    bill_ref: Optional[str] = None
    item_description: str
    bill_amount: float
    paid_amount: float
    balance_amount: float
    status: str  # "SETTLED", "PARTIALLY_PAID", "UNPAID"
    settled_date: Optional[str] = None
    settlement_days: Optional[int] = None
    payments: List[PaymentDisbursementDetail] = Field(default_factory=list)


class VendorStatementItem(BaseModel):
    date: str
    voucher_type: str
    voucher_no: str
    reference: str
    amount: float
    instrument: str


class VendorStatementResponse(BaseModel):
    company: str
    vendor: str
    total_paid: float
    total_bills: float = 0.0
    closing_balance: float = 0.0
    invoices: List[BillJourneyItem] = Field(default_factory=list)
    unlinked_payments: List[PaymentDisbursementDetail] = Field(default_factory=list)
    vouchers: List[VendorStatementItem] = Field(default_factory=list)


# ==============================================================================
# Audit Logs
# ==============================================================================
class AuditLogItem(BaseModel):
    log_id: str
    timestamp: str
    username: str
    role: str
    action: str
    company: str
    target_ref: Optional[str] = None
    diff_summary: Optional[str] = None
    status: str


class PagedAuditLogsResponse(BaseModel):
    items: List[AuditLogItem]
    total: int
    page: int
    pages: int
    page_size: int
