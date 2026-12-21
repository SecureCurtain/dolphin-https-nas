import io
import shutil
import stat as stat_mod
import zipfile
import tarfile
import fnmatch
import hashlib
import tempfile
import mimetypes
from starlette.background import BackgroundTask
from pathlib import Path
from typing import Any
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from mobile_security import is_mobile_request, quarantine_and_reject, scan_file_for_malware

from pydantic import BaseModel

from server import BLOCKED_NAMES, check_user_quota_available, get_user_sandbox_dir, DATA_ROOT, load_config, log_audit, require_auth, safe_resolve_path

async def enforce_share_rbac(request: Request, session: dict = Depends(require_auth)) -> None:
    if session.get("role", "admin") == "admin":
        return

    uname = session.get("username", "")
    share_id = request.query_params.get("share", "")
    dest_share = ""

    if not share_id and request.method in ("POST", "PUT", "DELETE"):
        ctype = request.headers.get("content-type", "")
        if "application/json" in ctype:
            try:
                data = await request.json()
                if isinstance(data, dict):
                    share_id = str(data.get("share", ""))
                    dest_share = str(data.get("dest_share", ""))
            except Exception:
                pass
        elif "multipart/form-data" in ctype or "application/x-www-form-urlencoded" in ctype:
            try:
                form = await request.form()
                share_id = str(form.get("share", ""))
            except Exception:
                pass

    cfg = load_config()
    user = next((u for u in cfg.get("users", []) if u.get("username") == uname), None)
    perms = (user or {}).get("permissions", {})
    is_write = request.method in ("POST", "PUT", "DELETE") and not request.url.path.endswith("/batch/zip")

    is_admin = session.get("role", "admin") == "admin"
    for sid in filter(None, [share_id, dest_share]):
        if sid.startswith("home_"):
            has_sandbox = bool(is_admin and get_user_sandbox_dir(cfg, uname)) or bool(user and user.get("sandbox", True))
            if sid != f"home_{uname}" or not has_sandbox:
                raise HTTPException(status_code=403, detail="Access denied to another user's sandbox")
        elif not is_admin:
            perm = perms.get(sid, "none")
            if perm == "none":
                raise HTTPException(status_code=403, detail="No access to this share")
            if is_write and perm != "write":
                raise HTTPException(status_code=403, detail="Read-only access on this share")

router = APIRouter(prefix="/api/files", dependencies=[Depends(require_auth), Depends(enforce_share_rbac)])
CHUNK_SIZE = 1024 * 1024  # 1 MB streaming chunks


class PathAction(BaseModel):
    share: str
    path: str


class RenameMoveCopyAction(BaseModel):
    share: str
    src_path: str
    dest_share: str | None = None
    dest_path: str


def resolve_share_target(share_id: str, rel_path: str) -> Path:
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="Server setup incomplete")

    if share_id.startswith("home_"):
        uname = share_id[len("home_"):]
        sandbox = get_user_sandbox_dir(cfg, uname)
        if not sandbox:
            raise HTTPException(status_code=404, detail="User sandbox not found")
        return safe_resolve_path(str(sandbox), rel_path)

    share_rec = next((s for s in cfg.get("shares", []) if s["id"] == share_id), None)
    if not share_rec:
        raise HTTPException(status_code=404, detail="Unknown storage share")
    if not share_rec.get("online", True):
        raise HTTPException(status_code=503, detail=f"Drive '{share_rec['name']}' is currently offline for maintenance")
    return safe_resolve_path(share_rec["path"], rel_path)


