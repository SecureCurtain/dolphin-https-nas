import fnmatch
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from server import BLOCKED_NAMES, load_config, log_audit, require_auth, safe_resolve_path, save_config

router = APIRouter(prefix="/api/backups", dependencies=[Depends(require_auth)])

VALID_MODES = {"additive", "mirror", "twoway", "rclone_offsite"}

class BackupJobCreate(BaseModel):
    name: str
    src_share: str
    src_path: str = ""
    dest_share: str = ""
    dest_path: str = ""
    offsite_remote: str = ""  # e.g. "b2crypt:my-nas-bucket/backups" or "sftp-remote:/backups"
    interval_hours: int = 24
    sync_mode: str = "additive"  # "additive" | "mirror" | "twoway" | "rclone_offsite"
    exclude_patterns: str = ""

def _is_excluded(rel: Path, patterns: list[str]) -> bool:
    for part in rel.parts:
        if part.lower() in BLOCKED_NAMES or part in (".dolphin_trash", ".dolphin_versions"):
            return True
        for pat in patterns:
            if fnmatch.fnmatch(part, pat) or fnmatch.fnmatch(rel.as_posix(), pat):
                return True
    return False


def _sync_one_way(src_root: Path, dest_root: Path, patterns: list[str]) -> int:
    copied = 0
    for item in src_root.rglob("*"):
        rel = item.relative_to(src_root)
        if _is_excluded(rel, patterns):
            continue
        target = dest_root / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            if not target.exists() or int(item.stat().st_mtime) > int(target.stat().st_mtime):
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
                copied += 1
    return copied


def run_single_backup_job(job: dict) -> dict:
    """Run backup/sync job in 'additive', 'mirror', 'twoway', or 'rclone_offsite' mode."""
    cfg = load_config()
    share_map = {s["id"]: s["path"] for s in cfg.get("shares", [])}
    if job["src_share"] not in share_map:
        raise ValueError("Source share no longer exists")

    src_root = safe_resolve_path(share_map[job["src_share"]], job.get("src_path", ""))
    if not src_root.is_dir():
        raise ValueError("Source directory not found")

    mode = job.get("sync_mode", "additive")
    if mode not in VALID_MODES:
        mode = "additive"

    raw_excl = job.get("exclude_patterns", "")
    patterns = [p.strip() for p in raw_excl.split(",") if p.strip()]

    if mode == "rclone_offsite":
        remote_target = (job.get("offsite_remote") or "").strip()
        if not remote_target or ":" not in remote_target:
            raise ValueError("Invalid off-site Rclone target (expected format: remote:bucket/folder)")
        if not shutil.which("rclone"):
            raise ValueError("rclone is not installed on the NAS host (install rclone and configure an encrypted remote)")
        cmd = ["rclone", "copy", str(src_root), remote_target, "--transfers", "4", "--stats-one-line"]
        for pat in patterns:
            cmd.extend(["--exclude", pat])
        for blocked in (".dolphin_trash/**", ".dolphin_versions/**"):
            cmd.extend(["--exclude", blocked])
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "rclone error").strip().splitlines()[-1]
            raise ValueError(f"Off-site Rclone sync failed: {err_msg}")
        log_audit("BACKUP_RUN", "scheduler", f"Job='{job['name']}' mode=rclone_offsite target={remote_target}")
        return {"copied": 1, "deleted": 0, "mode": mode, "ran_at": time.time(), "status": "ok"}

    if job["dest_share"] not in share_map:
        raise ValueError("Destination share no longer exists")
    dest_root = safe_resolve_path(share_map[job["dest_share"]], job.get("dest_path", ""))
    dest_root.mkdir(parents=True, exist_ok=True)
    copied = _sync_one_way(src_root, dest_root, patterns)
    deleted = 0

    if mode == "mirror":
        # Exact One-Way Mirror: remove destination files/folders not present in source
        dest_items = sorted(dest_root.rglob("*"), key=lambda p: len(p.parts), reverse=True)
        for d_item in dest_items:
            rel = d_item.relative_to(dest_root)
            if _is_excluded(rel, patterns):
                continue
            src_equiv = src_root / rel
            if not src_equiv.exists():
                try:
                    if d_item.is_dir():
                        shutil.rmtree(d_item)
                    else:
                        d_item.unlink()
                    deleted += 1
                except OSError:
                    continue

    elif mode == "twoway":
        # Two-Way Bi-Directional Sync: copy newer/missing destination files back to source
        copied += _sync_one_way(dest_root, src_root, patterns)

    log_audit(
        "BACKUP_RUN",
        "scheduler",
        f"Job='{job['name']}' mode={mode} copied={copied} deleted={deleted}",
    )
    return {"copied": copied, "deleted": deleted, "mode": mode, "ran_at": time.time(), "status": "ok"}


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
                    try:
                        res = run_single_backup_job(job)
                        job["last_run"] = res["ran_at"]
                        job["last_copied"] = res["copied"]
                        job["last_deleted"] = res.get("deleted", 0)
                        job["last_status"] = f"OK ({res['copied']} copied, {res.get('deleted', 0)} deleted)"
                    except Exception as exc:
                        job["last_run"] = now
                        job["last_status"] = f"ERROR: {exc}"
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
    mode = payload.sync_mode if payload.sync_mode in VALID_MODES else "additive"
    job = {
        "id": uuid.uuid4().hex[:10],
        "name": payload.name.strip() or "Backup Job",
        "src_share": payload.src_share,
        "src_path": payload.src_path.strip("/\\"),
        "dest_share": payload.dest_share,
        "dest_path": payload.dest_path.strip("/\\"),
        "interval_hours": max(1, min(payload.interval_hours, 720)),
        "sync_mode": mode,
        "exclude_patterns": payload.exclude_patterns.strip(),
        "last_run": 0,
        "last_copied": 0,
        "last_deleted": 0,
        "last_status": "Pending first run",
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
                job["last_status"] = f"ERROR: {e}"
                save_config(cfg)
                raise HTTPException(status_code=400, detail=str(e))
            job["last_run"] = res["ran_at"]
            job["last_copied"] = res["copied"]
            job["last_deleted"] = res.get("deleted", 0)
            job["last_status"] = f"OK ({res['copied']} copied, {res.get('deleted', 0)} deleted)"
            save_config(cfg)
            return {"status": "ok", **res}
    raise HTTPException(status_code=404, detail="Backup job not found")


@router.delete("/{job_id}")
def delete_backup_job(job_id: str):
    cfg = load_config()
    cfg["backup_jobs"] = [j for j in cfg.get("backup_jobs", []) if j["id"] != job_id]
    save_config(cfg)
    return {"status": "deleted"}
