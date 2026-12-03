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

from server import BLOCKED_NAMES, load_config, log_audit, safe_resolve_path

router = APIRouter(prefix="/webdav")
ph = PasswordHasher()

DAV_METHODS = [
    "OPTIONS", "PROPFIND", "GET", "HEAD", "PUT",
    "DELETE", "MKCOL", "COPY", "MOVE", "LOCK", "UNLOCK",
]


def authenticate_webdav(request: Request) -> dict:
    """Authenticate standard HTTP Basic Auth over HTTPS for native OS WebDAV clients."""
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
    if not cfg.get("setup_complete") or username != cfg.get("username"):
        client_ip = request.client.host if request.client else "-"
        log_audit("WEBDAV_AUTH_FAILED", client_ip, f"User={username}")
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": 'Basic realm="Dolphin HTTPS NAS WebDAV"'},
        )
    try:
        ph.verify(cfg["password_hash"], password)
    except VerifyMismatchError:
        client_ip = request.client.host if request.client else "-"
        log_audit("WEBDAV_AUTH_FAILED", client_ip, f"User={username}")
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": 'Basic realm="Dolphin HTTPS NAS WebDAV"'},
        )
    return cfg


def resolve_dav_path(cfg: dict, sub_path: str) -> tuple[str | None, Path | None]:
    """Map /webdav/<share_id>/<rel_path> onto a configured share root."""
    clean = sub_path.strip("/")
    if not clean:
        return None, None
    parts = clean.split("/", 1)
    share_id = parts[0]
    rel = parts[1] if len(parts) > 1 else ""
    share_map = {s["id"]: s["path"] for s in cfg.get("shares", [])}
    if share_id not in share_map:
        raise HTTPException(status_code=404, detail="Share not found")
    return share_id, safe_resolve_path(share_map[share_id], rel)


def _prop_xml(href: str, display_name: str, is_dir: bool, size: int, mtime: float) -> ET.Element:
    resp = ET.Element("{DAV:}response")
    ET.SubElement(resp, "{DAV:}href").text = href
    propstat = ET.SubElement(resp, "{DAV:}propstat")
    prop = ET.SubElement(propstat, "{DAV:}prop")
    ET.SubElement(prop, "{DAV:}displayname").text = display_name
    res_type = ET.SubElement(prop, "{DAV:}resourcetype")
    if is_dir:
        ET.SubElement(res_type, "{DAV:}collection")
    else:
        ET.SubElement(prop, "{DAV:}getcontentlength").text = str(size)
    last_mod = dt.datetime.fromtimestamp(mtime, tz=dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
    ET.SubElement(prop, "{DAV:}getlastmodified").text = last_mod
    ET.SubElement(propstat, "{DAV:}status").text = "HTTP/1.1 200 OK"
    return resp


@router.api_route("/{full_path:path}", methods=DAV_METHODS)
async def handle_webdav(full_path: str, request: Request):
    method = request.method.upper()
    if method == "OPTIONS":
        return Response(
            status_code=200,
            headers={
                "DAV": "1, 2",
                "Allow": ", ".join(DAV_METHODS),
                "MS-Author-Via": "DAV",
            },
        )

    cfg = authenticate_webdav(request)
    share_id, target = resolve_dav_path(cfg, full_path)

    if method == "PROPFIND":
        depth = request.headers.get("Depth", "1")
        ET.register_namespace("D", "DAV:")
        multistatus = ET.Element("{DAV:}multistatus")

        if target is None:
            multistatus.append(_prop_xml("/webdav/", "DolphinNAS", True, 0, dt.datetime.now().timestamp()))
            if depth != "0":
                for s in cfg.get("shares", []):
                    s_root = Path(s["path"]).expanduser().resolve()
                    mtime = s_root.stat().st_mtime if s_root.exists() else dt.datetime.now().timestamp()
                    href = f"/webdav/{urllib.parse.quote(s['id'])}/"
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
                    if child.name.lower() in BLOCKED_NAMES or child.name == ".dolphin_trash":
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

    if method == "PUT":
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as out:
            async for chunk in request.stream():
                out.write(chunk)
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
        _, dest_target = resolve_dav_path(cfg, dest_rel[len("/webdav/"):])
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
