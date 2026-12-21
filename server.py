import base64
import hmac
import json
import os
import platform
import secrets
import struct
import sys
sys.modules.setdefault("server", sys.modules[__name__])
import threading
import time
import webbrowser
from pathlib import Path
from typing import Dict, List
import io
import zipfile
from fastapi import File, UploadFile
from fastapi.responses import StreamingResponse
import datetime as dt
import shutil
import socket

import uvicorn

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from tls_setup import ensure_certs, get_local_dns_names, get_local_ips, install_trusted_cert


def get_resource_dir() -> Path:
    """Where bundled read-only assets (static/) live."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def get_data_dir() -> Path:
    """Writable per-user directory for certs/ and data/config.json."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    target = base / "DolphinNAS"
    target.mkdir(parents=True, exist_ok=True)
    return target


app = FastAPI()

APP_ROOT = get_resource_dir()
DATA_ROOT = get_data_dir()
(DATA_ROOT / "data").mkdir(exist_ok=True)
for stale_zip in (DATA_ROOT / "data").glob("tmp*.zip"):
    stale_zip.unlink(missing_ok=True)

cert_path, key_path = ensure_certs(str(DATA_ROOT / "certs"))
CONFIG_PATH = DATA_ROOT / "data" / "config.json"
ph = PasswordHasher()

BLOCKED_NAMES = {
    ".ssh", ".gnupg", ".pki", ".bashrc", ".zshrc",
    ".profile", ".config", "appdata", "certs", "data",
    ".dolphin_users", "desktop.ini", "thumbs.db", ".ds_store",
    "$recycle.bin", "system volume information",
}
from fastapi.responses import JSONResponse

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    client_ip = request.client.host if request.client else "-"
    log_audit("UNHANDLED_ERROR", client_ip, f"{request.method} {request.url.path} -> {type(exc).__name__}: {exc}")
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


SESSIONS: Dict[str, dict] = {}
FAILED_LOGINS: Dict[str, list] = {}
SESSION_TTL = 1800  # 30 minutes
SERVER_START_TIME = time.time()
AUDIT_LOG_PATH = DATA_ROOT / "data" / "audit.log"
SHARE_LINKS: Dict[str, dict] = {}
LINKS_PATH = DATA_ROOT / "data" / "share_links.json"


def load_links() -> Dict[str, dict]:
    if not LINKS_PATH.exists():
        return {}
    try:
        data = json.loads(LINKS_PATH.read_text(encoding="utf-8"))
        now = time.time()
        return {k: v for k, v in data.items() if v.get("expires_at", 0) > now}
    except Exception:
        return {}


def save_links(links: Dict[str, dict]) -> None:
    LINKS_PATH.write_text(json.dumps(links, indent=2), encoding="utf-8")


def log_audit(event: str, client_ip: str = "-", detail: str = "") -> None:
    """Append a timestamped security event to audit.log."""
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    line = f"[{ts}] [{client_ip}] {event}: {detail}\n"
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line)


class ShareItem(BaseModel):
    id: str
    name: str
    path: str

class SetupRequest(BaseModel):
    username: str
    password: str
    shares: list[dict]
    server_name: str = ""


class LoginRequest(BaseModel):
    username: str
    password: str
    totp_code: str = ""

@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def load_config() -> dict | None:
    if not CONFIG_PATH.exists():
        return None
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def validate_shares(shares: List[ShareItem]) -> list[dict]:
    if not shares:
        raise HTTPException(status_code=400, detail="At least one folder or drive is required")
    validated = []
    for s in shares:
        resolved = Path(s.path).expanduser().resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise HTTPException(status_code=400, detail=f"Directory does not exist: {s.path}")
        validated.append({"id": s.id.strip(), "name": s.name.strip(), "path": str(resolved)})
    return validated


def safe_resolve_path(share_root: str, rel_path: str = "") -> Path:
    base_root = Path(share_root).expanduser().resolve()
    clean_rel = rel_path.lstrip("/\\")
    target = (base_root / clean_rel).resolve()

    if not target.is_relative_to(base_root):
        raise HTTPException(status_code=403, detail="Path traversal blocked")

    if target == APP_ROOT or target.is_relative_to(APP_ROOT):
        raise HTTPException(status_code=403, detail="Access to NAS application files forbidden")

    if target == DATA_ROOT or target.is_relative_to(DATA_ROOT):
        raise HTTPException(status_code=403, detail="Access to NAS data files forbidden")

    for part in target.relative_to(base_root).parts:
        if part.lower() in BLOCKED_NAMES:
            raise HTTPException(status_code=403, detail="Access to sensitive item forbidden")

    return target


def require_auth(
    __Host_session: str | None = Cookie(default=None, alias="dolphin_session"),
    x_csrf_token: str | None = Header(default=None),
    request: Request = None,
):
    if not __Host_session or __Host_session not in SESSIONS:
        raise HTTPException(status_code=401, detail="Not authenticated")
    session = SESSIONS[__Host_session]
    cfg_ttl = load_config() or {}
    ttl_sec = max(5, int(cfg_ttl.get("session_ttl_minutes", 60) or 60)) * 60
    if time.time() - session["last_seen"] > ttl_sec:
        del SESSIONS[__Host_session]
        raise HTTPException(status_code=401, detail="Session expired")
    session["last_seen"] = time.time()

    if request and request.method not in ("GET", "HEAD"):
        if not x_csrf_token or not secrets.compare_digest(x_csrf_token, session["csrf"]):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return session


    if request and request.method not in ("GET", "HEAD"):
        if not x_csrf_token or not secrets.compare_digest(x_csrf_token, session["csrf"]):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return session


@app.get("/api/health")
def health():
    return {"status": "ok"}

