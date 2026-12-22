"""Rute: Windows Update și alerte (Discord, e-mail)."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import alerts
from ..auth import require_user
from ..web import _body, _code_ok, _err

router = APIRouter()


# ============================ WINDOWS UPDATE ============================


# ============================ ALERTE ============================
@router.get("/api/alerts")
def api_alerts(s=Depends(require_user)):
    return {**alerts.public_cfg(), "history": alerts.history()}


@router.post("/api/alerts")
async def api_alerts_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if alerts.needs_code(d) and not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return alerts.save(d, s["user"])
    except alerts.AlertError as e:
        _err(e)


@router.post("/api/alerts/test")
async def api_alerts_test(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        return await run_in_threadpool(alerts.test, str(d.get("channel", "")))
    except alerts.AlertError as e:
        _err(e)