@router.get("/list")
def list_files(share: str = Query(...), path: str = Query("")) -> dict[str, Any]:
    target_dir = resolve_share_target(share, path)
    if not target_dir.exists() or not target_dir.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found")

    items = []
    try:
        for entry in target_dir.iterdir():
            if entry.name.lower() in BLOCKED_NAMES or entry.name in (".dolphin_trash", ".dolphin_versions"):
                continue
            try:
                st = entry.stat()
                items.append({
                    "name": entry.name,
                    "is_dir": entry.is_dir(),
                    "size": 0 if entry.is_dir() else st.st_size,
                    "modified": st.st_mtime,
                    "mode": stat_mod.filemode(st.st_mode),
                })
            except OSError:
                continue
    except PermissionError:
        raise HTTPException(status_code=403, detail="Permission denied")

    items.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
    usage = shutil.disk_usage(target_dir)
    return {
        "items": items,
        "disk_total": usage.total,
        "disk_used": usage.used,
        "disk_free": usage.free,
    }



@router.post("/mkdir")
def create_directory(payload: PathAction):
    target_dir = resolve_share_target(payload.share, payload.path)
    target_dir.mkdir(parents=True, exist_ok=True)
    return {"status": "ok"}


@router.post("/rename")
def rename_item(payload: RenameMoveCopyAction):
    src = resolve_share_target(payload.share, payload.src_path)
    dst = resolve_share_target(payload.dest_share or payload.share, payload.dest_path)
    if not src.exists():
        raise HTTPException(status_code=404, detail="Source not found")
    if dst.exists():
        raise HTTPException(status_code=409, detail="Destination already exists")
    src.rename(dst)
    return {"status": "ok"}


@router.post("/move")
def move_item(payload: RenameMoveCopyAction):
    src = resolve_share_target(payload.share, payload.src_path)
    dst = resolve_share_target(payload.dest_share or payload.share, payload.dest_path)
    if not src.exists():
        raise HTTPException(status_code=404, detail="Source not found")
    if dst.is_dir():
        dst = dst / src.name
    shutil.move(str(src), str(dst))
    return {"status": "ok"}


@router.post("/copy")
def copy_item(payload: RenameMoveCopyAction):
    src = resolve_share_target(payload.share, payload.src_path)
    dst = resolve_share_target(payload.dest_share or payload.share, payload.dest_path)
    if not src.exists():
        raise HTTPException(status_code=404, detail="Source not found")
    if dst.is_dir():
        dst = dst / src.name
    if src.is_dir():
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)
    return {"status": "ok"}


@router.delete("/delete")
def delete_item(share: str = Query(...), path: str = Query(...)):
    target = resolve_share_target(share, path)
    share_root = resolve_share_target(share, "")
    if target == share_root or not target.exists():
        raise HTTPException(status_code=400, detail="Cannot delete share root or missing item")
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"status": "ok"}

def snapshot_existing_file(share_root: Path, target: Path, max_versions: int = 5) -> None:
    """Save a timestamped backup snapshot before overwriting an existing file."""
    if not target.is_file():
        return
    rel = target.relative_to(share_root).as_posix()
    safe_key = rel.replace("/", "__")
    ver_dir = share_root / ".dolphin_versions" / safe_key
    ver_dir.mkdir(parents=True, exist_ok=True)
    stamp = int(time_mod.time() * 1000)
    shutil.copy2(target, ver_dir / f"{stamp}__{target.name}")

    snaps = sorted(ver_dir.iterdir(), key=lambda p: p.name, reverse=True)
    for old in snaps[max_versions:]:
        old.unlink(missing_ok=True)

@router.post("/upload")
async def upload_file(
    request: Request,
    share: str = Form(...),
    path: str = Form(""),
    rel_dir: str = Form(""),
    file: UploadFile = File(...),
    session: dict = Depends(require_auth),
):
    target_sub = f"{path}/{rel_dir}".strip("/") if rel_dir else path
    dest_dir = resolve_share_target(share, target_sub)
    dest_dir.mkdir(parents=True, exist_ok=True)

    safe_name = Path(file.filename or "upload.bin").name
    dest_file = resolve_share_target(share, f"{target_sub}/{safe_name}".strip("/"))
    snapshot_existing_file(resolve_share_target(share, ""), dest_file)
    if share.startswith("home_"):
        check_user_quota_available(load_config() or {}, session.get("username", ""), file.size or 0)
    with dest_file.open("wb") as out:
        while chunk := await file.read(CHUNK_SIZE):
            out.write(chunk)

    if is_mobile_request(request):
        is_clean, reason = scan_file_for_malware(dest_file, safe_name)
        if not is_clean:
            client_ip = request.client.host if request.client else "-"
            quarantine_and_reject(dest_file, session.get("username", "unknown"), safe_name, reason, client_ip)

    return {"status": "uploaded", "name": safe_name}

