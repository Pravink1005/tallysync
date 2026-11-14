"""Authentication endpoints for user sign-in, token retrieval, and password management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.db import get_db
from backend.app.models import User
from backend.app.schemas import (
    LoginRequest,
    TokenResponse,
    UserMeResponse,
    ChangePasswordRequest,
)
from backend.app.security import (
    verify_password,
    hash_password,
    create_access_token,
    check_login_lockout,
    record_failed_attempt,
    clear_failed_attempts,
    is_default_admin_password,
)
from backend.app.deps import get_current_user
from src.audit_service import log_activity

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate user credentials and issue a signed JWT access token."""
    username = req.username.strip().lower()
    client_ip = request.client.host if request.client else "127.0.0.1"

    # 1. Check Lockout Policy
    is_locked, rem_mins = check_login_lockout(username)
    if is_locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked due to 5 consecutive failed attempts. Please try again in {rem_mins} minute(s).",
        )

    # 2. Query User
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(req.password, user.password_hash):
        record_failed_attempt(username)
        # Log failed attempt in forensic audit trail
        log_activity(
            username=username,
            role="unknown" if not user else user.role,
            action="AUTH_LOGIN_FAILED",
            company="Global",
            target_ref=username,
            diff_summary=f"Failed login attempt from IP {client_ip}",
            ip_workstation=client_ip,
            status="FAILED",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 3. Check Account Status
    if not user.is_active:
        log_activity(
            username=username,
            role=user.role,
            action="AUTH_LOGIN_BLOCKED",
            company="Global",
            target_ref=username,
            diff_summary="Suspended account attempted login",
            ip_workstation=client_ip,
            status="BLOCKED",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is suspended. Please contact your system administrator.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 4. Successful Authentication
    clear_failed_attempts(username)
    must_change = (user.role == "admin" and is_default_admin_password(user.password_hash))

    # Parse assigned companies and permissions
    raw_comps = user.assigned_companies or "ALL"
    comps = ["ALL"] if raw_comps == "ALL" else [c.strip() for c in raw_comps.split(",") if c.strip()]

    raw_perms = user.permissions or "ALL"
    perms = ["ALL"] if raw_perms == "ALL" else [p.strip() for p in raw_perms.split(",") if p.strip()]

    # Generate JWT Token (8 hours expiry)
    token_claims = {
        "sub": user.username,
        "role": user.role,
        "permissions": perms,
        "assigned_companies": comps,
        "must_change_password": must_change,
        "full_name": user.full_name,
    }
    access_token = create_access_token(token_claims)

    # Write audit log
    log_activity(
        username=user.username,
        role=user.role,
        action="AUTH_LOGIN_SUCCESS",
        company=comps[0] if comps != ["ALL"] else "Global",
        target_ref=user.username,
        diff_summary=f"User signed in successfully from {client_ip}",
        ip_workstation=client_ip,
        status="SUCCESS",
    )

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        role=user.role,
        permissions=perms,
        assigned_companies=comps,
        full_name=user.full_name,
        username=user.username,
        must_change_password=must_change,
    )


@router.get("/me", response_model=UserMeResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserMeResponse:
    """Return the currently authenticated user's profile and permissions."""
    must_change = (current_user.role == "admin" and is_default_admin_password(current_user.password_hash))
    raw_comps = current_user.assigned_companies or "ALL"
    comps = ["ALL"] if raw_comps == "ALL" else [c.strip() for c in raw_comps.split(",") if c.strip()]
    raw_perms = current_user.permissions or "ALL"
    perms = ["ALL"] if raw_perms == "ALL" else [p.strip() for p in raw_perms.split(",") if p.strip()]

    return UserMeResponse(
        id=current_user.id,
        username=current_user.username,
        role=current_user.role,
        full_name=current_user.full_name,
        email=current_user.email,
        assigned_companies=comps,
        permissions=perms,
        is_active=bool(current_user.is_active),
        must_change_password=must_change,
    )


@router.post("/change-password")
def change_password(
    req: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Change the current user's password (enforces min 8 characters)."""
    if not verify_password(req.old_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password verification failed",
        )

    if req.old_password == req.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the old password",
        )

    new_hash = hash_password(req.new_password)
    current_user.password_hash = new_hash
    db.commit()

    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="AUTH_PASSWORD_CHANGED",
        company="Global",
        target_ref=current_user.username,
        diff_summary="User successfully updated account password",
        status="SUCCESS",
    )

    return {"message": "Password changed successfully"}


@router.post("/logout")
def logout(current_user: User = Depends(get_current_user)) -> dict:
    """Log out event (audited). Client should discard token."""
    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="AUTH_LOGOUT",
        company="Global",
        target_ref=current_user.username,
        diff_summary="User signed out",
        status="SUCCESS",
    )
    return {"message": "Logged out successfully"}
