"""Rute: Repornirea și oprirea serverului; placa video."""
import socket

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import accessguard, gpu, power
from ..auth import audit, require_user
from ..web import _body, _err, _need_code, _wa

router = APIRouter()


# ============================ ALIMENTARE (repornire / oprire) ============================
@router.get("/api/power")
def api_power(s=Depends(require_user)):
    return power.status()


@router.post("/api/power")
async def api_power_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("action") == "cancel":
        await run_in_threadpool(_wa, power.cancel, s["user"])
        audit(s["user"], "alimentare", "repornire/oprire programată anulată", s["ip_now"])
        return {"ok": True}
    if d.get("action") == "shutdown":
        _wa(accessguard.check_shutdown, s["ip_now"])
    _need_code(s, d)
    if d.get("action") == "shutdown" and str(d.get("confirm", "")).strip().upper() != socket.gethostname().upper():
        _err(Exception("Pentru oprire scrie numele serverului exact."))
    p = await run_in_threadpool(_wa, power.schedule, str(d.get("action")), str(d.get("when")), int(d.get("minutes") or 0),
                                str(d.get("at") or ""), str(d.get("reason") or ""), s["user"])
    audit(s["user"], "alimentare", f"{'repornire' if p['action'] == 'restart' else 'oprire'} la {p['at']} ({p['reason']})", s["ip_now"])
    return {"ok": True, "pending": p}


# ============================ PLACĂ VIDEO ============================
@router.get("/api/gpu")
def api_gpu(s=Depends(require_user)):
    return gpu.status()