@router.get("/download")
def download_item(share: str = Query(...), path: str = Query(...)):
    target = resolve_share_target(share, path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if target.is_file():
        return FileResponse(path=target, filename=target.name)

    tmp_dir = DATA_ROOT / "data"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=str(tmp_dir), delete=False, suffix=".zip")
    tmp_path = Path(tmp.name)
    tmp.close()

    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_STORED) as zf:
            for item in target.rglob("*"):
                if any(
                    p.lower() in BLOCKED_NAMES or p in (".dolphin_trash", ".dolphin_versions")
                    for p in item.parts
                ):
                    continue
                if item.is_file():
                    zf.write(item, arcname=item.relative_to(target.parent))
    except OSError as exc:
        tmp_path.unlink(missing_ok=True)
        if getattr(exc, "errno", None) == 28:
            raise HTTPException(status_code=507, detail="Insufficient disk space to build ZIP archive")
        raise

    return FileResponse(
        path=tmp_path,
        filename=f"{target.name}.zip",
        media_type="application/zip",
        background=BackgroundTask(lambda: tmp_path.unlink(missing_ok=True)),
    )
class SaveTextRequest(BaseModel):
    share: str
    path: str
    content: str

@router.get("/stream")
def stream_media(
    share: str = Query(...),
    path: str = Query(...),
    range_header: str | None = Header(default=None, alias="Range"),
):
    """Stream video/audio with HTTP 206 Partial Content range support for seeking."""
    target = resolve_share_target(share, path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")

    file_size = target.stat().st_size
    mime_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"

    if not range_header or not range_header.startswith("bytes="):
        return FileResponse(path=target, media_type=mime_type)

    raw_range = range_header.replace("bytes=", "").split(",")[0].strip()
    start_str, _, end_str = raw_range.partition("-")
    start = int(start_str) if start_str else 0
    end = int(end_str) if end_str else min(start + CHUNK_SIZE * 2 - 1, file_size - 1)
    end = min(end, file_size - 1)

    if start >= file_size or start > end:
        raise HTTPException(status_code=416, detail="Requested range not satisfiable")

    content_length = end - start + 1

    def iter_range():
        with target.open("rb") as f:
            f.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = f.read(min(CHUNK_SIZE, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
    }
    return StreamingResponse(iter_range(), status_code=206, media_type=mime_type, headers=headers)


@router.post("/content")
def write_text_file(
    request: Request,
    payload: SaveTextRequest,
    session: dict = Depends(require_auth),
):
    """Save edited text/code back to the file safely (with mobile AV scan gate)."""
    target = resolve_share_target(payload.share, payload.path)
    snapshot_existing_file(resolve_share_target(payload.share, ""), target)
    target.write_text(payload.content, encoding="utf-8")

    if is_mobile_request(request):
        is_clean, reason = scan_file_for_malware(target, target.name)
        if not is_clean:
            client_ip = request.client.host if request.client else "-"
            quarantine_and_reject(target, session.get("username", "unknown"), target.name, reason, client_ip)

    return {"status": "saved"}


@router.post("/content")
def write_text_file(payload: SaveTextRequest):
    """Save edited text/code back to the file safely."""
    target = resolve_share_target(payload.share, payload.path)
    snapshot_existing_file(resolve_share_target(payload.share, ""), target)
    target.write_text(payload.content, encoding="utf-8")
    return {"status": "saved"}

import time as time_mod


class TrashRestoreAction(BaseModel):
    share: str
    trash_id: str


@router.post("/trash/move")
def move_to_trash(payload: PathAction):
    """Move a file or folder into the share's .dolphin_trash directory."""
    src = resolve_share_target(payload.share, payload.path)
    share_root = resolve_share_target(payload.share, "")
    if src == share_root or not src.exists():
        raise HTTPException(status_code=400, detail="Cannot trash share root or missing item")

    trash_dir = share_root / ".dolphin_trash"
    trash_dir.mkdir(exist_ok=True)

    stamp = int(time_mod.time() * 1000)
    trash_id = f"{stamp}__{src.name}"
    dest = trash_dir / trash_id
    shutil.move(str(src), str(dest))

    # Record original relative path so it can be restored to its exact folder
    meta_file = trash_dir / f"{trash_id}.meta"
    meta_file.write_text(payload.path.lstrip("/\\"), encoding="utf-8")
    return {"status": "trashed"}


@router.get("/trash")
def list_trash(share: str = Query(...)):
    """List items inside the share's .dolphin_trash folder."""
    share_root = resolve_share_target(share, "")
    trash_dir = share_root / ".dolphin_trash"
    if not trash_dir.exists():
        return {"items": []}

    items = []
    for entry in trash_dir.iterdir():
        if entry.name.endswith(".meta"):
            continue
        meta_file = trash_dir / f"{entry.name}.meta"
        orig_path = meta_file.read_text(encoding="utf-8") if meta_file.exists() else entry.name
        st = entry.stat()
        items.append({
            "trash_id": entry.name,
            "name": entry.name.split("__", 1)[-1],
            "original_path": orig_path,
            "is_dir": entry.is_dir(),
            "size": 0 if entry.is_dir() else st.st_size,
            "deleted_at": st.st_mtime,
        })
    items.sort(key=lambda x: x["deleted_at"], reverse=True)
    return {"items": items}


@router.post("/trash/restore")
def restore_from_trash(payload: TrashRestoreAction):
    """Restore a trashed item back to its original folder inside the share."""
    share_root = resolve_share_target(payload.share, "")
    trash_dir = share_root / ".dolphin_trash"
    safe_id = Path(payload.trash_id).name
    trashed_item = trash_dir / safe_id
    meta_file = trash_dir / f"{safe_id}.meta"

    if not trashed_item.exists():
        raise HTTPException(status_code=404, detail="Trashed item not found")

    orig_rel = meta_file.read_text(encoding="utf-8") if meta_file.exists() else safe_id.split("__", 1)[-1]
    dest = resolve_share_target(payload.share, orig_rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest = dest.with_name(f"restored_{dest.name}")

    shutil.move(str(trashed_item), str(dest))
    if meta_file.exists():
        meta_file.unlink()
    return {"status": "restored"}


@router.delete("/trash/empty")
def empty_trash(share: str = Query(...)):
    """Permanently delete everything inside the share's .dolphin_trash folder."""
    share_root = resolve_share_target(share, "")
    trash_dir = share_root / ".dolphin_trash"
    if trash_dir.exists():
        shutil.rmtree(trash_dir)
    return {"status": "emptied"}


@router.get("/search")
def search_files(share: str = Query(...), path: str = Query(""), q: str = Query(...)):
    """Recursively search files and folders inside the active share."""
    base_dir = resolve_share_target(share, path)
    if not base_dir.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found")

    pattern = q.strip() if any(ch in q for ch in "*?[]") else f"*{q.strip()}*"
    matches = []
    for entry in base_dir.rglob("*"):
        if any(p.lower() in BLOCKED_NAMES or p in (".dolphin_trash", ".dolphin_versions")
for p in entry.parts):
            continue
        if fnmatch.fnmatch(entry.name.lower(), pattern.lower()):
            try:
                st = entry.stat()
                rel_to_share = entry.relative_to(resolve_share_target(share, "")).as_posix()
                matches.append({
                    "name": entry.name,
                    "rel_path": rel_to_share,
                    "is_dir": entry.is_dir(),
                    "size": 0 if entry.is_dir() else st.st_size,
                    "modified": st.st_mtime,
                    "mode": stat_mod.filemode(st.st_mode),
                })
            except OSError:
                continue
        if len(matches) >= 300:
            break
    return {"items": matches}


@router.post("/compress")
def compress_item(payload: PathAction):
    """Compress a file or folder into a .zip archive right next to it."""
    target = resolve_share_target(payload.share, payload.path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Item not found")

    zip_path = target.parent / f"{target.name}.zip"
    counter = 1
    while zip_path.exists():
        zip_path = target.parent / f"{target.name}_{counter}.zip"
        counter += 1

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zf:
        if target.is_file():
            zf.write(target, arcname=target.name)
        else:
            for item in target.rglob("*"):
                if any(p.lower() in BLOCKED_NAMES or p in (".dolphin_trash", ".dolphin_versions")
for p in item.parts):
                    continue
                if item.is_file():
                    zf.write(item, arcname=item.relative_to(target.parent))
    return {"status": "compressed", "name": zip_path.name}


@router.post("/extract")
def extract_archive(payload: PathAction):
    """Safely extract a .zip or .tar/.tar.gz archive into a folder next to it."""
    target = resolve_share_target(payload.share, payload.path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Archive file not found")

    lower = target.name.lower()
    folder_name = target.stem[:-4] if lower.endswith(".tar.gz") else target.stem
    extract_dir = resolve_share_target(
        payload.share,
        str((target.parent / folder_name).relative_to(resolve_share_target(payload.share, ""))),
    )
    extract_dir.mkdir(parents=True, exist_ok=True)

    if lower.endswith(".zip"):
        with zipfile.ZipFile(target, "r") as zf:
            for member in zf.infolist():
                dest = (extract_dir / member.filename).resolve()
                if not dest.is_relative_to(extract_dir):
                    raise HTTPException(status_code=403, detail="Unsafe path inside archive blocked")
            zf.extractall(extract_dir)
    elif lower.endswith((".tar", ".tar.gz", ".tgz")):
        with tarfile.open(target, "r:*") as tf:
            tf.extractall(extract_dir, filter="data")
    else:
        raise HTTPException(status_code=400, detail="Supported archives: .zip, .tar, .tar.gz, .tgz")

    return {"status": "extracted", "folder": extract_dir.name}

class BatchPathsRequest(BaseModel):
    share: str
    paths: list[str]


class BatchTransferRequest(BaseModel):
    share: str
    paths: list[str]
    dest_share: str
    dest_path: str
    mode: str = "copy"  # "copy" or "move"


@router.post("/batch/trash")
def batch_move_to_trash(payload: BatchPathsRequest):
    """Move multiple selected files/folders into .dolphin_trash."""
    share_root = resolve_share_target(payload.share, "")
    trash_dir = share_root / ".dolphin_trash"
    trash_dir.mkdir(exist_ok=True)

    for rel in payload.paths:
        src = resolve_share_target(payload.share, rel)
        if src == share_root or not src.exists():
            continue
        stamp = int(time_mod.time() * 1000)
        trash_id = f"{stamp}__{src.name}"
        shutil.move(str(src), str(trash_dir / trash_id))
        (trash_dir / f"{trash_id}.meta").write_text(rel.lstrip("/\\"), encoding="utf-8")
    return {"status": "trashed", "count": len(payload.paths)}


@router.post("/batch/transfer")
def batch_transfer_items(payload: BatchTransferRequest):
    """Copy or move multiple selected items to a target folder/share."""
    dest_dir = resolve_share_target(payload.dest_share, payload.dest_path)
    if not dest_dir.is_dir():
        raise HTTPException(status_code=400, detail="Destination directory does not exist")

    for rel in payload.paths:
        src = resolve_share_target(payload.share, rel)
        if not src.exists():
            continue
        dst = dest_dir / src.name
        if src == dst:
            continue
        if payload.mode == "move":
            shutil.move(str(src), str(dst))
        elif src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    return {"status": "ok", "count": len(payload.paths)}


@router.post("/batch/zip")
def batch_download_zip(payload: BatchPathsRequest):
    """Zip multiple selected files/folders into a single downloadable archive."""
    if not payload.paths:
        raise HTTPException(status_code=400, detail="No items selected")

    tmp_dir = DATA_ROOT / "data"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=str(tmp_dir), delete=False, suffix=".zip")
    tmp_path = Path(tmp.name)
    tmp.close()

    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_STORED) as zf:
            for rel in payload.paths:
                target = resolve_share_target(payload.share, rel)
                if not target.exists():
                    continue
                if target.is_file():
                    zf.write(target, arcname=target.name)
                else:
                    for item in target.rglob("*"):
                        if any(
                            p.lower() in BLOCKED_NAMES or p in (".dolphin_trash", ".dolphin_versions")
                            for p in item.parts
                        ):
                            continue
                        if item.is_file():
                            zf.write(item, arcname=item.relative_to(target.parent))
    except OSError as exc:
        tmp_path.unlink(missing_ok=True)
        if getattr(exc, "errno", None) == 28:
            raise HTTPException(status_code=507, detail="Insufficient disk space to build ZIP archive")
        raise

    return FileResponse(
        path=tmp_path,
        filename="dolphin-selection.zip",
        media_type="application/zip",
        background=BackgroundTask(lambda: tmp_path.unlink(missing_ok=True)),
    )


@router.get("/checksum")
def file_checksum(share: str = Query(...), path: str = Query(...)):
    """Compute SHA-256 and MD5 checksums for a file in 1 MB streaming chunks."""
    target = resolve_share_target(share, path)
    if not target.is_file():
        raise HTTPException(status_code=400, detail="Checksums only apply to files")

    sha256 = hashlib.sha256()
    md5 = hashlib.md5()
    with target.open("rb") as f:
        while chunk := f.read(CHUNK_SIZE):
            sha256.update(chunk)
            md5.update(chunk)

    return {
        "name": target.name,
        "sha256": sha256.hexdigest(),
        "md5": md5.hexdigest(),
    }

class RestoreVersionRequest(BaseModel):
    share: str
    path: str
    version_id: str


@router.get("/versions")
def list_file_versions(share: str = Query(...), path: str = Query(...)):
    """List saved historical snapshots for a file."""
    share_root = resolve_share_target(share, "")
    target = resolve_share_target(share, path)
    rel = target.relative_to(share_root).as_posix()
    ver_dir = share_root / ".dolphin_versions" / rel.replace("/", "__")
    if not ver_dir.exists():
        return {"versions": []}

    versions = []
    for snap in sorted(ver_dir.iterdir(), key=lambda p: p.name, reverse=True):
        st = snap.stat()
        versions.append({
            "version_id": snap.name,
            "size": st.st_size,
            "saved_at": st.st_mtime,
        })
    return {"versions": versions}


@router.post("/versions/restore")
def restore_file_version(payload: RestoreVersionRequest):
    """Restore a previous snapshot of a file (snapshotting current version first)."""
    share_root = resolve_share_target(payload.share, "")
    target = resolve_share_target(payload.share, payload.path)
    rel = target.relative_to(share_root).as_posix()
    ver_dir = share_root / ".dolphin_versions" / rel.replace("/", "__")
    snap = ver_dir / Path(payload.version_id).name
    if not snap.is_file():
        raise HTTPException(status_code=404, detail="Version snapshot not found")

    snapshot_existing_file(share_root, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(snap, target)
    return {"status": "restored"}
