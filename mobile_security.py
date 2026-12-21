import platform
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from server import BLOCKED_NAMES, DATA_ROOT, check_user_quota_available, get_user_sandbox_dir, load_config, log_audit, require_auth

router = APIRouter(prefix="/api/mobile", dependencies=[Depends(require_auth)])

MOBILE_UA_TOKENS = ("iphone", "ipad", "ipod", "android", "mobile", "okhttp", "shortcuts")

# Dangerous binary/script headers that should never disguise themselves as media/documents from mobile
DANGEROUS_PREFIXES = (
    b"MZ",            # Windows PE / EXE / DLL
    b"\x7fELF",       # Linux ELF binary
    b"\xca\xfe\xba\xbe",  # Mach-O / Java class
    b"\xcf\xfa\xed\xfe",  # macOS Mach-O 64-bit
    b"#!/",           # Unix shell / script shebang
)


def is_mobile_request(request: Request) -> bool:
    ua = (request.headers.get("user-agent") or "").lower()
    if request.headers.get("x-dolphin-mobile", "") == "1":
        return True
    return any(tok in ua for tok in MOBILE_UA_TOKENS)


def scan_file_for_malware(file_path: Path, original_name: str = "") -> tuple[bool, str]:
    """
    Scan a staged file before allowing it into user storage.
    1) Built-in magic-byte / polyglot executable guard (always active, zero external deps).
    2) Host ClamAV (clamdscan / clamscan) on Linux/macOS or Windows Defender (MpCmdRun.exe) on Windows.
    Returns (is_clean, reason).
    """
    try:
        with file_path.open("rb") as f:
            head = f.read(512)
    except OSError as exc:
        return False, f"Unreadable file during scan: {exc}"

    for sig in DANGEROUS_PREFIXES:
        if head.startswith(sig):
            return False, f"Blocked executable/script header in '{original_name or file_path.name}'"

    # Check if an HTML/JS payload is disguised inside an image/video extension
    ext = Path(original_name or file_path.name).suffix.lower()
    if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".mp4", ".mov", ".m4a", ".mp3"}:
        low_head = head.lstrip().lower()
        if low_head.startswith((b"<!doctype html", b"<html", b"<script")):
            return False, f"Blocked disguised HTML/script polyglot in '{original_name or file_path.name}'"

    system = platform.system().lower()
    if system == "windows":
        mpcmd = Path(r"C:\Program Files\Windows Defender\MpCmdRun.exe")
        if mpcmd.exists():
            proc = subprocess.run(
                [str(mpcmd), "-Scan", "-ScanType", "3", "-File", str(file_path)],
                capture_output=True,
                text=True,
                timeout=45,
            )
            if proc.returncode == 2:
                return False, "Windows Defender detected malware"
    else:
        scanner = shutil.which("clamdscan") or shutil.which("clamscan")
        if scanner:
            cmd = [scanner, "--no-summary", str(file_path)]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            if proc.returncode == 1:
                detail = (proc.stdout or proc.stderr or "Malware detected").strip()
                return False, f"ClamAV threat detected: {detail}"

    return True, "Clean"


def quarantine_and_reject(staged_path: Path, username: str, filename: str, reason: str, client_ip: str) -> None:
    q_dir = DATA_ROOT / "data" / "quarantine"
    q_dir.mkdir(parents=True, exist_ok=True)
    ts = int(time.time())
    safe_name = Path(filename).name.replace(" ", "_")
    q_target = q_dir / f"{ts}_{username}_{safe_name}.quarantined"
    try:
        shutil.move(str(staged_path), str(q_target))
    except OSError:
        staged_path.unlink(missing_ok=True)
    log_audit("MALWARE_QUARANTINED", client_ip, f"user={username} file={safe_name} reason={reason}")
    raise HTTPException(status_code=422, detail=f"Security Scan Blocked File: {reason}")


@router.post("/sync-camera")
async def sync_mobile_camera_roll(
    request: Request,
    files: list[UploadFile] = File(...),
    session: dict = Depends(require_auth),
):
    """
    One-tap Camera Roll / Mobile ingestion endpoint.
    Always stores files inside the user's isolated <sandbox>/Mobile_Uploads/ folder
    and runs mandatory AV + magic-byte scanning before committing each file.
    """
    cfg = load_config()
    username = session["username"]
    sandbox = get_user_sandbox_dir(cfg, username)
    if not sandbox:
        shares = cfg.get("shares", [])
        if not shares:
            raise HTTPException(status_code=404, detail="User private sandbox not found")
        sandbox = Path(shares[0]["path"]).expanduser().resolve() / ".dolphin_users" / username
        sandbox.mkdir(parents=True, exist_ok=True)
        cfg.setdefault("user_sandboxes", {})[username] = str(sandbox)
        from server import save_config
        save_config(cfg)
        
    mobile_dir = sandbox / "Mobile_Uploads"
    mobile_dir.mkdir(parents=True, exist_ok=True)

    stage_dir = DATA_ROOT / "data" / "mobile_stage"
    stage_dir.mkdir(parents=True, exist_ok=True)

    client_ip = request.client.host if request.client else "-"
    saved = []
    
    check_user_quota_available(cfg, username, 0)

    for up in files:
        if not up.filename:
            continue
        clean_name = Path(up.filename).name
        if not clean_name or clean_name.startswith(".") or clean_name.lower() in BLOCKED_NAMES:
            continue

        tmp = tempfile.NamedTemporaryFile(dir=str(stage_dir), delete=False, suffix=Path(clean_name).suffix)
        tmp_path = Path(tmp.name)
        tmp.close()

        try:
            with tmp_path.open("wb") as out_f:
                while chunk := await up.read(1024 * 1024):
                    out_f.write(chunk)

            is_clean, reason = scan_file_for_malware(tmp_path, clean_name)
            if not is_clean:
                quarantine_and_reject(tmp_path, username, clean_name, reason, client_ip)

            dest = mobile_dir / clean_name
            shutil.move(str(tmp_path), str(dest))
            saved.append(clean_name)
        finally:
            tmp_path.unlink(missing_ok=True)

    log_audit("MOBILE_CAMERA_SYNC", client_ip, f"user={username} scanned_and_saved={len(saved)}")
    return {
        "status": "ok",
        "folder": "My Private Files/Mobile_Uploads",
        "uploaded": len(saved),
        "files": saved,
    }