def get_user_sandbox_dir(cfg: dict, username: str) -> Path | None:
    """Create and return the isolated home directory for a non-admin user."""
    user = next((u for u in cfg.get("users", []) if u.get("username") == username), None)
    if user and user.get("sandbox_root"):
        base_root = Path(user["sandbox_root"]).expanduser().resolve()
    else:
        shares = cfg.get("shares", [])
        if not shares:
            return None
        base_root = (Path(shares[0]["path"]).expanduser().resolve() / ".dolphin_users").resolve()

    safe_user = Path(username.strip()).name
    if not safe_user or safe_user in (".", ".."):
        return None
    sandbox = (base_root / safe_user).resolve()
    if not sandbox.is_relative_to(base_root):
        return None
    sandbox.mkdir(parents=True, exist_ok=True)
    return sandbox
def get_dir_size_bytes(folder: Path) -> int:
    total = 0
    if not folder.exists():
        return 0
    for item in folder.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total

def check_user_quota_available(cfg: dict, username: str, incoming_bytes: int = 0) -> None:
    """Raise HTTP 507 Insufficient Storage if the user's private sandbox exceeds their configured quota_gb."""
    user = next((u for u in cfg.get("users", []) if u.get("username") == username), None)
    quota_gb = float((user or {}).get("quota_gb", 0) or 0)
    if quota_gb <= 0:
        return
    sandbox = get_user_sandbox_dir(cfg, username)
    if not sandbox:
        return
    used_bytes = get_dir_size_bytes(sandbox)
    limit_bytes = int(quota_gb * (1024 ** 3))
    if used_bytes + max(0, incoming_bytes) > limit_bytes:
        used_gb = round(used_bytes / (1024 ** 3), 2)
        raise HTTPException(
            status_code=507,
            detail=f"Storage quota exceeded ({used_gb} GB used of {quota_gb:g} GB limit)",
        )

@app.get("/api/auth/status")
def auth_status(__Host_session: str | None = Cookie(default=None, alias="dolphin_session")):
    cfg = load_config()
    session = SESSIONS.get(__Host_session) if __Host_session else None
    logged_in = session is not None
    shares = []
    if cfg and logged_in:
        uname = session.get("username", "")
        if session.get("role", "admin") == "admin":
            if uname and get_user_sandbox_dir(cfg, uname):
                shares.append({"id": f"home_{uname}", "name": "My Private Files"})
            shares.extend({"id": s["id"], "name": s["name"]} for s in cfg["shares"])
        else:
            user = next((u for u in cfg.get("users", []) if u.get("username") == uname), None)
            perms = (user or {}).get("permissions", {})
            if user and user.get("sandbox", True):
                shares.append({"id": f"home_{uname}", "name": "My Private Files"})
            shares.extend(
                {"id": s["id"], "name": s["name"]}
                for s in cfg["shares"]
                if perms.get(s["id"], "none") != "none"
            )
    return {
        "setup_complete": cfg is not None,
        "authenticated": logged_in,
        "shares": shares,
        "default_storage_path": str((Path.home() / "DolphinNAS").resolve()),
        "server_name": (cfg or {}).get("server_name") or os.environ.get("DOLPHIN_NAS_NAME", ""),
    }

@app.post("/api/auth/setup")
def auth_setup(payload: SetupRequest):
    if CONFIG_PATH.exists():
        raise HTTPException(status_code=403, detail="Setup is already complete")
    if len(payload.username.strip()) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters")
    if len(payload.password) < 14:
        raise HTTPException(status_code=400, detail="Password must be at least 14 characters")

    validated_shares = validate_shares(payload.shares)
    cfg = {
        "username": payload.username.strip(),
        "password_hash": ph.hash(payload.password),
        "shares": validated_shares,
        "server_name": payload.server_name.strip() or os.environ.get("DOLPHIN_NAS_NAME", ""),

    }
    save_config(cfg)
    return {"status": "setup_complete"}

def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def verify_totp_code(secret_b32: str, code: str) -> bool:
    clean = code.strip().replace(" ", "")
    if not clean.isdigit() or len(clean) != 6:
        return False
    try:
        key = base64.b32decode(secret_b32.upper())
    except Exception:
        return False
    counter = int(time.time() // 30)
    for offset in (-1, 0, 1):
        msg = struct.pack(">Q", counter + offset)
        digest = hmac.new(key, msg, "sha1").digest()
        pos = digest[-1] & 0x0F
        binary = struct.unpack(">I", digest[pos:pos + 4])[0] & 0x7FFFFFFF
        if f"{binary % 1000000:06d}" == clean:
            return True
    return False


def find_user_record(cfg: dict, username: str) -> dict | None:
    uname = username.strip()
    if secrets.compare_digest(uname, cfg.get("username", "")):
        return {
            "username": cfg["username"],
            "password_hash": cfg["password_hash"],
            "role": "admin",
            "totp_secret": cfg.get("totp_secret", ""),
            "permissions": {},
        }
    for u in cfg.get("users", []):
        if secrets.compare_digest(uname, u.get("username", "")):
            return u
    return None

@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, request: Request, response: Response):
    from watchdog_logger import record_login_attempt

    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Setup not complete")

    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    max_attempts = max(3, int(cfg.get("max_failed_logins", 5) or 5))
    lockout_sec = max(1, int(cfg.get("lockout_minutes", 15) or 15)) * 60
    attempts = [t for t in FAILED_LOGINS.get(client_ip, []) if now - t < lockout_sec]
    if len(attempts) >= max_attempts:
        log_audit("LOCKOUT", client_ip, "Too many failed login attempts")
        record_login_attempt(request, payload.username.strip(), success=False, reason=f"IP locked out ({max_attempts}+ failed attempts)")
        raise HTTPException(status_code=429, detail=f"Too many failed logins. Try again in {lockout_sec // 60} minutes.")

    user_rec = find_user_record(cfg, payload.username)
    try:
        valid_pass = bool(user_rec) and ph.verify(user_rec["password_hash"], payload.password)
    except VerifyMismatchError:
        valid_pass = False

    if not valid_pass:
        attempts.append(now)
        FAILED_LOGINS[client_ip] = attempts
        log_audit("LOGIN_FAILED", client_ip, f"User={payload.username.strip()}")
        record_login_attempt(request, payload.username.strip(), success=False, reason="Invalid password or unknown user")
        raise HTTPException(status_code=401, detail="Invalid credentials")

    has_2fa = bool(user_rec.get("totp_secret"))
    if has_2fa:
        if not payload.totp_code.strip():
            raise HTTPException(status_code=401, detail="2FA_REQUIRED")
        if not verify_totp_code(user_rec["totp_secret"], payload.totp_code):
            log_audit("2FA_FAILED", client_ip, f"User={user_rec['username']}")
            record_login_attempt(request, user_rec["username"], success=False, reason="Invalid 6-digit 2FA code", two_fa_used=True)
            raise HTTPException(status_code=401, detail="Invalid 6-digit 2FA code")

    FAILED_LOGINS.pop(client_ip, None)
    token = secrets.token_urlsafe(48)
    csrf = secrets.token_urlsafe(32)
    ua = (request.headers.get("User-Agent") or "Unknown Device")[:80]
    SESSIONS[token] = {
        "username": user_rec["username"],
        "role": user_rec.get("role", "admin"),
        "csrf": csrf,
        "last_seen": now,
        "ip": client_ip,
        "user_agent": ua,
        "created_at": now,
    }

    response.set_cookie(
        key="dolphin_session",
        value=token,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )
    log_audit("LOGIN_OK", client_ip, f"User={user_rec['username']}")
    record_login_attempt(request, user_rec["username"], success=True, reason="Authenticated", two_fa_used=has_2fa)
    return {"status": "ok", "csrf_token": csrf}


