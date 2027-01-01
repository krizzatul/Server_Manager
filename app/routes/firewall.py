"""Rute: Regulile de firewall."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import accessguard, security, winops
from ..auth import audit, require_user
from ..web import _body, _err

router = APIRouter()


@router.get("/api/firewall/rules")
def api_fw_rules(force: bool = False, s=Depends(require_user)):
    try:
        return {"rules": winops.list_firewall_rules(force), "profiles": winops.firewall_profiles(),
                "protected": winops.protected_rules()}
    except winops.WinOpsError as e:
        _err(e)


@router.post("/api/firewall/rule")
async def api_fw_create(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        accessguard.check_block_rule(d, s["ip_now"])
        name = winops.firewall_rule_create(d)
        audit(s["user"], "firewall: regulă nouă",
              f"{d.get('display')} | {d.get('direction')} {d.get('action')} {d.get('protocol')} port {d.get('localPort')} de la {d.get('remoteAddress')}",
              s["ip_now"])
        return {"ok": True, "name": name}
    except winops.WinOpsError as e:
        _err(e)


@router.post("/api/firewall/rule/toggle")
async def api_fw_toggle(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        if d["enable"]:
            await run_in_threadpool(accessguard.check_rule_enable, str(d["name"]), s["ip_now"])
        winops.firewall_rule_toggle(str(d["name"]), bool(d["enable"]))
        audit(s["user"], "firewall: " + ("activare" if d["enable"] else "dezactivare"), str(d.get("display") or d["name"]), s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        _err(e)


@router.post("/api/firewall/rule/delete")
async def api_fw_delete(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        winops.firewall_rule_delete(str(d["name"]))
        audit(s["user"], "firewall: ștergere", str(d.get("display") or d["name"]), s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        _err(e)


@router.post("/api/firewall/logging")
async def api_fw_logging(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        winops.firewall_set_logging(bool(d.get("enable")))
        audit(s["user"], "firewall: jurnalizare blocări", "pornită" if d.get("enable") else "oprită", s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        _err(e)


@router.post("/api/firewall/block-ip")
async def api_block_ip(request: Request, s=Depends(require_user)):
    d = await _body(request)
    ip = str(d.get("ip", ""))
    if ip == s["ip_now"]:
        _err(Exception("Acesta este IP-ul tău actual — te-ai bloca singur."))
    hours = int(d.get("hours", 0) or 0)
    try:
        import ipaddress
        ipaddress.ip_address(ip)
        security.block(ip, "blocat manual din panou", 0, hours=hours, by=s["user"])
        audit(s["user"], "firewall: IP blocat", ip + (f" ({hours} h)" if hours else " (permanent)"), s["ip_now"])
        return {"ok": True}
    except ValueError:
        _err(Exception("IP invalid"))
    except winops.WinOpsError as e:
        _err(e)
