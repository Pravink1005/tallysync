"""Configuration settings for TallyFlow Enterprise FastAPI Backend."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import List, Union
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.app_paths import get_data_dir, get_app_dir, get_state_dir

# Application base directories
ROOT_DIR = get_data_dir()
APP_DIR = get_app_dir()
STATE_DIR = get_state_dir()


_OLD_SHARED_SECRET = "supersecret-tallyflow-jwt-token-key-2026-production-min32bytes"


def _install_secret() -> str:
    """Login-token secret unique to this install (created once, kept in the data folder).

    Older versions used one fixed secret for every install, so a token made on
    one PC was accepted by any other. Changing it signs everyone out once.
    """
    key_file = STATE_DIR / "jwt_secret.key"
    try:
        value = key_file.read_text(encoding="utf-8").strip()
        if len(value) >= 32:
            return value
    except OSError:
        pass
    value = secrets.token_urlsafe(48)
    try:
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(value, encoding="utf-8")
    except OSError:
        pass  # read-only folder: still unique for this run
    return value


class Settings(BaseSettings):
    # Database (Resolved through universal state path)
    DATABASE_URL: str = f"sqlite:///{STATE_DIR / 'tallyflow_system.db'}"

    # JWT & Auth Security
    JWT_SECRET: str = Field(default_factory=_install_secret)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # 8 hours

    # Account Lockout Policy
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # Tally Prime XML Gateway (Port 9000)
    TALLY_HOST: str = "127.0.0.1"
    TALLY_PORT: int = 9000
    TALLY_TIMEOUT_SECONDS: float = 5.0

    # CORS
    CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    ]

    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def resolve_sqlite_path(cls, v: str) -> str:
        if v and v.startswith("sqlite:///"):
            raw_path = v[len("sqlite:///"):]
            p = Path(raw_path)
            if not p.is_absolute():
                abs_p = (ROOT_DIR / p).resolve()
                return f"sqlite:///{abs_p.as_posix()}"
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return [str(v)]

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
if settings.JWT_SECRET == _OLD_SHARED_SECRET:  # e.g. copied from an old .env / .env.example
    settings.JWT_SECRET = _install_secret()
