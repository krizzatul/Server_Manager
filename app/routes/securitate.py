"""Rute: Verificările de securitate și jurnalul."""
from fastapi import APIRouter, Depends, Request

from .. import security, winops
from ..auth import audit, require_user
from ..web import _body, _cc, _err

router = APIRouter()


@router.get("/api/security/checks")
def api_sec_checks(force: bool = False, s=Depends(require_user)):
    try:
        return security.checks(force)
    except (security.SecurityError, winops.WinOpsError) as e:
        _err(e)


@router.post("/api/security/fix")
async def api_sec_fix(request: Request, s=Depends(require_user)):
    d = await _body(request)
    fid = str(d.get("fix", ""))
    try:
        security.apply_fix(fid, s["ip_now"])
        audit(s["user"], "securitate: reparație", security.FIXES.get(fid, ("", fid))[1], s["ip_now"])
        return {"ok": True}
    except security.SecurityError as e:
        audit(s["user"], "securitate: reparație", f"{fid}: {e}", s["ip_now"], ok=False)
        _err(e)


@router.get("/api/security/autoblock")
def api_ab(s=Depends(require_user)):
    d = security.ab_overview()
    for x in d.get("blocked", []):
        x["cc"] = _cc(x["ip"])
    for x in d.get("history", []):
        x["cc"] = _cc(x.get("ip", ""))
    for x in d.get("status", {}).get("watching", []):
        x["cc"] = _cc(x["ip"])
    return d


@router.post("/api/security/autoblock")
async def api_ab_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        c = security.ab_save_cfg(d)
        audit(s["user"], "blocare automată: setări", f"{'activă' if c['enabled'] else 'oprită'}, prag {c['threshold']}/{c['window_minutes']} min, {c['block_hours']} h", s["ip_now"])
        return c
    except security.SecurityError as e:
        _err(e)


@router.post("/api/security/unblock")
async def api_unblock(request: Request, s=Depends(require_user)):
    d = await _body(request)
    ip = str(d.get("ip", ""))
    try:
        security.unblock(ip, by=s["user"], why="deblocat manual")
    except security.SecurityError as e:
        _err(e)
    audit(s["user"], "deblocare IP", ip, s["ip_now"])
    return {"ok": True}
