"""Rute: iDRAC: starea hardware."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import energy, fans, idrac, idracset
from ..auth import require_user
from ..web import _body, _code_ok, _err, _need_code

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


# ----------------------------------------------------------------- ventilatoarele după temperatura plăcii video
@router.get("/api/fans")
def api_fans(s=Depends(require_user)):
    return fans.status()


async def _change(request: Request, s, fn):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        return await run_in_threadpool(fn, d, s["user"])
    except idrac.IdracError as e:
        _err(e)


@router.post("/api/fans/check")
async def api_fans_check(request: Request, s=Depends(require_user)):
    await _body(request)
    try:
        return await run_in_threadpool(fans.check)
    except idrac.IdracError as e:
        _err(e)


@router.post("/api/fans/enable")
async def api_fans_enable(request: Request, s=Depends(require_user)):
    return await _change(request, s, fans.enable)


@router.post("/api/fans/thresholds")
async def api_fans_thresholds(request: Request, s=Depends(require_user)):
    return await _change(request, s, fans.set_thresholds)


@router.post("/api/fans/disable")
async def api_fans_disable(request: Request, s=Depends(require_user)):
    return await _change(request, s, lambda d, user: fans.disable(user))


# ----------------------------------------------------------------- setările de alimentare și de răcire din iDRAC
@router.get("/api/idrac/settings")
def api_idrac_settings(refresh: int = 0, s=Depends(require_user)):
    try:
        return idracset.get(bool(refresh))
    except idrac.IdracError as e:
        _err(e)


@router.post("/api/idrac/settings")
async def api_idrac_settings_change(request: Request, s=Depends(require_user)):
    return await _change(request, s, idracset.change)


@router.post("/api/idrac/ssh-key")
async def api_idrac_ssh_key(request: Request, s=Depends(require_user)):
    return await _change(request, s, idracset.trust)


# ----------------------------------------------------------------- consumul
@router.get("/api/energy")
def api_energy(s=Depends(require_user)):
    return energy.status()


@router.post("/api/energy/price")
async def api_energy_price(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        return await run_in_threadpool(energy.set_price, d.get("price"), s["user"])
    except ValueError as e:
        _err(e)
