import shutil
import threading
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from server import BLOCKED_NAMES, load_config, log_audit, require_auth, safe_resolve_path, save_config

router = APIRouter(prefix="/api/backups", dependencies=[Depends(require_auth)])


class BackupJobCreate(BaseModel):
    name: str
    src_share: str
    src_path: str = ""
    dest_share: str
    dest_path: str = ""
    interval_hours: int = 24


def run_single_backup_job(job: dict) -> dict:
    """Mirror files from src_share/src_path into dest_share/dest_path (skipping unchanged files)."""
    cfg = load_config()
    share_map = {s["id"]: s["path"] for s in cfg.get("shares", [])}
    if job["src_share"] not in share_map or job["dest_share"] not in share_map:
        raise ValueError("Source or destination share no longer exists")

    src_root = safe_resolve_path(share_map[job["src_share"]], job.get("src_path", ""))
    dest_root = safe_resolve_path(share_map[job["dest_share"]], job.get("dest_path", ""))
    if not src_root.is_dir():
        raise ValueError("Source directory not found")

    dest_root.mkdir(parents=True, exist_ok=True)
    copied = 0
    for item in src_root.rglob("*"):
        if any(p.lower() in BLOCKED_NAMES or p in (".dolphin_trash", ".dolphin_versions") for p in item.parts):
            continue
        rel = item.relative_to(src_root)
        target = dest_root / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            if not target.exists() or int(item.stat().st_mtime) > int(target.stat().st_mtime):
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
                copied += 1

    log_audit("BACKUP_RUN", "scheduler", f"Job='{job['name']}' copied={copied}")
    return {"copied": copied, "ran_at": time.time()}


def _scheduler_loop() -> None:
    while True:
        time.sleep(60)
        try:
            cfg = load_config()
            jobs = cfg.get("backup_jobs", [])
            changed = False
            now = time.time()
            for job in jobs:
                interval_sec = max(1, int(job.get("interval_hours", 24))) * 3600
                last_run = float(job.get("last_run", 0))
                if now - last_run >= interval_sec:
                    res = run_single_backup_job(job)
                    job["last_run"] = res["ran_at"]
                    job["last_copied"] = res["copied"]
                    changed = True
            if changed:
                save_config(cfg)
        except Exception:
            continue


def start_backup_scheduler() -> None:
    t = threading.Thread(target=_scheduler_loop, daemon=True, name="dolphin-backup-scheduler")
    t.start()


@router.get("")
def list_backup_jobs():
    cfg = load_config()
    return {"jobs": cfg.get("backup_jobs", [])}


@router.post("")
def create_backup_job(payload: BackupJobCreate):
    cfg = load_config()
    jobs = cfg.setdefault("backup_jobs", [])
    job = {
        "id": uuid.uuid4().hex[:10],
        "name": payload.name.strip() or "Backup Job",
        "src_share": payload.src_share,
        "src_path": payload.src_path.strip("/\\"),
        "dest_share": payload.dest_share,
        "dest_path": payload.dest_path.strip("/\\"),
        "interval_hours": max(1, min(payload.interval_hours, 720)),
        "last_run": 0,
        "last_copied": 0,
    }
    jobs.append(job)
    save_config(cfg)
    return {"job": job}


@router.post("/{job_id}/run")
def trigger_backup_job(job_id: str):
    cfg = load_config()
    for job in cfg.get("backup_jobs", []):
        if job["id"] == job_id:
            try:
                res = run_single_backup_job(job)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            job["last_run"] = res["ran_at"]
            job["last_copied"] = res["copied"]
            save_config(cfg)
            return {"status": "ok", **res}
    raise HTTPException(status_code=404, detail="Backup job not found")


@router.delete("/{job_id}")
def delete_backup_job(job_id: str):
    cfg = load_config()
    cfg["backup_jobs"] = [j for j in cfg.get("backup_jobs", []) if j["id"] != job_id]
    save_config(cfg)
    return {"status": "deleted"}
