"""Pytest configuration and fixtures for TallyFlow Enterprise FastAPI backend tests."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Generator
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.main import app
from backend.app.db import Base, get_db
from backend.app.models import User, AuditLog
from backend.app.security import hash_password, create_access_token


@pytest.fixture(scope="session")
def test_db_path() -> Generator[str, None, None]:
    """Create a temporary SQLite database for test execution."""
    fd, path = tempfile.mkstemp(suffix=".db", prefix="test_tallyflow_")
    os.close(fd)
    yield path
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


from sqlalchemy.pool import NullPool

@pytest.fixture(scope="session")
def engine(test_db_path: str):
    eng = create_engine(
        f"sqlite:///{test_db_path}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    Base.metadata.create_all(bind=eng)
    return eng


@pytest.fixture(scope="session")
def TestingSessionLocal(engine):
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="session", autouse=True)
def seed_test_users(TestingSessionLocal):
    """Seed test users into the test database."""
    session = TestingSessionLocal()
    users = [
        # 1. Default admin (must_change_password = True)
        User(
            username="admin",
            password_hash=hash_password("admin123"),
            role="admin",
            full_name="Default Administrator",
            assigned_companies="ALL",
            permissions="ALL",
            is_active=1,
            created_by="system",
        ),
        # 2. Fully active admin with updated password (must_change_password = False)
        User(
            username="superadmin",
            password_hash=hash_password("SuperSecret2026!"),
            role="admin",
            full_name="Master Administrator",
            assigned_companies="ALL",
            permissions="ALL",
            is_active=1,
            created_by="system",
        ),
        # 3. Customer with access ONLY to QA_Company_A, permissions: unpaid_bills, add_bill (NO pay_bill)
        User(
            username="qa_customer_a",
            password_hash=hash_password("CustomerPass123!"),
            role="customer",
            full_name="QA Customer A",
            assigned_companies="QA_Company_A",
            permissions="unpaid_bills,add_bill",
            is_active=1,
            created_by="superadmin",
        ),
        # 4. Customer with access ONLY to QA_Company_B, permissions: pay_bill
        User(
            username="qa_customer_b",
            password_hash=hash_password("CustomerPass123!"),
            role="customer",
            full_name="QA Customer B",
            assigned_companies="QA_Company_B",
            permissions="pay_bill",
            is_active=1,
            created_by="superadmin",
        ),
        # 5. Suspended user
        User(
            username="suspended_user",
            password_hash=hash_password("SuspendedPass123!"),
            role="customer",
            full_name="Suspended Account",
            assigned_companies="ALL",
            permissions="ALL",
            is_active=0,
            created_by="superadmin",
        ),
        # 6. Customer for Demo_new with all operational permissions
        User(
            username="qa_customer_demo",
            password_hash=hash_password("DemoCustomerPass123!"),
            role="customer",
            full_name="QA Customer Demo",
            assigned_companies=os.environ.get("TALLYFLOW_TEST_COMPANY", "Demo_new"),
            permissions="add_bill,pay_bill,unpaid_bills,all_suppliers",
            is_active=1,
            created_by="superadmin",
        ),
    ]
    for u in users:
        session.add(u)
    session.commit()
    session.close()


@pytest.fixture
def db_session(TestingSessionLocal) -> Generator[Session, None, None]:
    """Yield a database session for each test, rolling back any mutations."""
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(TestingSessionLocal) -> Generator[TestClient, None, None]:
    """TestClient with overridden get_db dependency."""
    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def superadmin_token() -> str:
    claims = {
        "sub": "superadmin",
        "role": "admin",
        "permissions": ["ALL"],
        "assigned_companies": ["ALL"],
        "must_change_password": False,
        "full_name": "Master Administrator",
    }
    return create_access_token(claims)


@pytest.fixture
def superadmin_headers(superadmin_token: str) -> dict:
    return {"Authorization": f"Bearer {superadmin_token}"}


@pytest.fixture
def default_admin_token() -> str:
    claims = {
        "sub": "admin",
        "role": "admin",
        "permissions": ["ALL"],
        "assigned_companies": ["ALL"],
        "must_change_password": True,
        "full_name": "Default Administrator",
    }
    return create_access_token(claims)


@pytest.fixture
def default_admin_headers(default_admin_token: str) -> dict:
    return {"Authorization": f"Bearer {default_admin_token}"}


@pytest.fixture
def customer_a_token() -> str:
    claims = {
        "sub": "qa_customer_a",
        "role": "customer",
        "permissions": ["unpaid_bills", "add_bill"],
        "assigned_companies": ["QA_Company_A"],
        "must_change_password": False,
        "full_name": "QA Customer A",
    }
    return create_access_token(claims)


@pytest.fixture
def customer_a_headers(customer_a_token: str) -> dict:
    return {"Authorization": f"Bearer {customer_a_token}"}


@pytest.fixture
def customer_b_token() -> str:
    claims = {
        "sub": "qa_customer_b",
        "role": "customer",
        "permissions": ["pay_bill"],
        "assigned_companies": ["QA_Company_B"],
        "must_change_password": False,
        "full_name": "QA Customer B",
    }
    return create_access_token(claims)


@pytest.fixture
def customer_b_headers(customer_b_token: str) -> dict:
    return {"Authorization": f"Bearer {customer_b_token}"}


@pytest.fixture
def customer_demo_token() -> str:
    claims = {
        "sub": "qa_customer_demo",
        "role": "customer",
        "permissions": ["add_bill", "pay_bill", "unpaid_bills", "all_suppliers"],
        "assigned_companies": [os.environ.get("TALLYFLOW_TEST_COMPANY", "Demo_new")],
        "must_change_password": False,
        "full_name": "QA Customer Demo",
    }
    return create_access_token(claims)


@pytest.fixture
def customer_demo_headers(customer_demo_token: str) -> dict:
    return {"Authorization": f"Bearer {customer_demo_token}"}


@pytest.fixture(autouse=True)
def tally_not_read_for_tds_totals(monkeypatch):
    """TDS year totals are read from Tally; in tests Tally is not running unless a test supplies vouchers."""
    from backend.app.services import tally_gateway

    def offline(company, vendors):
        raise ConnectionError("Tally Prime is offline")
    monkeypatch.setattr(tally_gateway, "fetch_supplier_vouchers_for_tds", offline)
