"""FastAPI dependencies for JWT authentication, database access, and RBAC authorization."""

from __future__ import annotations

from typing import List, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import User
from backend.app.security import decode_access_token, is_default_admin_password

security_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Validate JWT token, re-verify user status in DB, and enforce must_change_password."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    username: str = payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed access token payload",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Re-check user directly in DB so suspended/deleted users are locked out immediately
    user = db.query(User).filter(User.username == username.lower()).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account no longer exists",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account has been suspended by an administrator",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure user is not using the default password when accessing operational endpoints."""
    if current_user.role == "admin" and is_default_admin_password(current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Default password must be changed before accessing application features",
            headers={"X-Must-Change-Password": "true"},
        )
    return current_user


def require_admin(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Enforce admin-only access."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative privileges required",
        )
    return current_user


def require_permission(perm_key: str):
    """Enforce feature-level RBAC (admin bypasses, customer checked against permissions list)."""
    def _perm_checker(current_user: User = Depends(get_current_active_user)) -> User:
        if current_user.role == "admin":
            return current_user

        raw_perms = (current_user.permissions or "").strip()
        if raw_perms == "ALL":
            return current_user

        allowed_perms = [p.strip().lower() for p in raw_perms.split(",") if p.strip()]
        if perm_key.lower() not in allowed_perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access Denied: Account lacks required permission '{perm_key}'",
            )
        return current_user

    return _perm_checker


def require_any_permission(*perm_keys: str):
    """Like require_permission, but one of several features is enough."""
    def _perm_checker(current_user: User = Depends(get_current_active_user)) -> User:
        for key in perm_keys[:-1]:
            try:
                return require_permission(key)(current_user)
            except HTTPException:
                continue
        return require_permission(perm_keys[-1])(current_user)

    return _perm_checker


def verify_company_scope(requested_company: str, current_user: User) -> None:
    """Verify that the user has permission to access the target company."""
    if current_user.role == "admin":
        return

    raw_comps = (current_user.assigned_companies or "").strip()
    if raw_comps == "ALL":
        return

    allowed_comps = [c.strip().lower() for c in raw_comps.split(",") if c.strip()]
    req_clean = requested_company.strip().lower()

    if req_clean not in allowed_comps:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access Denied: Account is not authorized to access company '{requested_company}'",
        )
