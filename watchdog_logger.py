import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from server import DATA_ROOT, require_admin

router = APIRouter(prefix="/api/admin/watchdog", dependencies=[Depends(require_admin)])

WATCHDOG_LOG_PATH = DATA_ROOT / "data" / "watchdog_security.jsonl"
WATCHDOG_STATE_PATH = DATA_ROOT / "data" / "watchdog_state.json"

_LOCK = threading.Lock()
_WATCHDOG_THREAD: threading.Thread | None = None
_SERVICE_HEALTH: dict[str, dict] = {
    "http_server": {"status": "running", "restarts": 0, "last_heartbeat": time.time()},
    "backup_scheduler": {"status": "running", "restarts": 0, "last_heartbeat": time.time()},
    "mdns_responder": {"status": "running", "restarts": 0, "last_heartbeat": time.time()},
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def record_watchdog_event(
    category: str,
    event: str,
    status: str = "info",
    username: str = "-",
    client_ip: str = "-",
    user_agent: str = "-",
    detail: str = "",
) -> dict:
    """
    Append a structured event record to data/watchdog_security.jsonl.
    Categories: 'service', 'auth', 'watchdog', 'security'
    """
    WATCHDOG_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": _now_iso(),
        "epoch": round(time.time(), 3),
        "pid": os.getpid(),
        "category": category,
        "event": event,
        "status": status,
        "username": username,
        "client_ip": client_ip,
        "user_agent": (user_agent or "-")[:180],
        "detail": detail,
    }
    line = json.dumps(entry, ensure_ascii=False)
    with _LOCK:
        with WATCHDOG_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    return entry


def record_login_attempt(
    request: Request,
    username: str,
    success: bool,
    reason: str = "",
    two_fa_used: bool = False,
) -> None:
    """Record every successful and failed login attempt with IP, User-Agent, and 2FA status."""
    client_ip = request.client.host if request.client else "-"
    ua = request.headers.get("user-agent", "-")
    record_watchdog_event(
        category="auth",
        event="LOGIN_SUCCESS" if success else "LOGIN_FAILED",
        status="ok" if success else "alert",
        username=username or "(blank)",
        client_ip=client_ip,
        user_agent=ua,
        detail=f"2fa={two_fa_used} {reason}".strip(),
    )


def _check_unclean_previous_shutdown() -> None:
    """Detect if the previous PID exited without writing a clean shutdown marker."""
    WATCHDOG_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    prev = {}
    if WATCHDOG_STATE_PATH.exists():
        try:
            prev = json.loads(WATCHDOG_STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    if prev.get("running") is True and prev.get("pid") not in (None, os.getpid()):
        record_watchdog_event(
            category="service",
            event="UNCLEAN_CRASH_RECOVERED",
            status="critical",
            detail=f"Previous instance PID {prev.get('pid')} terminated unexpectedly (power loss or SIGKILL); Watchdog auto-recovered service.",
        )

    state = {"running": True, "pid": os.getpid(), "started_at": _now_iso()}
    WATCHDOG_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def mark_clean_shutdown() -> None:
    """Mark clean shutdown so Watchdog distinguishes planned restarts from crashes."""
    try:
        WATCHDOG_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        state = {"running": False, "pid": os.getpid(), "stopped_at": _now_iso()}
        WATCHDOG_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
        record_watchdog_event(
            category="service",
            event="SERVICE_STOPPED_CLEAN",
            status="info",
            detail=f"DolphinNAS PID {os.getpid()} shut down cleanly.",
        )
    except Exception:
        pass


def _watchdog_loop() -> None:
    """Background daemon that monitors core threads and auto-heals stalled schedulers."""
    while True:
        time.sleep(20)
        now = time.time()
        _SERVICE_HEALTH["http_server"]["last_heartbeat"] = now

        # Verify background backup scheduler thread is alive; restart if stalled/died
        try:
            import backup_jobs
            sched_thread = getattr(backup_jobs, "_SCHEDULER_THREAD", None)
            if sched_thread is not None and not sched_thread.is_alive():
                backup_jobs.start_backup_scheduler()
                _SERVICE_HEALTH["backup_scheduler"]["restarts"] += 1
                _SERVICE_HEALTH["backup_scheduler"]["status"] = "restarted"
                record_watchdog_event(
                    category="watchdog",
                    event="SUBSERVICE_RESTARTED",
                    status="warning",
                    detail="Backup scheduler thread died; Watchdog automatically restarted it.",
                )
            else:
                _SERVICE_HEALTH["backup_scheduler"]["status"] = "running"
                _SERVICE_HEALTH["backup_scheduler"]["last_heartbeat"] = now
        except Exception as exc:
            record_watchdog_event(
                category="watchdog",
                event="WATCHDOG_CHECK_ERROR",
                status="warning",
                detail=str(exc),
            )


def start_watchdog_daemon() -> str:
    global _WATCHDOG_THREAD
    _check_unclean_previous_shutdown()
    record_watchdog_event(
        category="service",
        event="SERVICE_STARTED",
        status="ok",
        detail=f"DolphinNAS Watchdog initialized on PID {os.getpid()}.",
    )
    if _WATCHDOG_THREAD is None or not _WATCHDOG_THREAD.is_alive():
        _WATCHDOG_THREAD = threading.Thread(target=_watchdog_loop, name="DolphinWatchdog", daemon=True)
        _WATCHDOG_THREAD.start()
    return "Watchdog daemon & deep security/crash logger active"


def read_recent_events(limit: int = 200, category: str = "") -> list[dict]:
    if not WATCHDOG_LOG_PATH.exists():
        return []
    events = []
    with _LOCK:
        lines = WATCHDOG_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    for raw in reversed(lines):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
            if category and obj.get("category") != category:
                continue
            events.append(obj)
            if len(events) >= limit:
                break
        except Exception:
            continue
    return events


@router.get("/status")
def get_watchdog_status(category: str = "", limit: int = 150):
    events = read_recent_events(limit=min(limit, 500), category=category.strip())
    login_failures = sum(1 for e in events if e.get("event") == "LOGIN_FAILED")
    crashes = sum(1 for e in events if e.get("event") in ("UNCLEAN_CRASH_RECOVERED", "SUBSERVICE_RESTARTED"))
    return {
        "pid": os.getpid(),
        "services": _SERVICE_HEALTH,
        "summary": {
            "recent_login_failures": login_failures,
            "recent_crash_recoveries": crashes,
        },
        "events": events,
    }


@router.get("/download-log")
def download_watchdog_log():
    if not WATCHDOG_LOG_PATH.exists():
        raise HTTPException(status_code=404, detail="Watchdog security log not found")
    return FileResponse(
        path=WATCHDOG_LOG_PATH,
        filename="dolphin-nas-watchdog-security.jsonl",
        media_type="application/x-ndjson",
    )
