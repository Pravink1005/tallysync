"""Health check endpoint."""

from __future__ import annotations

from fastapi import APIRouter
from backend.app.config import settings
from backend.app.schemas import HealthResponse
from backend.app.services.tally_gateway import is_tally_reachable

router = APIRouter(prefix="/api/health", tags=["System Health"])


@router.get("", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Public health check reporting backend and Tally Prime connectivity status."""
    online = is_tally_reachable()
    return HealthResponse(
        status="ok",
        tally_online=online,
        tally_host=settings.TALLY_HOST,
        tally_port=settings.TALLY_PORT,
        environment=settings.ENVIRONMENT,
    )
