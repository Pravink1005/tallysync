"""Choose which Tally Prime instance TallyFlow talks to."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.app.deps import get_current_active_user
from backend.app.models import User
from backend.app.services.tally_gateway import clear_read_cache
from src import tally_connection
from src.audit_service import log_activity

router = APIRouter(prefix="/api/tally", tags=["Tally Connection"])


class TallyInstance(BaseModel):
    port: int
    pid: Optional[int] = None
    exe: str = ""
    companies: List[str] = []


class BlockedTally(BaseModel):
    pid: int
    exe: str = ""


class TallyConnectionStatus(BaseModel):
    host: str
    port: int
    online: bool
    user_chosen: bool
    needs_choice: bool
    instances: List[TallyInstance]
    blocked: List[BlockedTally]


class TallyConnectionUpdate(BaseModel):
    host: str = Field("127.0.0.1", min_length=1, max_length=255)
    port: int = Field(..., ge=1, le=65535)


def _status() -> TallyConnectionStatus:
    result = tally_connection.auto_select(tally_connection.discover_local_instances())
    online = tally_connection._port_open(result["host"], result["port"], timeout=1.0)
    return TallyConnectionStatus(online=online, **result)


@router.get("/connection", response_model=TallyConnectionStatus)
def get_connection(current_user: User = Depends(get_current_active_user)) -> TallyConnectionStatus:
    """Current Tally connection plus every Tally Prime found running on this PC.

    If exactly one Tally is running it is selected automatically. With 2+
    running and no remembered choice among them, needs_choice is true and the
    UI asks the user to pick one.
    """
    return _status()


@router.put("/connection", response_model=TallyConnectionStatus)
def set_connection(
    req: TallyConnectionUpdate,
    current_user: User = Depends(get_current_active_user),
) -> TallyConnectionStatus:
    """Switch to another Tally Prime (remembered for next time)."""
    host = req.host.strip()
    if not tally_connection._port_open(host, req.port, timeout=2.0):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No Tally Prime is answering on {host}:{req.port}. Start that Tally (with its XML server enabled) and try again.",
        )
    old_host, old_port = tally_connection.get_active()
    local = host in ("127.0.0.1", "localhost", "::1")
    exe = tally_connection.exe_for_port(req.port) if local else ""
    tally_connection.set_active(host, req.port, user_chosen=True, exe=exe)
    clear_read_cache()
    try:
        log_activity(
            username=current_user.username,
            role=current_user.role,
            action="TALLY_CONNECTION_SWITCHED",
            company="-",
            target_ref=f"{host}:{req.port}",
            old_values={"host": old_host, "port": old_port},
            new_values={"host": host, "port": req.port},
            diff_summary=f"Switched Tally Prime from {old_host}:{old_port} to {host}:{req.port}",
            status="SUCCESS",
        )
    except Exception:
        pass  # never block the switch on audit logging
    return _status()


class LaunchResult(BaseModel):
    started: bool
    online: bool
    message: str


@router.post("/launch", response_model=LaunchResult)
def launch_tally(current_user: User = Depends(get_current_active_user)) -> LaunchResult:
    """Start Tally Prime on this PC. Only when it is safe: the install that served the chosen Tally before
    (or the only one installed), and no Tally open at all (see tally_connection.tally_to_launch).
    Returns at once; the screen watches the Tally status until it answers."""
    import threading

    from src import tally_service

    if tally_service.check_tally_online(None, None):
        return LaunchResult(started=False, online=True, message="Tally Prime is already running.")
    exe, reason = tally_connection.tally_to_launch()
    if exe is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason or "TallyFlow could not start Tally Prime. Please open it yourself.")
    threading.Thread(target=tally_service.ensure_tally_running, kwargs={"timeout": 90}, daemon=True, name="launch-tally").start()
    try:
        log_activity(username=current_user.username, role=current_user.role, action="TALLY_LAUNCHED", company="-", target_ref=str(exe),
                     diff_summary=f"Started Tally Prime ({exe})", status="SUCCESS")
    except Exception:
        pass  # never block the start on audit logging
    return LaunchResult(started=True, online=False, message="Starting Tally Prime. Open your company in Tally when it is ready.")
