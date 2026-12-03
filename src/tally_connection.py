"""Which Tally Prime TallyFlow talks to, and discovery of running instances.

Several Tally Prime instances can run on one PC, each with its XML server on
its own port (9000, 9001, ...). The active connection is remembered in
<data dir>/.state/tally_connection.json and used by every Tally call that
does not pass an explicit host/port.
"""

from __future__ import annotations

import json
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from src.app_paths import get_state_dir

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9000
LOCAL = "localhost"   # reaches a local Tally on IPv4 (127.0.0.1) and on IPv6 (::1)
# Ports probed when process inspection is unavailable.
FALLBACK_SCAN_PORTS = list(range(9000, 9011)) + [9080, 9999]

_lock = threading.Lock()
_state: dict = {"host": DEFAULT_HOST, "port": DEFAULT_PORT, "user_chosen": False, "exe": ""}
_loaded = False


def _config_file() -> Path:
    return get_state_dir() / "tally_connection.json"


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    import os
    env_host, env_port = os.environ.get("TALLY_HOST"), os.environ.get("TALLY_PORT")
    if env_host:
        _state["host"] = env_host.strip()
    if env_port and env_port.isdigit():
        _state["port"] = int(env_port)
    try:
        data = json.loads(_config_file().read_text(encoding="utf-8"))
        host = str(data.get("host") or DEFAULT_HOST).strip()
        port = int(data.get("port") or DEFAULT_PORT)
        if host and 1 <= port <= 65535:
            _state.update(host=host, port=port, user_chosen=bool(data.get("user_chosen")),
                          exe=str(data.get("exe") or ""))
    except (OSError, ValueError, TypeError):
        pass


def get_active() -> tuple[str, int]:
    """(host, port) of the Tally Prime currently in use.

    The local default 127.0.0.1 is used as "localhost": Tally Prime sometimes listens only on IPv6 (::1), and then
    127.0.0.1 is refused although Tally is running. "localhost" tries both (a refused one is skipped at once)."""
    with _lock:
        _load()
        host = _state["host"]
        return (LOCAL if host == DEFAULT_HOST else host), _state["port"]


def is_user_chosen() -> bool:
    with _lock:
        _load()
        return bool(_state["user_chosen"])


def set_active(host: str, port: int, user_chosen: bool = True, exe: Optional[str] = None) -> None:
    """Switch to another Tally Prime and remember it.

    `exe` is the tally.exe that serves this port, so that exact install (not
    just the first one found) is started if this Tally is closed later.
    """
    host = (host or DEFAULT_HOST).strip()
    port = int(port)
    if not 1 <= port <= 65535:
        raise ValueError(f"Invalid port: {port}")
    with _lock:
        _load()
        same = (_state["host"], _state["port"]) == (host, port)
        if exe is None:
            exe = _state.get("exe", "") if same else ""
        _state.update(host=host, port=port, user_chosen=user_chosen, exe=exe or "")
        _save_locked()


def _save_locked() -> None:
    try:
        _config_file().write_text(json.dumps(_state, indent=2), encoding="utf-8")
    except OSError:
        pass


def remembered_exe() -> str:
    """tally.exe of the chosen Tally ("" if not known)."""
    with _lock:
        _load()
        return _state.get("exe", "") or ""


def exe_for_port(port: int) -> str:
    """tally.exe of the running Tally listening on `port` ("" if unknown)."""
    for proc in _tally_processes() or []:
        if port in proc["ports"]:
            return proc["exe"]
    return ""


def _is_local(host: str) -> bool:
    return host in ("127.0.0.1", "localhost", "::1")


def canonical(host: str) -> str:
    """One name for this PC's Tally: 127.0.0.1 / localhost / ::1 are the same Tally (reached as "localhost")."""
    h = (host or "").strip()
    return LOCAL if (not h or _is_local(h)) else h


def same_tally(host_a: str, port_a: int, host_b: str, port_b: int) -> bool:
    return canonical(host_a) == canonical(host_b) and int(port_a or 0) == int(port_b or 0)


def tally_to_launch() -> tuple[Optional[Path], str]:
    """Which tally.exe TallyFlow may start when the chosen Tally is offline.

    Returns (exe, "") or (None, reason). TallyFlow never guesses: it starts
    only the install that served the chosen Tally before, or the only one
    installed. It starts nothing when the chosen Tally is on another PC, when
    some Tally is already open (starting a second copy could clash on ports),
    or when several installs exist and it is not known which one to use.
    """
    from src.tally_sync import find_tally_installs  # local import: avoids a cycle

    host, port = get_active()
    if not _is_local(host):
        return None, f"The chosen Tally Prime is on another computer ({host}). Start it there."
    procs = _tally_processes()
    if procs:
        return None, ("Another Tally Prime is already open but not answering on port "
                      f"{port}. Choose that Tally in Settings, or close it and open the right one.")
    exe = remembered_exe()
    if exe and Path(exe).is_file():
        return Path(exe), ""
    installs = find_tally_installs()
    if len(installs) == 1:
        return installs[0], ""
    if not installs:
        return None, "Tally Prime was not found on this PC. Please open Tally Prime."
    return None, (f"{len(installs)} Tally Prime installations were found, so TallyFlow will not guess. "
                  "Please open the right Tally Prime yourself.")


