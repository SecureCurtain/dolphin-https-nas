import base64
import hmac
import json
import os
import platform
import secrets
import struct
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Dict, List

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
    shares: List[ShareItem]


class LoginRequest(BaseModel):
    username: str
    password: str
    totp_code: str = ""

@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'"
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
    if time.time() - session["last_seen"] > SESSION_TTL:
        del SESSIONS[__Host_session]
        raise HTTPException(status_code=401, detail="Session expired")
    session["last_seen"] = time.time()

    if request and request.method not in ("GET", "HEAD"):
        if not x_csrf_token or not secrets.compare_digest(x_csrf_token, session["csrf"]):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return session


@app.get("/api/health")
def health():
    return {"status": "ok"}

def get_user_sandbox_dir(cfg: dict, username: str) -> Path | None:
    """Create and return the isolated home directory for a non-admin user."""
    shares = cfg.get("shares", [])
    if not shares:
        return None
    base_root = Path(shares[0]["path"]).expanduser().resolve()
    safe_user = Path(username.strip()).name
    if not safe_user or safe_user in (".", ".."):
        return None
    sandbox = (base_root / ".dolphin_users" / safe_user).resolve()
    if not sandbox.is_relative_to(base_root):
        return None
    sandbox.mkdir(parents=True, exist_ok=True)
    return sandbox


@app.get("/api/auth/status")
def auth_status(__Host_session: str | None = Cookie(default=None, alias="dolphin_session")):
    cfg = load_config()
    session = SESSIONS.get(__Host_session) if __Host_session else None
    logged_in = session is not None
    shares = []
    if cfg and logged_in:
        if session.get("role", "admin") == "admin":
            shares = [{"id": s["id"], "name": s["name"]} for s in cfg["shares"]]
        else:
            uname = session.get("username", "")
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
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Setup not complete")

    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    attempts = [t for t in FAILED_LOGINS.get(client_ip, []) if now - t < 900]
    if len(attempts) >= 5:
        log_audit("LOCKOUT", client_ip, "Too many failed login attempts")
        raise HTTPException(status_code=429, detail="Too many failed logins. Try again in 15 minutes.")

    user_rec = find_user_record(cfg, payload.username)
    try:
        valid_pass = bool(user_rec) and ph.verify(user_rec["password_hash"], payload.password)
    except VerifyMismatchError:
        valid_pass = False

    if not valid_pass:
        attempts.append(now)
        FAILED_LOGINS[client_ip] = attempts
        log_audit("LOGIN_FAILED", client_ip, f"User={payload.username.strip()}")
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if user_rec.get("totp_secret"):
        if not payload.totp_code.strip():
            raise HTTPException(status_code=401, detail="2FA_REQUIRED")
        if not verify_totp_code(user_rec["totp_secret"], payload.totp_code):
            log_audit("2FA_FAILED", client_ip, f"User={user_rec['username']}")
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
    }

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
    safe_folder = entry["name"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    safe_pin = pin.replace('"', "&quot;")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Drop-Box: {safe_folder}</title>
<style>body{{background:#1b1e20;color:#eff0f1;font-family:sans-serif;display:flex;justify-content:center;align-items:center;height:100vh;margin:0}}
.box{{background:#232629;border:1px solid #31363b;border-radius:8px;padding:24px;width:400px}}
h2{{color:#3daee9;margin-top:0}}button{{background:#3daee9;color:#111;border:none;padding:10px 16px;border-radius:4px;font-weight:bold;cursor:pointer;margin-top:12px}}</style>
</head><body><div class="box"><h2>Upload to: {safe_folder}</h2>
<p>Select files to send directly into this folder:</p>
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


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Dolphin HTTPS Self-Hosted NAS")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--apply-firewall", action="store_true", help="Configure OS firewall for LAN-only access")
    parser.add_argument("--install-service", action="store_true", help="Install OS background service")
    parser.add_argument("--trust-cert", action="store_true", help="Install local TLS cert into OS Trusted Root store")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser on startup")
    args = parser.parse_args()

    cert_file, key_file = ensure_certs(str(DATA_ROOT / "certs"))

    if args.trust_cert or args.apply_firewall:
        ok, msg = install_trusted_cert(cert_file)
        print(f"Trusted Root Cert: {'OK' if ok else 'Skipped'} ({msg})")

    if args.apply_firewall:
        from firewall_setup import configure_lan_firewall
        print(configure_lan_firewall(args.port))

    if args.install_service:
        from service_setup import install_background_service
        print(install_background_service(args.port))

    sys.modules["server"] = sys.modules[__name__]
    from file_routes import router as files_router
    from webdav_routes import router as webdav_router
    from backup_jobs import router as backup_router, start_backup_scheduler
    app.include_router(files_router)
    app.include_router(webdav_router)
    app.include_router(backup_router)
    from power_keepalive import prevent_system_sleep
    print(f"Power Keep-Alive: {prevent_system_sleep()}")
    start_backup_scheduler()

    if not args.no_browser and not args.install_service:
        threading.Timer(1.5, lambda: webbrowser.open(f"https://localhost:{args.port}")).start()
    from service_setup import start_sleep_inhibitor
    print(start_sleep_inhibitor())

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        ssl_certfile=str(cert_file),
        ssl_keyfile=str(key_file),
        timeout_graceful_shutdown=2,
    )





