import io
import shutil
import stat as stat_mod
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from server import BLOCKED_NAMES, load_config, require_auth, safe_resolve_path

router = APIRouter(prefix="/api/files", dependencies=[Depends(require_auth)])
CHUNK_SIZE = 1024 * 1024  # 1 MB streaming chunks


class PathAction(BaseModel):
    share: str
    path: str


class RenameMoveCopyAction(BaseModel):
    share: str
    src_path: str
    dest_share: str | None = None
    dest_path: str


def resolve_share_target(share_id: str, rel_path: str = "") -> Path:
    cfg = load_config()
    if not cfg:
        raise HTTPException(status_code=400, detail="NAS is not configured")
    share_map = {s["id"]: s["path"] for s in cfg.get("shares", [])}
    if share_id not in share_map:
        raise HTTPException(status_code=404, detail="Unknown storage share")
    return safe_resolve_path(share_map[share_id], rel_path)


@router.get("/list")
def list_files(share: str = Query(...), path: str = Query("")) -> dict[str, Any]:
    target_dir = resolve_share_target(share, path)
    if not target_dir.exists() or not target_dir.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found")

    items = []
    try:
        for entry in target_dir.iterdir():
            if entry.name.lower() in BLOCKED_NAMES:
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


@router.post("/upload")
async def upload_file(
    share: str = Form(...),
    path: str = Form(""),
    file: UploadFile = File(...),
):
    dest_dir = resolve_share_target(share, path)
    if not dest_dir.is_dir():
        raise HTTPException(status_code=400, detail="Target upload folder does not exist")
    safe_name = Path(file.filename or "upload.bin").name
    dest_file = resolve_share_target(share, f"{path}/{safe_name}".strip("/"))

    with dest_file.open("wb") as out:
        while chunk := await file.read(CHUNK_SIZE):
            out.write(chunk)
    return {"status": "uploaded", "name": safe_name}


@router.get("/download")
def download_item(share: str = Query(...), path: str = Query(...)):
    target = resolve_share_target(share, path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if target.is_file():
        return FileResponse(path=target, filename=target.name)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in target.rglob("*"):
            if any(p.lower() in BLOCKED_NAMES for p in item.parts):
                continue
            if item.is_file():
                zf.write(item, arcname=item.relative_to(target.parent))
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{target.name}.zip"'},
    )
