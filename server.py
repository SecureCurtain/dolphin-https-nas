import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Dict, List

import uvicorn
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from tls_setup import ensure_certs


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
}

SESSIONS: Dict[str, dict] = {}
FAILED_LOGINS: Dict[str, list] = {}
SESSION_TTL = 1800  # 30 minutes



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


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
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
    __Host_session: str | None = Cookie(default=None, alias="__Host-session"),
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


@app.get("/api/auth/status")
def auth_status(__Host_session: str | None = Cookie(default=None, alias="__Host-session")):
    cfg = load_config()
    logged_in = bool(__Host_session and __Host_session in SESSIONS)
    shares = [{"id": s["id"], "name": s["name"]} for s in cfg["shares"]] if (cfg and logged_in) else []
    return {
        "setup_complete": cfg is not None,
        "authenticated": logged_in,
        "shares": shares,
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


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, request: Request, response: Response):
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Setup not complete")

    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    attempts = [t for t in FAILED_LOGINS.get(client_ip, []) if now - t < 900]
    if len(attempts) >= 5:
        raise HTTPException(status_code=429, detail="Too many failed logins. Try again in 15 minutes.")

    valid_user = secrets.compare_digest(payload.username.strip(), cfg["username"])
    try:
        valid_pass = ph.verify(cfg["password_hash"], payload.password)
    except VerifyMismatchError:
        valid_pass = False

    if not (valid_user and valid_pass):
        attempts.append(now)
        FAILED_LOGINS[client_ip] = attempts
        raise HTTPException(status_code=401, detail="Invalid credentials")

    FAILED_LOGINS.pop(client_ip, None)
    token = secrets.token_urlsafe(48)
    csrf = secrets.token_urlsafe(32)
    SESSIONS[token] = {"username": cfg["username"], "csrf": csrf, "last_seen": now}

    response.set_cookie(
        key="__Host-session",
        value=token,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
    )
    return {"status": "ok", "csrf_token": csrf}


@app.post("/api/auth/logout")
def auth_logout(
    response: Response,
    __Host_session: str | None = Cookie(default=None, alias="__Host-session"),
):
    if __Host_session:
        SESSIONS.pop(__Host_session, None)
    response.delete_cookie("__Host-session", path="/")
    return {"status": "logged_out"}


@app.post("/api/admin/shares")
def update_shares(shares: List[ShareItem], session: dict = Depends(require_auth)):
    cfg = load_config()
    cfg["shares"] = validate_shares(shares)
    save_config(cfg)
    return {"status": "updated", "shares": [{"id": s["id"], "name": s["name"]} for s in cfg["shares"]]}





@app.get("/")
def root_redirect():
    return RedirectResponse(url="/static/index.html")


app.mount("/static", StaticFiles(directory=str(APP_ROOT / "static")), name="static")


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Dolphin HTTPS NAS Server")
    parser.add_argument("--port", type=int, default=8443, help="HTTPS port (default: 8443)")
    parser.add_argument(
        "--apply-firewall",
        action="store_true",
        help="Auto-detect OS (Linux/Windows/macOS) and lock down firewall port to LAN only",
    )
    parser.add_argument(
        "--install-service",
        action="store_true",
        help="Auto-detect OS and register a background startup service for the current user",
    )
    args = parser.parse_args()

    if args.apply_firewall:
        from firewall_setup import configure_os_firewall
        configure_os_firewall(args.port)

    if args.install_service:
        from service_setup import install_os_service
        install_os_service(args.port)

    sys.modules["server"] = sys.modules[__name__]
    from file_routes import router as files_router
    app.include_router(files_router)

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=args.port,
        ssl_certfile=str(cert_path),
        ssl_keyfile=str(key_path),
    )




