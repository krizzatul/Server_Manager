"""Rute: Fișiere."""
import shutil

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse

from .. import files, folders
from ..auth import audit, require_user
from ..web import _body, _err, _need_password

router = APIRouter()


def _own(s, *paths):
    if any(files.needs_password(p) for p in paths if p):
        _need_password(s)


@router.get("/api/files/roots")
def api_roots(s=Depends(require_user)):
    return files.roots()


@router.get("/api/files/list")
def api_list(path: str, s=Depends(require_user)):
    try:
        return files.list_dir(path)
    except files.FileError as e:
        _err(e)


@router.get("/api/files/download")
def api_download(path: str, s=Depends(require_user)):
    try:
        p = files.safe_path(path)
    except files.FileError as e:
        _err(e)
    if not p.is_file():
        _err(Exception("Nu este un fișier."))
    audit(s["user"], "descărcare", str(p), s["ip_now"])
    return FileResponse(p, filename=p.name)


@router.post("/api/files/upload")
async def api_upload(request: Request, folder: str = Form(...), file: UploadFile = File(...), s=Depends(require_user)):
    _own(s, folder)
    try:
        target = files.upload_target(folder, file.filename or "fisier")
        need = int(request.headers.get("content-length") or 0)
        if need and shutil.disk_usage(target.parent).free < need + 512 * 1024 * 1024:
            raise files.FileError("Nu e destul spațiu liber pe disc pentru acest fișier.")
        with open(target, "wb") as f:
            shutil.copyfileobj(file.file, f, length=1024 * 1024)
        audit(s["user"], "încărcare", str(target), s["ip_now"])
        return {"ok": True, "path": str(target)}
    except (files.FileError, OSError) as e:
        _err(e)


@router.post("/api/files/mkdir")
async def api_mkdir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _own(s, d.get("folder"))
    try:
        p = files.make_dir(str(d["folder"]), str(d["name"]))
        audit(s["user"], "dosar nou", str(p), s["ip_now"])
        return {"ok": True}
    except (files.FileError, OSError) as e:
        _err(e)


@router.post("/api/files/rename")
async def api_rename(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _own(s, d.get("path"))
    try:
        p = files.rename(str(d["path"]), str(d["name"]))
        audit(s["user"], "redenumire", f"{d['path']} → {p}", s["ip_now"])
        return {"ok": True}
    except (files.FileError, OSError) as e:
        _err(e)


@router.post("/api/files/delete")
async def api_delete(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _own(s, d.get("path"))
    try:
        files.delete(str(d["path"]))
        audit(s["user"], "ștergere", str(d["path"]), s["ip_now"])
        return {"ok": True}
    except (files.FileError, OSError) as e:
        _err(e)


@router.get("/api/files/text")
def api_read_text(path: str, s=Depends(require_user)):
    try:
        return files.read_text(path)
    except (files.FileError, OSError) as e:
        _err(e)


@router.post("/api/files/text")
async def api_write_text(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _own(s, d.get("path"))
    try:
        mtime = files.write_text(str(d["path"]), str(d["text"]), str(d.get("encoding", "utf-8")), bool(d.get("bom")),
                                 d.get("modified"))
        audit(s["user"], "fișier editat", str(d["path"]), s["ip_now"])
        return {"ok": True, "modified": mtime}
    except (files.FileError, OSError) as e:
        _err(e)


@router.get("/api/folders")
def api_folders(path: str = "", scope: str = "disks", write: int = 0, s=Depends(require_user)):
    """Pentru butoanele „Răsfoiește…”: subdosarele unui dosar de pe server."""
    try:
        return folders.browse(path, scope, bool(write))
    except folders.FolderError as e:
        _err(e)
