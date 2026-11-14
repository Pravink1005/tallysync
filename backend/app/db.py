"""Database engine and session management for TallyFlow."""

from __future__ import annotations

import sqlite3
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from typing import Generator

from backend.app.config import settings

# Engine configuration
connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    try:
        from pathlib import Path
        raw_path = settings.DATABASE_URL.replace("sqlite:///", "")
        db_path = Path(raw_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

engine_kwargs = {
    "connect_args": connect_args,
    "pool_pre_ping": True,
}
if not settings.DATABASE_URL.startswith("sqlite"):
    engine_kwargs.update({"pool_size": 30, "max_overflow": 30, "pool_timeout": 60})
else:
    from sqlalchemy.pool import QueuePool
    engine_kwargs.update({"poolclass": QueuePool, "pool_size": 30, "max_overflow": 30, "pool_timeout": 60})

engine = create_engine(settings.DATABASE_URL, **engine_kwargs)

# Enable SQLite WAL mode and foreign keys automatically
if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        if isinstance(dbapi_connection, sqlite3.Connection):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields an active database session and ensures closure."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
