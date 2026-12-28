"""Rute: Site-ul web."""
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from .. import website
from ..auth import audit, from_proxy, require_user
from ..config import CONFIG
from ..web import _body, _err

router = APIRouter()


@router.post("/public/oferta")
async def public_offer(request: Request):
    # accesibil doar prin serverul web local (Caddy), care trimite IP-ul real în X-Forwarded-For
    if not request.client or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(404, "Not Found")
    if not from_proxy(request):
        raise HTTPException(404, "Not Found")
    ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or "?"
    try:
        d = await _body(request)
        if not isinstance(d, dict):
            raise ValueError
    except Exception:
        raise HTTPException(400, "Cerere invalidă.")
    try:
        website.add_offer(ip, d)
    except website.SiteError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.get("/api/site/overview")
def api_site_overview(s=Depends(require_user)):
    return website.overview()


@router.get("/api/site/health")
def api_site_health(s=Depends(require_user)):
    return {"cert": website.cert_info(), "dns": website.dns_check()}


@router.get("/api/site/stats")
def api_site_stats(days: int = 30, s=Depends(require_user)):
    return website.stats(max(1, min(days, 365)))


@router.post("/api/site/control")
async def api_site_control(request: Request, s=Depends(require_user)):
    d = await _body(request)
    action = str(d.get("action", ""))
    try:
        if action == "stop" and CONFIG.get("public", {}).get("active"):
            # cu adresa publică activă, panoul ascultă doar intern, iar Caddy îl publică pe portul public:
            # oprirea lui ar tăia accesul la panou (inclusiv la butonul de pornire)
            raise website.SiteError("Serverul web publică și panoul pe adresa publică; oprirea lui ar face panoul "
                                    "inaccesibil. Dezactivează întâi adresa publică din Setări → Acces, sau "
                                    "oprește doar site-ul (Site web → Setări → „Site activ”).")
        website.control(action)
        audit(s["user"], "site web", action, s["ip_now"])
        return {"ok": True}
    except website.SiteError as e:
        audit(s["user"], "site web", f"{action}: {e}", s["ip_now"], ok=False)
        _err(e)


@router.post("/api/site/caddy")
async def api_site_caddy(s=Depends(require_user)):
    """Actualizarea serverului web la versiunea verificată a panoului."""
    try:
        website.upgrade_caddy(s["user"])
    except website.SiteError as e:
        _err(e)
    audit(s["user"], "site web", f"actualizarea serverului web la {website.CADDY_VERSION} a pornit", s["ip_now"])
    return website.caddy_update()


@router.post("/api/site/settings")
async def api_site_settings(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        website.save_settings(d)
        audit(s["user"], "site web: setări", f"{d.get('domain')} {d.get('aliases')}", s["ip_now"])
        return {"ok": True}
    except website.SiteError as e:
        _err(e)


@router.get("/api/site/caddyfile")
def api_caddyfile(s=Depends(require_user)):
    return {"text": website.caddyfile()}


@router.get("/api/site/versions")
def api_site_versions(s=Depends(require_user)):
    return website.versions()


@router.post("/api/site/deploy")
async def api_site_deploy(request: Request, file: UploadFile = File(...), s=Depends(require_user)):
    data = await file.read()
    try:
        r = website.deploy(data)
        audit(s["user"], "site web: versiune nouă publicată", f"{file.filename} ({r['files']} fișiere)", s["ip_now"])
        return r
    except website.SiteError as e:
        _err(e)


@router.post("/api/site/restore")
async def api_site_restore(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        r = website.restore(str(d.get("name", "")))
        audit(s["user"], "site web: versiune restaurată", str(d.get("name")), s["ip_now"])
        return r
    except website.SiteError as e:
        _err(e)


@router.get("/api/site/offers")
def api_offers(s=Depends(require_user)):
    return website.list_offers()


@router.post("/api/site/offers/{oid}/{action}")
def api_offer_action(oid: str, action: str, s=Depends(require_user)):
    if action not in ("read", "unread", "delete"):
        _err(Exception("Acțiune necunoscută"))
    website.update_offer(oid, action)
    if action == "delete":
        audit(s["user"], "site web: cerere ștearsă", oid, s["ip_now"])
    return {"ok": True}
