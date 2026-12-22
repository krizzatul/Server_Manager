"""Rute: iDRAC: starea hardware."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import idrac
from ..auth import require_user
from ..web import _body, _code_ok, _err

router = APIRouter()


@router.get("/api/idrac")
def api_idrac(s=Depends(require_user)):
    return {"config": idrac.public_cfg(), **idrac.status()}


@router.get("/api/idrac/summary")
def api_idrac_summary(refresh: int = 0, s=Depends(require_user)):
    try:
        return idrac.summary(bool(refresh))
    except idrac.IdracError as e:
        _err(e)


@router.get("/api/idrac/storage")
def api_idrac_storage(refresh: int = 0, s=Depends(require_user)):
    try:
        return idrac.storage(bool(refresh))
    except idrac.IdracError as e:
        _err(e)


@router.get("/api/idrac/sel")
def api_idrac_sel(refresh: int = 0, s=Depends(require_user)):
    try:
        return idrac.sel(bool(refresh))
    except idrac.IdracError as e:
        _err(e)


@router.post("/api/idrac/config")
async def api_idrac_config(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return await run_in_threadpool(idrac.save, d, s["user"])
    except idrac.IdracError as e:
        _err(e)


@router.post("/api/idrac/accept-cert")
async def api_idrac_cert(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return await run_in_threadpool(idrac.accept_new_cert, s["user"])
    except idrac.IdracError as e:
        _err(e)
