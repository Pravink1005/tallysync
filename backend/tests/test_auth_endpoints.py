"""Unit tests for Authentication, JWT lifecycle, and Account Lockout."""

from __future__ import annotations

import time
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from backend.app.security import create_access_token, _failed_attempts


def test_health_public(client: TestClient):
    """GET /api/health is publicly accessible."""
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert "tally_online" in data


def test_login_success_admin(client: TestClient):
    """POST /api/auth/login succeeds for valid admin and reports must_change_password=True."""
    res = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["role"] == "admin"
    assert data["must_change_password"] is True


def test_login_success_customer(client: TestClient):
    """POST /api/auth/login succeeds for customer with proper scopes."""
    res = client.post(
        "/api/auth/login",
        json={"username": "qa_customer_a", "password": "CustomerPass123!"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["role"] == "customer"
    assert "unpaid_bills" in data["permissions"]
    assert "QA_Company_A" in data["assigned_companies"]
    assert data["must_change_password"] is False


def test_login_invalid_password(client: TestClient):
    """POST /api/auth/login returns 401 on bad password."""
    res = client.post(
        "/api/auth/login",
        json={"username": "qa_customer_a", "password": "WrongPassword!"},
    )
    assert res.status_code == 401
    assert "Invalid username or password" in res.json()["detail"]


def test_login_lockout_after_five_failures(client: TestClient):
    """Account lockout triggers on 5 consecutive failures returning 429."""
    _failed_attempts.clear()
    user = "lockout_victim"
    for i in range(5):
        res = client.post("/api/auth/login", json={"username": user, "password": f"Wrong{i}"})
        assert res.status_code == 401

    # 6th attempt should trigger 429 Too Many Requests
    locked_res = client.post("/api/auth/login", json={"username": user, "password": "AnyPassword"})
    assert locked_res.status_code == 429
    assert "temporarily locked" in locked_res.json()["detail"]
    _failed_attempts.clear()


def test_login_suspended_account(client: TestClient):
    """Suspended accounts cannot log in (401)."""
    res = client.post(
        "/api/auth/login",
        json={"username": "suspended_user", "password": "SuspendedPass123!"},
    )
    assert res.status_code == 401
    assert "suspended" in res.json()["detail"].lower()


def test_auth_me(client: TestClient, superadmin_headers: dict):
    """GET /api/auth/me returns current user identity."""
    res = client.get("/api/auth/me", headers=superadmin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["username"] == "superadmin"
    assert data["role"] == "admin"


def test_expired_token_rejected(client: TestClient):
    """Expired JWT token is rejected with 401."""
    expired_token = create_access_token(
        {"sub": "superadmin", "role": "admin"},
        expires_delta=timedelta(seconds=-10),
    )
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401
    assert "expired" in res.json()["detail"].lower()


def test_suspended_user_token_rejected_at_runtime(client: TestClient):
    """Token for a suspended user is rejected on every request via live DB lookup."""
    token = create_access_token({"sub": "suspended_user", "role": "customer"})
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert "suspended" in res.json()["detail"].lower()


def test_must_change_password_blocks_operations(client: TestClient, default_admin_headers: dict):
    """Default admin with must_change_password=True is blocked from operational endpoints."""
    # Attempting to fetch companies should be blocked with 403
    res = client.get("/api/companies", headers=default_admin_headers)
    assert res.status_code == 403
    assert "Default password must be changed" in res.json()["detail"]


def test_change_password(client: TestClient, superadmin_headers: dict):
    """POST /api/auth/change-password validates current and updates password."""
    # 1. Invalid current password
    bad_res = client.post(
        "/api/auth/change-password",
        json={"old_password": "WrongPassword", "new_password": "NewValidPassword123!"},
        headers=superadmin_headers,
    )
    assert bad_res.status_code == 400

    # 2. Valid password change
    good_res = client.post(
        "/api/auth/change-password",
        json={"old_password": "SuperSecret2026!", "new_password": "UpdatedPassword2026!"},
        headers=superadmin_headers,
    )
    assert good_res.status_code == 200

    # Verify new password works
    login_res = client.post(
        "/api/auth/login",
        json={"username": "superadmin", "password": "UpdatedPassword2026!"},
    )
    assert login_res.status_code == 200

    # Revert back
    client.post(
        "/api/auth/change-password",
        json={"old_password": "UpdatedPassword2026!", "new_password": "SuperSecret2026!"},
        headers={"Authorization": f"Bearer {login_res.json()['access_token']}"},
    )


def test_logout_endpoint(client: TestClient, superadmin_headers: dict):
    """POST /api/auth/logout records audit log."""
    res = client.post("/api/auth/logout", headers=superadmin_headers)
    assert res.status_code == 200
    assert "Logged out successfully" in res.json()["message"]