@app.post("/api/auth/logout")
def auth_logout(
    response: Response,
    __Host_session: str | None = Cookie(default=None, alias="dolphin_session"),
):
    if __Host_session:
        SESSIONS.pop(__Host_session, None)
    response.delete_cookie("dolphin_session", path="/")
    return {"status": "logged_out"}


@app.post("/api/admin/shares")
def update_shares(shares: List[ShareItem], session: dict = Depends(require_auth)):
    if session.get("role", "admin") != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can add storage drives")
    cfg = load_config()
    cfg["shares"] = validate_shares(shares)
    save_config(cfg)
    return {"status": "updated", "shares": [{"id": s["id"], "name": s["name"]} for s in cfg["shares"]]}


from fastapi.responses import FileResponse


class CreateShareLinkRequest(BaseModel):
    share: str
    path: str
    expires_minutes: int = 60
    pin: str = ""

def _read_memory_stats() -> tuple[int, int]:
    """Return (total_bytes, used_bytes) cross-platform without external libraries."""
    if sys.platform.startswith("linux"):
        info = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition(":")
            info[k.strip()] = int(v.strip().split()[0]) * 1024
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        return total, max(0, total - avail)
    if os.name == "nt":
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
        return int(mem.ullTotalPhys), int(mem.ullTotalPhys - mem.ullAvailPhys)
    return 0, 0

class CreateUserRequest(BaseModel):
    username: str
    password: str
    permissions: Dict[str, str] = {}
    sandbox: bool = True



class TotpVerifyRequest(BaseModel):
    secret: str
    code: str


@app.get("/api/admin/users")
def list_users(session: dict = Depends(require_auth)):
    if session.get("role", "admin") != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    cfg = load_config()
    users = [
        {
            "username": u["username"],
            "role": u.get("role", "user"),
            "permissions": u.get("permissions", {}),
            "has_2fa": bool(u.get("totp_secret")),
        }
        for u in cfg.get("users", [])
    ]
    return {
        "admin": cfg.get("username"),
        "admin_2fa": bool(cfg.get("totp_secret")),
        "users": users,
    }


@app.post("/api/admin/users")
def create_user(payload: CreateUserRequest, session: dict = Depends(require_auth)):
    if session.get("role", "admin") != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    uname = payload.username.strip()
    if len(uname) < 3 or len(payload.password) < 14:
        raise HTTPException(status_code=400, detail="Username >= 3 chars and password >= 14 chars required")
    cfg = load_config()
    if find_user_record(cfg, uname):
        raise HTTPException(status_code=409, detail="Username already exists")

    cfg.setdefault("users", []).append({
        "username": uname,
        "password_hash": ph.hash(payload.password),
        "role": "user",
        "permissions": payload.permissions,
        "totp_secret": "",
    })
    if payload.sandbox:
        get_user_sandbox_dir(cfg, uname)

    cfg.setdefault("users", []).append({
        "username": uname,
        "password_hash": ph.hash(payload.password),
        "role": "user",
        "sandbox": payload.sandbox,
        "permissions": payload.permissions,
        "totp_secret": "",
    })
 
    save_config(cfg)
    log_audit("USER_CREATED", "-", f"User={uname}")
    return {"status": "created"}


@app.delete("/api/admin/users/{username}")
def delete_user(username: str, session: dict = Depends(require_auth)):
    if session.get("role", "admin") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    cfg = load_config()
    cfg["users"] = [u for u in cfg.get("users", []) if u.get("username") != username]
    save_config(cfg)
    log_audit("USER_DELETED", "-", f"User={username}")
    return {"status": "deleted"}


@app.post("/api/auth/2fa/setup")
def setup_2fa(session: dict = Depends(require_auth)):
    secret = generate_totp_secret()
    uname = session["username"]
    otpauth_uri = f"otpauth://totp/DolphinNAS:{uname}?secret={secret}&issuer=DolphinNAS"
    return {"secret": secret, "otpauth_uri": otpauth_uri}


@app.post("/api/auth/2fa/enable")
def enable_2fa(payload: TotpVerifyRequest, session: dict = Depends(require_auth)):
    if not verify_totp_code(payload.secret, payload.code):
        raise HTTPException(status_code=400, detail="Invalid 6-digit authenticator code")
    cfg = load_config()
    uname = session["username"]
    if uname == cfg.get("username"):
        cfg["totp_secret"] = payload.secret
    else:
        for u in cfg.get("users", []):
            if u.get("username") == uname:
                u["totp_secret"] = payload.secret
    save_config(cfg)
    log_audit("2FA_ENABLED", "-", f"User={uname}")
    return {"status": "enabled"}


