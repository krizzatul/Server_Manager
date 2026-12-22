"""Rute: Firewall: expunerea la internet și blocarea pe țări."""
import time

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import geoblock, geoip, security, winops
from ..auth import audit, require_user
from ..web import _body, _code_ok, _err

router = APIRouter()


@router.get("/api/firewall/exposure")
def api_fw_exposure(force: bool = False, s=Depends(require_user)):
    try:
        raw = security._raw(force)
    except (winops.WinOpsError, security.SecurityError) as e:
        _err(e)
    items = security.exposure(raw)
    for it in items:
        it["country_note"] = None
    return {"items": items, "rdp_port": raw.get("rdpPort"), "protected": winops.protected_rules(), "time": time.time()}


@router.post("/api/firewall/rule/restrict")
async def api_fw_restrict(request: Request, s=Depends(require_user)):
    d = await _body(request)
    name = str(d.get("name", ""))
    if not security._is_private(s["ip_now"]):
        _err(Exception("Ești conectat din afara rețelei locale — fă această schimbare din birou, ca să nu-ți tai singur accesul."))
    try:
        winops.firewall_rule_restrict(name)
    except winops.WinOpsError as e:
        _err(e)
    security._cache.pop("raw", None)
    audit(s["user"], "firewall: regulă restrânsă la rețeaua locală", str(d.get("display") or name), s["ip_now"])
    return {"ok": True}


@router.get("/api/firewall/geo")
def api_geo(s=Depends(require_user)):
    st = geoblock.status()
    st["you"] = {"ip": s["ip_now"], "country": geoip.country(s["ip_now"]) if geoip.available() else None}
    st["countries"] = geoip.countries() if geoip.available() else {}
    return st


@router.post("/api/firewall/geo/download")
async def api_geo_download(s=Depends(require_user)):
    try:
        await run_in_threadpool(geoip.download)
    except geoip.GeoError as e:
        _err(e)
    return geoblock.status()


@router.post("/api/firewall/geo")
async def api_geo_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return await run_in_threadpool(geoblock.save, d, s["user"], s["ip_now"])
    except (geoblock.GeoBlockError, geoip.GeoError) as e:
        _err(e)