def resolve(host: Optional[str], port: Optional[int]) -> tuple[str, int]:
    """Fill in missing host/port from the active connection."""
    if host is None or port is None:
        a_host, a_port = get_active()
        return host or a_host, port or a_port
    return host, port


def _port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _tally_processes() -> Optional[list[dict]]:
    """Running tally.exe processes with their listening TCP ports.

    Returns None if processes/sockets cannot be inspected.
    """
    try:
        import psutil
    except ImportError:
        return None
    try:
        procs = {}
        for p in psutil.process_iter(["pid", "name", "exe"]):
            if (p.info.get("name") or "").lower() == "tally.exe":
                procs[p.info["pid"]] = {"pid": p.info["pid"], "exe": p.info.get("exe") or "", "ports": []}
        if not procs:
            return []
        for c in psutil.net_connections(kind="tcp"):
            if c.pid in procs and c.status == psutil.CONN_LISTEN and c.laddr:
                if c.laddr.port not in procs[c.pid]["ports"]:
                    procs[c.pid]["ports"].append(c.laddr.port)
        return list(procs.values())
    except Exception:
        return None


def discover_local_instances() -> dict:
    """Find Tally Prime instances running on this PC.

    Returns {"instances": [{port, pid, exe, companies}],
             "blocked": [{pid, exe}]}   # running, but no XML port (e.g. port clash)
    """
    from src.tally_service import get_open_companies  # local import: avoids a cycle

    procs = _tally_processes()
    candidates: list[tuple[int, Optional[dict]]] = []
    blocked: list[dict] = []
    if procs is None:
        candidates = [(p, None) for p in FALLBACK_SCAN_PORTS]
    else:
        for proc in procs:
            if not proc["ports"]:
                blocked.append({"pid": proc["pid"], "exe": proc["exe"]})
            for port in sorted(proc["ports"]):
                candidates.append((port, proc))

    def probe(item):
        port, proc = item
        if not _port_open(LOCAL, port):
            return None
        try:
            companies = get_open_companies(host=LOCAL, port=port)
        except Exception:
            companies = []
        if proc is None and not companies:
            return None  # blind scan: only count ports that answer like Tally
        return {"port": port, "pid": proc["pid"] if proc else None,
                "exe": proc["exe"] if proc else "", "companies": companies}

    with ThreadPoolExecutor(max_workers=8) as pool:
        found = [r for r in pool.map(probe, candidates) if r]

    # A Tally whose only listening ports did not answer XML is not usable either.
    used_pids = {f["pid"] for f in found if f["pid"]}
    for port, proc in candidates:
        if proc and proc["pid"] not in used_pids and all(b["pid"] != proc["pid"] for b in blocked):
            blocked.append({"pid": proc["pid"], "exe": proc["exe"]})

    found.sort(key=lambda f: f["port"])
    return {"instances": found, "blocked": blocked}


def auto_select(discovery: dict) -> dict:
    """Apply the 'ask, then remember' rule to a discovery result.

    * exactly one local Tally running -> use it (no question)
    * 2+ running and the remembered choice is one of them -> keep it
    * 2+ running otherwise -> needs_choice = True (the UI asks)
    A remembered remote host (another PC) is never overridden.
    """
    host, port = get_active()
    ports = [i["port"] for i in discovery["instances"]]
    remote = host not in ("127.0.0.1", "localhost")
    needs_choice = False
    if not remote:
        if len(ports) == 1 and port != ports[0]:
            set_active(DEFAULT_HOST, ports[0], user_chosen=False,
                       exe=discovery["instances"][0].get("exe") or "")
        elif len(ports) >= 2 and not (is_user_chosen() and port in ports):
            needs_choice = True
    host, port = get_active()
    # Learn which install serves the active port, for restarting it later.
    for inst in discovery["instances"]:
        if not remote and inst["port"] == port and inst.get("exe") and inst["exe"] != remembered_exe():
            set_active(host, port, user_chosen=is_user_chosen(), exe=inst["exe"])
    return {"host": host, "port": port, "user_chosen": is_user_chosen(),
            "needs_choice": needs_choice, **discovery}