@app.post("/api/auth/2fa/disable")
def disable_2fa(session: dict = Depends(require_auth)):
    cfg = load_config()
    uname = session["username"]
    if uname == cfg.get("username"):
        cfg["totp_secret"] = ""
    else:
        for u in cfg.get("users", []):
            if u.get("username") == uname:
                u["totp_secret"] = ""
    save_config(cfg)
    log_audit("2FA_DISABLED", "-", f"User={uname}")
    return {"status": "disabled"}

class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


@app.post("/api/auth/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    session: dict = Depends(require_auth),
):
    if len(payload.new_password) < 14:
        raise HTTPException(status_code=400, detail="New password must be at least 14 characters")

    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Server setup incomplete")

    uname = session["username"]
    user_rec = find_user_record(cfg, uname)
    if not user_rec:
        raise HTTPException(status_code=404, detail="User account not found")

    try:
        ph.verify(user_rec["password_hash"], payload.current_password)
    except VerifyMismatchError:
        client_ip = request.client.host if request.client else "-"
        log_audit("PASSWORD_CHANGE_FAILED", client_ip, f"User={uname}")
        raise HTTPException(status_code=401, detail="Current password is incorrect")

    new_hash = ph.hash(payload.new_password)
    if uname == cfg.get("username"):
        cfg["password_hash"] = new_hash
    else:
        user_rec["password_hash"] = new_hash
    save_config(cfg)
    client_ip = request.client.host if request.client else "-"
    log_audit("PASSWORD_CHANGED", client_ip, f"User={uname}")
    return {"status": "ok"}

@app.get("/api/tls/cert.pem")
def download_public_cert():
    ca_file = DATA_ROOT / "certs" / "rootCA.pem"
    if not ca_file.exists():
        raise HTTPException(status_code=404, detail="Root CA certificate not generated yet")
    return FileResponse(path=ca_file, filename="dolphin-nas-rootCA.pem", media_type="application/x-pem-file")

@app.get("/api/admin/telemetry")
def get_system_telemetry(request: Request, session: dict = Depends(require_auth)):
    dns_names = get_local_dns_names()
    mdns_host = next((d for d in dns_names if d.endswith(".local")), "localhost")
    port = request.url.port or 8443
    ips = get_local_ips()
    mem_total, mem_used = _read_memory_stats()

    try:
        load_1m = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        load_1m = None

    return {
        "hostname": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "cpu_count": os.cpu_count() or 1,
        "load_1m": load_1m,
        "mem_total": mem_total,
        "mem_used": mem_used,
        "uptime_seconds": int(time.time() - SERVER_START_TIME),
        "mdns_url": f"https://{mdns_host}:{port}",
        "webdav_url": f"https://{mdns_host}:{port}/webdav/",
        "lan_ips": ips,
        "server_name": (load_config() or {}).get("server_name") or os.environ.get("DOLPHIN_NAS_NAME", ""),
    }
def require_admin(session: dict = Depends(require_auth)) -> dict:
    if session.get("role", "admin") != "admin":
        raise HTTPException(status_code=403, detail="Administrator privileges required")
    return session

def _all_storage_roots(cfg: dict) -> list[Path]:
    roots: list[Path] = []
    for s in cfg.get("shares", []):
        p = Path(s["path"]).expanduser().resolve()
        if p.exists() and p.is_dir():
            roots.append(p)
    users_base = DATA_ROOT / ".dolphin_users"
    if users_base.exists():
        for udir in users_base.iterdir():
            if udir.is_dir():
                roots.append(udir.resolve())
    return roots


@app.post("/api/admin/maintenance/empty-trash")
def admin_empty_all_trash(request: Request, session: dict = Depends(require_admin)):
    cfg = load_config() or {}
    removed_items = 0
    freed_bytes = 0
    for root in _all_storage_roots(cfg):
        trash_dir = root / ".dolphin_trash"
        if not trash_dir.exists() or not trash_dir.is_dir():
            continue
        for entry in list(trash_dir.iterdir()):
            try:
                if entry.is_dir():
                    for f in entry.rglob("*"):
                        if f.is_file():
                            freed_bytes += f.stat().st_size
                    shutil.rmtree(entry)
                else:
                    freed_bytes += entry.stat().st_size
                    entry.unlink()
                removed_items += 1
            except OSError:
                continue
    client_ip = request.client.host if request.client else "-"
    log_audit("MAINT_EMPTY_TRASH", client_ip, f"Removed={removed_items}, FreedBytes={freed_bytes}")
    return {"status": "ok", "removed_items": removed_items, "freed_mb": round(freed_bytes / (1024 * 1024), 2)}


@app.post("/api/admin/maintenance/prune-versions")
def admin_prune_versions(request: Request, keep: int = 2, session: dict = Depends(require_admin)):
    keep_count = max(0, min(keep, 20))
    cfg = load_config() or {}
    pruned_files = 0
    freed_bytes = 0
    for root in _all_storage_roots(cfg):
        ver_dir = root / ".dolphin_versions"
        if not ver_dir.exists() or not ver_dir.is_dir():
            continue
        groups: dict[str, list[Path]] = {}
        for f in ver_dir.rglob("*"):
            if not f.is_file():
                continue
            # Group snapshots belonging to the same original filename prefix
            stem_key = f.name.rsplit(".v", 1)[0] if ".v" in f.name else f.stem
            groups.setdefault(stem_key, []).append(f)
        for _, snaps in groups.items():
            snaps.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            for old_snap in snaps[keep_count:]:
                try:
                    freed_bytes += old_snap.stat().st_size
                    old_snap.unlink()
                    pruned_files += 1
                except OSError:
                    continue
    client_ip = request.client.host if request.client else "-"
    log_audit("MAINT_PRUNE_VERSIONS", client_ip, f"Keep={keep_count}, Pruned={pruned_files}, FreedBytes={freed_bytes}")
    return {"status": "ok", "pruned_files": pruned_files, "freed_mb": round(freed_bytes / (1024 * 1024), 2)}


