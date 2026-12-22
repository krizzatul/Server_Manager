"""Rute: Rețea."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import network
from ..auth import audit, require_user
from ..web import _body, _cc, _err, _need_code, _wa

router = APIRouter()


@router.get("/api/net/adapters")
def api_net_adapters(s=Depends(require_user)):
    return _wa(network.adapters)


@router.post("/api/net/adapters")
async def api_net_adapters_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    if a == "dns":
        _need_code(s, d)
        msg = await run_in_threadpool(_wa, network.set_dns, str(d.get("name", "")), list(d.get("servers") or []))
    elif a in ("enable", "disable"):
        _need_code(s, d)
        msg = await run_in_threadpool(_wa, network.set_enabled, str(d.get("name", "")), a == "enable")
    elif a == "flushdns":
        msg = await run_in_threadpool(_wa, network.flush_dns)
    else:
        _err(Exception("Acțiune necunoscută."))
    audit(s["user"], "rețea", msg, s["ip_now"])
    return {"ok": True, "message": msg}


@router.post("/api/net/diag")
async def api_net_diag(request: Request, s=Depends(require_user)):
    d = await _body(request)
    t, host = d.get("tool"), str(d.get("host", ""))
    if t == "ping":
        return await run_in_threadpool(_wa, network.ping, host, int(d.get("count") or 4))
    if t == "trace":
        return await run_in_threadpool(_wa, network.traceroute, host, int(d.get("max") or 30), _cc)
    if t == "port":
        return await run_in_threadpool(_wa, network.port, host, int(d.get("port") or 0))
    if t == "dns":
        return await run_in_threadpool(_wa, network.dns, host, str(d.get("type") or "A"), str(d.get("server") or ""))
    _err(Exception("Unealtă necunoscută."))


@router.get("/api/net/speed")
def api_net_speed(s=Depends(require_user)):
    return network.speed_status()


@router.post("/api/net/speed")
def api_net_speed_start(s=Depends(require_user)):
    r = _wa(network.speed_start, s["user"])
    audit(s["user"], "rețea", "test de viteză pornit", s["ip_now"])
    return r
