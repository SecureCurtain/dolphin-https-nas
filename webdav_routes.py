import base64
import datetime as dt
import shutil
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse

from server import BLOCKED_NAMES, check_user_quota_available, find_user_record, get_user_sandbox_dir, load_config, log_audit, safe_resolve_path
from mobile_security import is_mobile_request, quarantine_and_reject, scan_file_for_malware

router = APIRouter(prefix="/webdav")
ph = PasswordHasher()

DAV_METHODS = [
    "OPTIONS", "PROPFIND", "GET", "HEAD", "PUT",
    "DELETE", "MKCOL", "COPY", "MOVE", "LOCK", "UNLOCK",
]


def authenticate_webdav(request: Request) -> tuple[dict, dict]:
    """Authenticate standard HTTP Basic Auth over HTTPS for admin or sandboxed users."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Basic "):
        raise HTTPException(
            status_code=401,
            detail="WebDAV authentication required",
            headers={"WWW-Authenticate": 'Basic realm="Dolphin HTTPS NAS WebDAV"'},
        )
    try:
        raw = base64.b64decode(auth_header[6:]).decode("utf-8")
        username, _, password = raw.partition(":")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid Basic auth header")

    cfg = load_config()
    user_rec = find_user_record(cfg, username) if cfg else None
    if not cfg or not user_rec:
        client_ip = request.client.host if request.client else "-"
        log_audit("WEBDAV_AUTH_FAILED", client_ip, f"User={username}")
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": 'Basic realm="Dolphin HTTPS NAS WebDAV"'},
        )
    try:
        ph.verify(user_rec["password_hash"], password)
    except VerifyMismatchError:
        client_ip = request.client.host if request.client else "-"
        log_audit("WEBDAV_AUTH_FAILED", client_ip, f"User={username}")
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": 'Basic realm="Dolphin HTTPS NAS WebDAV"'},
        )
    return cfg, user_rec


def resolve_dav_path(cfg: dict, user_rec: dict, sub_path: str, write_required: bool = False) -> tuple[str | None, Path | None]:
    """Map /webdav/<share_id>/<rel_path> with strict per-user sandbox & RBAC enforcement."""
    clean = sub_path.strip("/")
    if not clean:
        return None, None
    parts = clean.split("/", 1)
    share_id = parts[0]
    rel = parts[1] if len(parts) > 1 else ""
    role = user_rec.get("role", "admin")
    uname = user_rec["username"]

    if share_id.startswith("home_") or share_id == "My Private Files":
        target_user = uname if share_id == "My Private Files" else share_id[len("home_"):]
        if role != "admin" and (target_user != uname or not user_rec.get("sandbox", True)):
            raise HTTPException(status_code=403, detail="Access denied to another user's sandbox")
        sandbox = get_user_sandbox_dir(cfg, target_user)
        if not sandbox:
            raise HTTPException(status_code=404, detail="Sandbox not found")
        return f"home_{target_user}", safe_resolve_path(str(sandbox), rel)


    if role != "admin":
        perm = user_rec.get("permissions", {}).get(share_id, "none")
        if perm == "none":
            raise HTTPException(status_code=403, detail="No access to this share")
        if write_required and perm != "write":
            raise HTTPException(status_code=403, detail="Read-only access on this share")

    matched = next(
        (s for s in cfg.get("shares", []) if s["id"] == share_id or s["name"] == share_id),
        None,
    )
    if not matched:
        raise HTTPException(status_code=404, detail="Share not found")
    if not matched.get("online", True) and role != "admin":
        raise HTTPException(status_code=503, detail=f"Drive '{matched['name']}' is currently offline for maintenance")

    real_id = matched["id"]
    if role != "admin":
        perm = user_rec.get("permissions", {}).get(real_id, "none")
        if perm == "none":
            raise HTTPException(status_code=403, detail="No access to this share")
        if write_required and perm != "write":
            raise HTTPException(status_code=403, detail="Read-only access on this share")
    return real_id, safe_resolve_path(matched["path"], rel)

def _prop_xml(href: str, display_name: str, is_dir: bool, size: int, mtime: float) -> ET.Element:
    resp = ET.Element("{DAV:}response")
    ET.SubElement(resp, "{DAV:}href").text = href
    propstat = ET.SubElement(resp, "{DAV:}propstat")
    prop = ET.SubElement(propstat, "{DAV:}prop")
    ET.SubElement(prop, "{DAV:}displayname").text = display_name
    rtype = ET.SubElement(prop, "{DAV:}resourcetype")
    if is_dir:
        ET.SubElement(rtype, "{DAV:}collection")
    else:
        ET.SubElement(prop, "{DAV:}getcontentlength").text = str(size)
    dt_str = dt.datetime.fromtimestamp(mtime, tz=dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
    iso_str = dt.datetime.fromtimestamp(mtime, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ET.SubElement(prop, "{DAV:}creationdate").text = iso_str
    ET.SubElement(prop, "{DAV:}getlastmodified").text = dt_str
    ET.SubElement(prop, "{DAV:}getetag").text = f'"{int(mtime)}-{size}"'
    ET.SubElement(propstat, "{DAV:}status").text = "HTTP/1.1 200 OK"
    return resp


@router.api_route(
    "/{full_path:path}",
    methods=["LOCK", "UNLOCK","OPTIONS", "PROPFIND", "GET", "HEAD", "PUT", "MKCOL", "DELETE", "MOVE", "COPY"],
)
async def handle_webdav(request: Request, full_path: str = ""):
    method = request.method.upper()
    if method == "OPTIONS":
        return Response(
            status_code=200,
            headers={
                "Allow": "OPTIONS, PROPFIND, GET, HEAD, PUT, MKCOL, DELETE, MOVE, COPY",
                "DAV": "1, 2",
                "MS-Author-Via": "DAV",
            },
        )

    is_write = method in ("PUT", "MKCOL", "DELETE", "MOVE", "COPY")

    cfg, user_rec = authenticate_webdav(request)
    share_id, target = resolve_dav_path(cfg, user_rec, full_path, write_required=is_write)

    if method == "PROPFIND":
        depth = request.headers.get("Depth", "1")
        ET.register_namespace("D", "DAV:")
        multistatus = ET.Element("{DAV:}multistatus")

        if target is None:
            multistatus.append(_prop_xml("/webdav/", "DolphinNAS", True, 0, dt.datetime.now().timestamp()))
            if depth != "0":
                role = user_rec.get("role", "admin")
                uname = user_rec["username"]
                if role != "admin" and user_rec.get("sandbox", True):
                    sb = get_user_sandbox_dir(cfg, uname)
                    if sb and sb.exists():
                        multistatus.append(_prop_xml(f"/webdav/home_{urllib.parse.quote(uname)}/", "My Private Files", True, 0, sb.stat().st_mtime))
                perms = user_rec.get("permissions", {})
                for s in cfg.get("shares", []):
                    if role != "admin" and (perms.get(s["id"], "none") == "none" or not s.get("online", True)):
                        continue
                    s_root = Path(s["path"]).expanduser().resolve()
                    mtime = s_root.stat().st_mtime if s_root.exists() else dt.datetime.now().timestamp()
                    href = f"/webdav/{urllib.parse.quote(s['name'])}/"
                    multistatus.append(_prop_xml(href, s["name"], True, 0, mtime))
        else:
            if not target.exists():
                raise HTTPException(status_code=404, detail="Not found")
            st = target.stat()
            base_href = "/webdav/" + "/".join(urllib.parse.quote(p) for p in full_path.strip("/").split("/"))
            if target.is_dir() and not base_href.endswith("/"):
                base_href += "/"
            multistatus.append(_prop_xml(base_href, target.name, target.is_dir(), st.st_size, st.st_mtime))

            if target.is_dir() and depth != "0":
                for child in target.iterdir():
                    if child.name.startswith(".") or child.name.lower() in BLOCKED_NAMES or child.name == ".dolphin_trash":
                        continue
                    try:
                        cst = child.stat()
                        chref = base_href + urllib.parse.quote(child.name) + ("/" if child.is_dir() else "")
                        multistatus.append(_prop_xml(chref, child.name, child.is_dir(), cst.st_size, cst.st_mtime))
                    except OSError:
                        continue

        xml_bytes = ET.tostring(multistatus, encoding="utf-8", xml_declaration=True)
        return Response(content=xml_bytes, status_code=207, media_type="application/xml; charset=utf-8")

    if target is None:
        raise HTTPException(status_code=403, detail="Operation not allowed on WebDAV root")

    if method in ("GET", "HEAD"):
        if not target.is_file():
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(path=target, filename=target.name)

    if method == "PUT" and share_id.startswith("home_"):
        check_user_quota_available(load_config() or {}, share_id[len("home_"):], int(request.headers.get("content-length") or 0))

    if method == "PUT":
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as out:
            async for chunk in request.stream():
                out.write(chunk)
        if is_mobile_request(request):
            is_clean, reason = scan_file_for_malware(target, target.name)
            if not is_clean:
                client_ip = request.client.host if request.client else "-"
                quarantine_and_reject(target, getattr(request.state, "user", "webdav-mobile"), target.name, reason, client_ip)
        return Response(status_code=201)

    if method == "MKCOL":
        if target.exists():
            raise HTTPException(status_code=405, detail="Already exists")
        target.mkdir(parents=True, exist_ok=False)
        return Response(status_code=201)

    if method == "DELETE":
        if not target.exists():
            raise HTTPException(status_code=404, detail="Not found")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        return Response(status_code=204)

    if method in ("MOVE", "COPY"):
        dest_hdr = request.headers.get("Destination", "")
        dest_url = urllib.parse.urlparse(dest_hdr)
        dest_rel = urllib.parse.unquote(dest_url.path)
        if not dest_rel.startswith("/webdav/"):
            raise HTTPException(status_code=400, detail="Invalid Destination header")
        _, dest_target = resolve_dav_path(cfg, user_rec, dest_rel[len("/webdav/"):], write_required=True)
        if dest_target is None or not target.exists():
            raise HTTPException(status_code=404, detail="Source or destination missing")
        dest_target.parent.mkdir(parents=True, exist_ok=True)
        if method == "MOVE":
            shutil.move(str(target), str(dest_target))
        elif target.is_dir():
            shutil.copytree(target, dest_target, dirs_exist_ok=True)
        else:
            shutil.copy2(target, dest_target)
        return Response(status_code=201)

    if method == "LOCK":
        token = "opaquelocktoken:dolphin-nas-lock"
        lock_xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock>'
            '<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope>'
            f'<D:depth>infinity</D:depth><D:timeout>Second-3600</D:timeout><D:locktoken><D:href>{token}</D:href></D:locktoken>'
            '</D:activelock></D:lockdiscovery></D:prop>'
        )
        return Response(content=lock_xml, status_code=200, media_type="application/xml", headers={"Lock-Token": f"<{token}>"})

    if method == "UNLOCK":
        return Response(status_code=204)

    raise HTTPException(status_code=405, detail="Method not allowed")