@app.get("/api/admin/backup/export-config")
def admin_export_config(request: Request, session: dict = Depends(require_admin)):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for folder_name in ("data", "certs"):
            folder = DATA_ROOT / folder_name
            if not folder.exists():
                continue
            for item in folder.rglob("*"):
                if item.is_file():
                    arcname = f"{folder_name}/{item.relative_to(folder).as_posix()}"
                    zf.write(item, arcname)
    buf.seek(0)
    client_ip = request.client.host if request.client else "-"
    log_audit("CONFIG_EXPORTED", client_ip, "Downloaded full NAS config & certs .zip")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="DolphinNAS-Backup-{stamp}.zip"'},
    )


@app.post("/api/admin/backup/restore-config")
async def admin_restore_config(
    request: Request,
    archive: UploadFile = File(...),
    session: dict = Depends(require_admin),
):
    raw = await archive.read()
    if len(raw) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Backup archive exceeds 25 MB limit")

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise HTTPException(status_code=400, detail="Invalid .zip archive")

    names = zf.namelist()
    if "data/config.json" not in names:
        raise HTTPException(status_code=400, detail="Backup .zip is missing data/config.json")

    base_resolved = DATA_ROOT.resolve()
    restored = 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        rel_posix = info.filename.replace("\\", "/").lstrip("/")
        if not (rel_posix.startswith("data/") or rel_posix.startswith("certs/")):
            continue
        dest = (DATA_ROOT / rel_posix).resolve()
        if not dest.is_relative_to(base_resolved):
            raise HTTPException(status_code=400, detail="Unsafe path detected in archive")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(zf.read(info.filename))
        restored += 1

    client_ip = request.client.host if request.client else "-"
    log_audit("CONFIG_RESTORED", client_ip, f"Restored {restored} files from {archive.filename}")
    return {"status": "ok", "restored_files": restored}

@app.get("/api/admin/audit")
def get_audit_logs(session: dict = Depends(require_auth)):
    if not AUDIT_LOG_PATH.exists():
        return {"lines": []}
    lines = AUDIT_LOG_PATH.read_text(encoding="utf-8").splitlines()[-150:]
    lines.reverse()
    return {"lines": lines}


@app.get("/api/admin/sessions")
def list_active_sessions(request: Request, session: dict = Depends(require_auth)):
    current_sid = request.cookies.get("dolphin_session", "")
    now = time.time()
    out = []
    for sid, data in list(SESSIONS.items()):
        if now - data.get("last_seen", 0) > SESSION_TTL:
            SESSIONS.pop(sid, None)
            continue
        out.append({
            "id": sid[:10],
            "username": data.get("username", "admin"),
            "ip": data.get("ip", "-"),
            "user_agent": data.get("user_agent", "Unknown"),
            "created_at": data.get("created_at", now),
            "is_current": sid == current_sid,
        })
    return {"sessions": out}


@app.delete("/api/admin/sessions/{sid_prefix}")
def revoke_session(sid_prefix: str, session: dict = Depends(require_auth)):
    removed = 0
    for sid in list(SESSIONS.keys()):
        if sid.startswith(sid_prefix):
            SESSIONS.pop(sid, None)
            removed += 1
    if not removed:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "revoked"}


