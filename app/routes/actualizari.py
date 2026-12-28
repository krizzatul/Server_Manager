"""Rute: Actualizarea panoului."""
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from .. import updater, vercode
from ..auth import audit, require_user
from ..web import _body, _err, _need_code

router = APIRouter()


@router.get("/api/update/status")
def api_upd_status(s=Depends(require_user)):
    return updater.status()


@router.post("/api/update/check")
def api_upd_check(s=Depends(require_user)):
    return updater.check(force=True)


@router.post("/api/update/source")
async def api_upd_source(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        c = updater.save_cfg(d)
        audit(s["user"], "actualizări: sursă", f"{c['repo']} ({c['branch']}), token {'setat' if c['has_token'] else 'lipsă'}, codul versiunii {'cerut' if c['need_code'] else 'NU se cere'}", s["ip_now"])
        return c
    except updater.UpdateError as e:
        _err(e)


@router.post("/api/update/github")
async def api_upd_github(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        ver = str(d.get("version_code") or "")
        if updater.cfg()["need_code"] and not ver.strip():
            raise updater.UpdateError(vercode.MISSING)
        data = await run_in_threadpool(updater.download_github)
        r = await run_in_threadpool(updater.apply, data, "GitHub", s["user"], ver)
        audit(s["user"], "actualizare pornită", f"GitHub → {r['version']}", s["ip_now"])
        return r
    except updater.UpdateError as e:
        audit(s["user"], "actualizare", str(e), s["ip_now"], ok=False)
        _err(e)


@router.post("/api/update/upload")
async def api_upd_upload(request: Request, code: str = Form(...), version_code: str = Form(""), file: UploadFile = File(...),
                         s=Depends(require_user)):
    _need_code(s, {"code": code}, critical=True)
    data = await file.read()
    try:
        r = await run_in_threadpool(updater.apply, data, f"arhivă {file.filename}", s["user"], version_code)
        audit(s["user"], "actualizare pornită", f"arhivă {file.filename} → {r['version']}", s["ip_now"])
        return r
    except updater.UpdateError as e:
        audit(s["user"], "actualizare", str(e), s["ip_now"], ok=False)
        _err(e)


@router.post("/api/update/rollback")
async def api_upd_rollback(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        updater.rollback(str(d.get("name", "")), s["user"])
        audit(s["user"], "revenire la versiunea anterioară", str(d.get("name")), s["ip_now"])
        return {"ok": True}
    except updater.UpdateError as e:
        _err(e)
