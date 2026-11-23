"""Administrator settings (cash limit rule)."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_admin
from backend.app.models import User
from backend.app.services import cash_limit

router = APIRouter(prefix="/api/settings", tags=["Settings"])


class CashRule(BaseModel):
    single_limit: float = Field(10000.0, ge=1, description="One cash payment may not be above this (no exceptions)")
    day_notice: bool = Field(True, description="Tell the user when a supplier's cash for the day goes above day_limit")
    day_limit: float = Field(10000.0, ge=1)


@router.get("/cash-limit")
def get_cash_limit(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return cash_limit.get_rule(db)


@router.put("/cash-limit")
def put_cash_limit(rule: CashRule, current_user: User = Depends(require_admin),
                   db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Change the cash rules (administrators only; recorded in the audit log)."""
    return cash_limit.save_rule(db, rule.model_dump(), current_user)