@app.post("/api/shares/create")
def create_share_link(
    payload: CreateShareLinkRequest,
    request: Request,
    session: dict = Depends(require_auth),
):
    cfg = load_config()
    share_map = {s["id"]: s["path"] for s in cfg.get("shares", [])}
    if payload.share not in share_map:
        raise HTTPException(status_code=404, detail="Unknown storage share")

    target = safe_resolve_path(share_map[payload.share], payload.path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Target not found")

    is_dropbox = target.is_dir()
    minutes = max(5, min(payload.expires_minutes, 10080))
    link_id = secrets.token_urlsafe(18)
    pin_clean = payload.pin.strip()

    links = load_links()
    links[link_id] = {
        "kind": "dropbox" if is_dropbox else "file",
        "target_path": str(target),
        "name": target.name,
        "expires_at": time.time() + (minutes * 60),
        "pin_hash": ph.hash(pin_clean) if pin_clean else None,
    }
    save_links(links)

    client_ip = request.client.host if request.client else "-"
    route_prefix = "/drop/" if is_dropbox else "/s/"
    log_audit("SHARE_CREATED", client_ip, f"{target.name} (dropbox={is_dropbox}, {minutes}m)")
    return {"link_id": link_id, "url": f"{route_prefix}{link_id}", "is_dropbox": is_dropbox}


def _verify_link_entry(link_id: str, pin: str = "") -> dict:
    links = load_links()
    entry = links.get(link_id)
    if not entry:
        raise HTTPException(status_code=410, detail="This link has expired or does not exist")
    if entry.get("pin_hash"):
        if not pin:
            raise HTTPException(status_code=401, detail="PIN required")
        try:
            ph.verify(entry["pin_hash"], pin)
        except VerifyMismatchError:
            raise HTTPException(status_code=403, detail="Invalid PIN")
    return entry


@app.get("/s/{link_id}")
def access_shared_file(link_id: str, request: Request, pin: str = ""):
    entry = _verify_link_entry(link_id, pin)
    if entry.get("kind") != "file":
        raise HTTPException(status_code=400, detail="Not a file download link")
    target = Path(entry["target_path"])
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Shared file no longer exists")
    client_ip = request.client.host if request.client else "-"
    log_audit("SHARE_DOWNLOAD", client_ip, entry["name"])
    return FileResponse(path=target, filename=entry["name"])


@app.get("/drop/{link_id}", response_class=HTMLResponse)
def dropbox_page(link_id: str, pin: str = ""):
    entry = _verify_link_entry(link_id, pin)
    if entry.get("kind") != "dropbox":
        raise HTTPException(status_code=400, detail="Not an upload drop-box link")
    cfg = load_config() or {}
    branding = cfg.get("branding", {})
    raw_header = branding.get("dropbox_header") or f"Upload to: {entry['name']}"
    safe_header = raw_header.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    safe_folder = entry["name"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    safe_pin = pin.replace('"', "&quot;")
    has_logo = any((DATA_ROOT / "data").glob("custom_logo.*"))
    logo_html = '<img src="/api/branding/logo" alt="Logo" style="max-height:42px;margin-bottom:12px;border-radius:4px;display:block;">' if has_logo else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Drop-Box: {safe_folder}</title>
<style>body{{background:#1b1e20;color:#eff0f1;font-family:sans-serif;display:flex;justify-content:center;align-items:center;height:100vh;margin:0}}
.box{{background:#232629;border:1px solid #31363b;border-radius:8px;padding:24px;width:400px}}
h2{{color:#3daee9;margin-top:0}}button{{background:#3daee9;color:#111;border:none;padding:10px 16px;border-radius:4px;font-weight:bold;cursor:pointer;margin-top:12px}}</style>
</head><body><div class="box">{logo_html}<h2>{safe_header}</h2>
<p>Select files to send directly into <strong>{safe_folder}</strong>:</p>
<form method="post" enctype="multipart/form-data">
<input type="hidden" name="pin" value="{safe_pin}">
<input type="file" name="files" multiple required><br>
<button type="submit">Upload Files</button></form></div></body></html>"""

@app.post("/drop/{link_id}", response_class=HTMLResponse)
async def dropbox_upload(
    link_id: str,
    request: Request,
    pin: str = Form(""),
    files: List[UploadFile] = File(...),
):
    entry = _verify_link_entry(link_id, pin)
    if entry.get("kind") != "dropbox":
        raise HTTPException(status_code=400, detail="Not an upload drop-box link")
    dest_dir = Path(entry["target_path"])
    dest_dir.mkdir(parents=True, exist_ok=True)
    saved = 0
    for f in files:
        if not f.filename:
            continue
        safe_name = Path(f.filename).name
        dest_file = (dest_dir / safe_name).resolve()
        if not dest_file.is_relative_to(dest_dir.resolve()):
            continue
        with dest_file.open("wb") as out:
            while chunk := await f.read(1024 * 1024):
                out.write(chunk)
        saved += 1
    client_ip = request.client.host if request.client else "-"
    log_audit("DROPBOX_UPLOAD", client_ip, f"{saved} file(s) -> {entry['name']}")
    return f"<html><body style='background:#1b1e20;color:#eff0f1;font-family:sans-serif;padding:40px'><h2>Uploaded {saved} file(s) to {entry['name']}!</h2><p>You may close this window.</p></body></html>"


@app.api_route("/", methods=["GET", "HEAD", "OPTIONS", "PROPFIND"])
def root_handler(request: Request):
    method = request.method.upper()
    if method in ("GET", "HEAD"):
        return RedirectResponse(url="/static/index.html")
    if method == "OPTIONS":
        return Response(
            status_code=200,
            headers={
                "Allow": "OPTIONS, PROPFIND, GET, HEAD",
                "DAV": "1, 2",
                "MS-Author-Via": "DAV",
            },
        )
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<D:multistatus xmlns:D="DAV:">'
        "<D:response><D:href>/</D:href><D:propstat><D:prop>"
        "<D:displayname>DolphinNAS</D:displayname>"
        "<D:resourcetype><D:collection/></D:resourcetype>"
        "<D:getlastmodified>Thu, 01 Jan 2026 00:00:00 GMT</D:getlastmodified>"
        "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>"
        "</D:multistatus>"
    )
    return Response(content=xml, status_code=207, media_type="application/xml; charset=utf-8")

app.mount("/static", StaticFiles(directory=str(APP_ROOT / "static")), name="static")

@app.get("/api/admin/storage/pool-status")
def admin_storage_pool_status(session: dict = Depends(require_admin)):
    cfg = load_config() or {}
    configured = []
    known_paths = set()
    for s in cfg.get("shares", []):
        p = Path(s["path"]).expanduser().resolve()
        known_paths.add(str(p))
        exists = p.exists() and p.is_dir()
        total_gb = used_gb = free_gb = pct = 0.0
        if exists:
            usage = shutil.disk_usage(p)
            total_gb = round(usage.total / (1024 ** 3), 2)
            used_gb = round(usage.used / (1024 ** 3), 2)
            free_gb = round(usage.free / (1024 ** 3), 2)
            pct = round((usage.used / usage.total) * 100, 1) if usage.total else 0.0
        configured.append({
            "id": s["id"],
            "name": s["name"],
            "path": str(p),
            "online": s.get("online", True),
            "exists": exists,
            "total_gb": total_gb,
            "used_gb": used_gb,
            "free_gb": free_gb,
            "percent_used": pct,
            "warning_90": pct >= 90.0,
        })

    # Discover newly attached drives/volumes not yet added as shares
    candidates: list[Path] = []
    sys_name = platform.system().lower()
    if sys_name == "windows":
        import string
        for letter in string.ascii_uppercase:
            drv = Path(f"{letter}:\\")
            if drv.exists():
                candidates.append(drv)
    elif sys_name == "darwin":
        vols = Path("/Volumes")
        if vols.exists():
            candidates.extend(v for v in vols.iterdir() if v.is_dir())
    else:
        for base in (Path("/mnt"), Path("/media"), Path("/run/media")):
            if not base.exists():
                continue
            for entry in base.iterdir():
                if entry.is_dir():
                    candidates.append(entry)
                    # Also check /media/<user>/<drive> or /run/media/<user>/<drive>
                    if base != Path("/mnt"):
                        try:
                            candidates.extend(sub for sub in entry.iterdir() if sub.is_dir())
                        except OSError:
                            pass

    detected = []
    seen = set()
    for c in candidates:
        try:
            rp = c.resolve()
            if str(rp) in seen or str(rp) in known_paths or not rp.exists():
                continue
            seen.add(str(rp))
            usage = shutil.disk_usage(rp)
            if usage.total < 1024 ** 3:  # Skip tiny virtual mounts (< 1 GB)
                continue
            detected.append({
                "name": rp.name or str(rp).rstrip("\\/"),
                "path": str(rp),
                "total_gb": round(usage.total / (1024 ** 3), 2),
                "free_gb": round(usage.free / (1024 ** 3), 2),
            })
        except OSError:
            continue

    return {"shares": configured, "detected_drives": detected}

@app.post("/api/admin/storage/toggle-online")
def admin_toggle_share_online(
    request: Request,
    share_id: str,
    online: bool,
    session: dict = Depends(require_admin),
):
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Server setup incomplete")
    target_share = next((s for s in cfg.get("shares", []) if s["id"] == share_id), None)
    if not target_share:
        raise HTTPException(status_code=404, detail="Share not found")
    target_share["online"] = bool(online)
    save_config(cfg)
    client_ip = request.client.host if request.client else "-"
    log_audit("SHARE_AVAILABILITY", client_ip, f"Share={share_id}, Online={bool(online)}")
    return {"status": "ok", "share_id": share_id, "online": bool(online)}

@app.post("/api/admin/users/migrate-sandbox")
def admin_migrate_user_sandbox(
    request: Request,
    username: str,
    target_dir: str,
    session: dict = Depends(require_admin),
):
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Server setup incomplete")
    user_rec = next((u for u in cfg.get("users", []) if u.get("username") == username), None)
    if not user_rec:
        raise HTTPException(status_code=404, detail="User not found")

    dest_base = Path(target_dir).expanduser().resolve()
    if not dest_base.exists() or not dest_base.is_dir():
        raise HTTPException(status_code=400, detail="Target drive folder does not exist")

    default_base = Path(cfg["shares"][0]["path"]).expanduser().resolve() / ".dolphin_users"
    old_root = Path(user_rec.get("sandbox_root") or default_base).expanduser().resolve()
    old_vault = old_root / username
    new_root = dest_base / ".dolphin_users"
    new_vault = new_root / username

    if old_vault == new_vault:
        return {"status": "ok", "message": "User vault is already on that drive"}

    new_vault.mkdir(parents=True, exist_ok=True)
    moved_files = 0
    if old_vault.exists() and old_vault.is_dir():
        shutil.copytree(old_vault, new_vault, dirs_exist_ok=True)
        moved_files = sum(1 for f in new_vault.rglob("*") if f.is_file())
        shutil.rmtree(old_vault)

    user_rec["sandbox_root"] = str(new_root)
    save_config(cfg)
    client_ip = request.client.host if request.client else "-"
    log_audit("SANDBOX_MIGRATED", client_ip, f"User={username}, NewRoot={new_root}, Files={moved_files}")
    return {"status": "ok", "username": username, "new_path": str(new_vault), "moved_files": moved_files}
@app.get("/api/branding")
def get_branding():
    cfg = load_config() or {}
    branding = cfg.get("branding", {})
    logo_file = DATA_ROOT / "data" / "custom_logo"
    has_logo = any((DATA_ROOT / "data").glob("custom_logo.*"))
    return {
        "nas_title": branding.get("nas_title") or cfg.get("server_name") or os.environ.get("DOLPHIN_NAS_NAME", ""),
        "dropbox_header": branding.get("dropbox_header", ""),
        "has_logo": has_logo,
    }

@app.get("/api/branding/logo")
def get_branding_logo():
    matches = list((DATA_ROOT / "data").glob("custom_logo.*"))
    if not matches:
        raise HTTPException(status_code=404, detail="No custom logo uploaded")
    return FileResponse(matches[0])

@app.post("/api/admin/branding")
async def update_branding(
    request: Request,
    nas_title: str = "",
    dropbox_header: str = "",
    logo: UploadFile | None = File(default=None),
    clear_logo: bool = False,
    session: dict = Depends(require_admin),
):
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Server setup incomplete")

    branding = cfg.setdefault("branding", {})
    branding["nas_title"] = nas_title.strip()[:80]
    branding["dropbox_header"] = dropbox_header.strip()[:140]
    if branding["nas_title"]:
        cfg["server_name"] = branding["nas_title"]

    data_dir = DATA_ROOT / "data"
    if clear_logo:
        for old in data_dir.glob("custom_logo.*"):
            old.unlink(missing_ok=True)
    elif logo and logo.filename:
        ext = Path(logo.filename).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
            raise HTTPException(status_code=400, detail="Logo must be PNG, JPG, WEBP, or SVG")
        raw = await logo.read()
        if len(raw) > 2 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Logo file must be under 2 MB")
        for old in data_dir.glob("custom_logo.*"):
            old.unlink(missing_ok=True)
        (data_dir / f"custom_logo{ext}").write_bytes(raw)

    save_config(cfg)
    client_ip = request.client.host if request.client else "-"
    log_audit("BRANDING_UPDATED", client_ip, f"Title='{branding['nas_title']}'")
    return {"status": "ok"}

@app.get("/api/agent/download")
def download_desktop_agent(session: dict = Depends(require_auth)):
    base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    agent_path = base_dir / "desktop-agent" / "desktop_agent.py"
    if not agent_path.is_file():
        raise HTTPException(status_code=404, detail="Desktop agent script not found")
    return FileResponse(path=agent_path, filename="dolphin-desktop-agent.py", media_type="text/x-python")

class UserQuotaUpdate(BaseModel):
    username: str
    quota_gb: float = 0.0

@app.get("/api/admin/quotas")
def get_user_quotas(session: dict = Depends(require_admin)):
    cfg = load_config() or {}
    results = []
    for u in cfg.get("users", []):
        uname = u.get("username", "")
        sandbox = get_user_sandbox_dir(cfg, uname)
        used_bytes = get_dir_size_bytes(sandbox) if sandbox else 0
        results.append({
            "username": uname,
            "quota_gb": float(u.get("quota_gb", 0) or 0),
            "used_gb": round(used_bytes / (1024 ** 3), 2),
        })
    return {"quotas": results}

@app.post("/api/admin/quotas")
def set_user_quota(payload: UserQuotaUpdate, request: Request, session: dict = Depends(require_admin)):
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Setup not complete")
    target_user = next((u for u in cfg.get("users", []) if u.get("username") == payload.username.strip()), None)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")
    target_user["quota_gb"] = max(0.0, round(float(payload.quota_gb), 2))
    save_config(cfg)
    client_ip = request.client.host if request.client else "-"
    log_audit("QUOTA_UPDATED", client_ip, f"user={target_user['username']} quota_gb={target_user['quota_gb']}")
    return {"status": "ok", "username": target_user["username"], "quota_gb": target_user["quota_gb"]}

@app.post("/api/admin/certs/rotate-leaf")
def rotate_leaf_certificate(request: Request, session: dict = Depends(require_admin)):
    """Regenerate leaf TLS cert.pem/key.pem using current LAN IPs & hostname while keeping rootCA.pem intact."""
    cfg = load_config() or {}
    nas_label = cfg.get("server_name") or os.environ.get("DOLPHIN_NAS_NAME", "")
    cert_dir = DATA_ROOT / "certs"
    (cert_dir / "cert.pem").unlink(missing_ok=True)
    (cert_dir / "key.pem").unlink(missing_ok=True)
    ensure_certs(str(cert_dir), custom_name=nas_label)
    client_ip = request.client.host if request.client else "-"
    log_audit("LEAF_CERT_ROTATED", client_ip, f"user={session.get('username', 'admin')} name={nas_label or 'default'}")
    return {"status": "ok", "message": "Leaf TLS certificate rotated (Root CA unchanged). Restart Dolphin NAS to load the new leaf cert."}

class SecurityPolicyUpdate(BaseModel):
    session_ttl_minutes: int = 60
    max_failed_logins: int = 5
    lockout_minutes: int = 15

@app.get("/api/admin/security-policy")
def get_security_policy(session: dict = Depends(require_admin)):
    cfg = load_config() or {}
    return {
        "session_ttl_minutes": int(cfg.get("session_ttl_minutes", 60) or 60),
        "max_failed_logins": int(cfg.get("max_failed_logins", 5) or 5),
        "lockout_minutes": int(cfg.get("lockout_minutes", 15) or 15),
    }

@app.post("/api/admin/security-policy")
def update_security_policy(payload: SecurityPolicyUpdate, request: Request, session: dict = Depends(require_admin)):
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Setup not complete")
    cfg["session_ttl_minutes"] = max(5, min(10080, int(payload.session_ttl_minutes)))
    cfg["max_failed_logins"] = max(3, min(50, int(payload.max_failed_logins)))
    cfg["lockout_minutes"] = max(1, min(1440, int(payload.lockout_minutes)))
    save_config(cfg)
    client_ip = request.client.host if request.client else "-"
    log_audit(
        "SECURITY_POLICY_UPDATED",
        client_ip,
        f"ttl={cfg['session_ttl_minutes']}m max_fails={cfg['max_failed_logins']} lockout={cfg['lockout_minutes']}m",
    )
    return {
        "status": "ok",
        "session_ttl_minutes": cfg["session_ttl_minutes"],
        "max_failed_logins": cfg["max_failed_logins"],
        "lockout_minutes": cfg["lockout_minutes"],
    }

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Dolphin HTTPS Self-Hosted NAS")
    parser.add_argument("--host", default="::")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--name", default="", help="Custom NAS designation / mDNS hostname alias (e.g. office-vault)")
    parser.add_argument("--mdns", action="store_true", help="Broadcast mDNS discovery")
    parser.add_argument("--apply-firewall", action="store_true", help="Configure OS firewall for LAN-only access")
    parser.add_argument("--install-service", action="store_true", help="Install OS background service")
    parser.add_argument("--install-cron", action="store_true", help="Install @reboot cron / boot recovery task")
    parser.add_argument("--trust-cert", action="store_true", help="Install local TLS cert into OS Trusted Root store")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser on startup")
    args = parser.parse_args()

    cfg_init = load_config() or {}
    nas_label = args.name.strip() or cfg_init.get("server_name", "")
    if nas_label:
        os.environ["DOLPHIN_NAS_NAME"] = nas_label

    cert_file, key_file = ensure_certs(str(DATA_ROOT / "certs"), custom_name=nas_label)

    if args.trust_cert or args.apply_firewall:
        ok, msg = install_trusted_cert(cert_file)
        print(f"Trusted Root Cert: {'OK' if ok else 'Skipped'} ({msg})")

    if args.apply_firewall:
        from firewall_setup import configure_lan_firewall
        print(configure_lan_firewall(args.port))

    if args.install_service:
        from service_setup import install_os_service, install_reboot_cron
        print(install_os_service(args.port))
        print(install_reboot_cron(args.port))

    if args.install_cron:
        from service_setup import install_reboot_cron
        print(install_reboot_cron(args.port))

    if args.install_service or args.apply_firewall or args.trust_cert or args.install_cron:
        sys.exit(0)

        sys.modules["server"] = sys.modules[__name__]
    import atexit
    from file_routes import router as files_router
    from webdav_routes import router as webdav_router
    from backup_jobs import router as backup_router, start_backup_scheduler
    from mobile_security import router as mobile_router
    from watchdog_logger import router as watchdog_router, start_watchdog_daemon, mark_clean_shutdown

    app.include_router(files_router)
    app.include_router(webdav_router)
    app.include_router(backup_router)
    app.include_router(mobile_router)
    app.include_router(watchdog_router)
    start_backup_scheduler()
    print(start_watchdog_daemon())
    atexit.register(mark_clean_shutdown)

    if not args.no_browser and not args.install_service:
        threading.Timer(1.5, lambda: webbrowser.open(f"https://localhost:{args.port}")).start()

    from service_setup import start_mdns_alias, start_sleep_inhibitor
    print(start_sleep_inhibitor())
    print(start_mdns_alias(nas_label, args.port))
    from service_setup import reclaim_stale_port
    print(reclaim_stale_port(args.port))

    bind_socks = []
    if args.host == "::":
        try:
            s6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            s6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            s6.bind(("::", args.port))
            s6.listen(128)
            bind_socks.append(s6)
        except OSError:
            s4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s4.bind(("0.0.0.0", args.port))
            s4.listen(128)
            bind_socks.append(s4)

    uv_config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        ssl_certfile=str(cert_file),
        ssl_keyfile=str(key_file),
        timeout_graceful_shutdown=2,
    )
    uv_server = uvicorn.Server(uv_config)
    uv_server.run(sockets=bind_socks if bind_socks else None)





