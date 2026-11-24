"""Dashboard (needs the Reports permission)."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Dict, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import require_permission, verify_company_scope
from backend.app.models import User
from backend.app.services import cash_limit, credit_terms, dashboard, tally_gateway

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

CACHE_SECONDS = 60.0
_cache: Dict[Tuple[str, str, int], Tuple[float, Dict[str, Any]]] = {}
_lock = threading.Lock()


def clear_cache() -> None:
    with _lock:
        _cache.clear()


@router.get("")
def get_dashboard(
    company: str = Query(...),
    refresh: bool = Query(False, description="Read Tally again instead of the copy from the last minute"),
    current_user: User = Depends(require_permission("reports")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Total unpaid, due this week, overdue, cash paid this month, top suppliers, bills due next."""
    verify_company_scope(company, current_user)
    key = (company, tally_gateway._tally_host(), tally_gateway._tally_port())
    with _lock:
        hit = _cache.get(key)
    if hit and not refresh and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]

    tally_gateway.ensure_tally_online()
    if company not in tally_gateway.fetch_open_companies():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Company '{company}' is not open in Tally Prime. Open it in Tally and try again.")
    vendors = list(tally_gateway.fetch_masters(company).get("vendors") or [])
    try:
        per_vendor = tally_gateway.fetch_supplier_transactions(company, vendors) if vendors else {}
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ConnectionError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Tally Prime is offline. Open Tally Prime and try again.")
    data = dashboard.compute(company, per_vendor, credit_terms.get_terms(db, company),
                             cash_limit.cash_names(company), float(cash_limit.get_rule(db)["day_limit"]))
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    with _lock:
        _cache[key] = (time.time(), data)
    return data
