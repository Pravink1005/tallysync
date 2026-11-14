"""Authentication security, JWT tokens, password hashing, and lockout policies."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from jose import JWTError, jwt

# Ensure project root is in sys.path to access src/
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.auth_service import hash_password, verify_password
from backend.app.config import settings

# In-memory login attempts tracker: {username: [timestamps]}
_failed_attempts: Dict[str, list[datetime]] = {}


def check_login_lockout(username: str) -> tuple[bool, Optional[int]]:
    """Check if an account is temporarily locked out due to excessive failed attempts.

    Returns:
        (is_locked, remaining_minutes)
    """
    u = username.strip().lower()
    now = datetime.now(timezone.utc)
    attempts = _failed_attempts.get(u, [])

    # Filter out attempts older than lockout window
    window = timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
    valid_attempts = [t for t in attempts if (now - t) < window]
    _failed_attempts[u] = valid_attempts

    if len(valid_attempts) >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
        oldest_valid = valid_attempts[0]
        remaining = int((window - (now - oldest_valid)).total_seconds() / 60) + 1
        return True, max(1, remaining)

    return False, None


def record_failed_attempt(username: str) -> None:
    """Record a failed login attempt for lockout tracking."""
    u = username.strip().lower()
    now = datetime.now(timezone.utc)
    if u not in _failed_attempts:
        _failed_attempts[u] = []
    _failed_attempts[u].append(now)


def clear_failed_attempts(username: str) -> None:
    """Clear failed attempts upon successful login."""
    u = username.strip().lower()
    _failed_attempts.pop(u, None)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a signed JWT access token."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode.update({"exp": expire, "iat": now})
    encoded_jwt = jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return encoded_jwt


def decode_access_token(token: str) -> Optional[dict]:
    """Decode and validate a JWT access token."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        return payload
    except JWTError:
        return None


def is_default_admin_password(password_hash: str) -> bool:
    """Check if an admin user is still using the initial default 'admin123' password."""
    return verify_password("admin123", password_hash)
