"""Endpoints for User Management and Provisioning (Admin Exclusive)."""

from __future__ import annotations

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.db import get_db
from backend.app.models import User
from backend.app.schemas import UserCreateRequest, UserUpdateRequest, UserResponse
from backend.app.deps import require_admin
from backend.app.security import hash_password
from src.audit_service import log_activity

router = APIRouter(prefix="/api/users", tags=["User Management"])


def _user_to_response(u: User) -> UserResponse:
    comps = ["ALL"] if u.assigned_companies == "ALL" else [c.strip() for c in (u.assigned_companies or "").split(",") if c.strip()]
    perms = ["ALL"] if u.permissions == "ALL" else [p.strip() for p in (u.permissions or "").split(",") if p.strip()]
    return UserResponse(
        id=u.id,
        username=u.username,
        role=u.role,
        full_name=u.full_name,
        email=u.email,
        assigned_companies=comps,
        permissions=perms,
        is_active=bool(u.is_active),
        created_at=str(u.created_at) if u.created_at else None,
        created_by=u.created_by,
    )


@router.get("", response_model=List[UserResponse])
def list_users(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[UserResponse]:
    """Admin-only: Retrieve all registered users."""
    users = db.query(User).order_by(User.id.asc()).all()
    return [_user_to_response(u) for u in users]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    req: UserCreateRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Admin-only: Provision a new customer or administrator account."""
    uname = req.username.strip().lower()
    existing = db.query(User).filter(User.username == uname).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{uname}' already exists",
        )

    # Mutually exclusive company assignment
    if req.role == "admin" or req.company_scope_mode == "all" or not req.assigned_companies:
        comps_val = "ALL"
    else:
        comps_val = ",".join(sorted(list(set(req.assigned_companies))))

    # Mutually exclusive feature permission assignment
    if req.role == "admin" or req.feature_access_mode == "all" or not req.permissions:
        perms_val = "ALL"
    else:
        perms_val = ",".join(sorted(list(set(req.permissions))))

    new_user = User(
        username=uname,
        password_hash=hash_password(req.password),
        role=req.role,
        full_name=req.full_name.strip(),
        email=str(req.email).strip() if req.email else None,
        assigned_companies=comps_val,
        permissions=perms_val,
        is_active=1,
        created_by=current_user.username,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="USER_CREATE",
        company=comps_val if comps_val != "ALL" else "Global",
        target_ref=uname,
        diff_summary=f"Created {req.role} account '{uname}' ({req.full_name}) with companies: {comps_val}, perms: {perms_val}",
        status="SUCCESS",
    )

    return _user_to_response(new_user)


@router.patch("/{username}", response_model=UserResponse)
def update_user(
    username: str,
    req: UserUpdateRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Admin-only: Update user permissions, company assignments, or details."""
    uname = username.strip().lower()
    user = db.query(User).filter(User.username == uname).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User '{username}' not found")

    diff_parts = []

    if req.full_name is not None:
        trimmed_name = req.full_name.strip()
        if trimmed_name and trimmed_name != user.full_name:
            diff_parts.append(f"Full Name: '{user.full_name}' ➔ '{trimmed_name}'")
            user.full_name = trimmed_name

    if req.email is not None:
        new_email = str(req.email).strip() if req.email else None
        if new_email != (user.email or None):
            diff_parts.append(f"Email: '{user.email}' ➔ '{new_email}'")
            user.email = new_email

    if req.role is not None and req.role != user.role:
        if uname == "admin" and req.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Primary system administrator role cannot be demoted",
            )
        diff_parts.append(f"Role: '{user.role}' ➔ '{req.role}'")
        user.role = req.role

    target_role = req.role if req.role is not None else user.role
    if target_role == "admin":
        if user.assigned_companies != "ALL":
            diff_parts.append(f"Companies: '{user.assigned_companies}' ➔ 'ALL'")
            user.assigned_companies = "ALL"
        if user.permissions != "ALL":
            diff_parts.append(f"Permissions: '{user.permissions}' ➔ 'ALL'")
            user.permissions = "ALL"
    else:
        if req.company_scope_mode is not None:
            new_comps = "ALL" if req.company_scope_mode == "all" or not req.assigned_companies else ",".join(sorted(list(set(req.assigned_companies))))
            if new_comps != user.assigned_companies:
                diff_parts.append(f"Companies: '{user.assigned_companies}' ➔ '{new_comps}'")
                user.assigned_companies = new_comps

        if req.feature_access_mode is not None:
            new_perms = "ALL" if req.feature_access_mode == "all" or not req.permissions else ",".join(sorted(list(set(req.permissions))))
            if new_perms != user.permissions:
                diff_parts.append(f"Permissions: '{user.permissions}' ➔ '{new_perms}'")
                user.permissions = new_perms

    if req.is_active is not None and int(req.is_active) != user.is_active:
        diff_parts.append(f"Active Status: '{user.is_active}' ➔ '{int(req.is_active)}'")
        user.is_active = int(req.is_active)

    db.commit()
    db.refresh(user)

    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="USER_UPDATE",
        company=user.assigned_companies if user.assigned_companies != "ALL" else "Global",
        target_ref=uname,
        diff_summary=" | ".join(diff_parts) if diff_parts else "No changes detected",
        status="SUCCESS",
    )

    return _user_to_response(user)


@router.post("/{username}/toggle", response_model=UserResponse)
def toggle_user(
    username: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Admin-only: Suspend or activate a user account."""
    uname = username.strip().lower()
    if uname == "admin":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Primary system admin cannot be suspended")

    user = db.query(User).filter(User.username == uname).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User '{username}' not found")

    user.is_active = 0 if user.is_active == 1 else 1
    db.commit()
    db.refresh(user)

    action_label = "Activated" if user.is_active == 1 else "Suspended"
    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="USER_STATUS_TOGGLE",
        company="Global",
        target_ref=uname,
        diff_summary=f"{action_label} account for user '{uname}'",
        status="SUCCESS",
    )

    return _user_to_response(user)


@router.delete("/{username}")
def delete_user(
    username: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Admin-only: Permanently delete a customer account."""
    uname = username.strip().lower()
    if uname == "admin":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Primary system admin cannot be deleted")

    user = db.query(User).filter(User.username == uname).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User '{username}' not found")

    db.delete(user)
    db.commit()

    log_activity(
        username=current_user.username,
        role=current_user.role,
        action="USER_DELETE",
        company="Global",
        target_ref=uname,
        diff_summary=f"Permanently purged user account '{uname}'",
        status="SUCCESS",
    )

    return {"success": True, "message": f"User '{username}' deleted permanently"}
