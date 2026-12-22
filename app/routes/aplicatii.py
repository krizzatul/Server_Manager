"""Rute: Aplicațiile legate de panou: ARK Server Manager și eSurvey AI Hub."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import ark, hub, hubpublic
from ..auth import audit, require_user
from ..monitor import monitor
from ..web import _body, _err, _need_code

router = APIRouter()


# ============================ ARK SERVER MANAGER ============================
@router.get("/api/ark/overview")
def api_ark(s=Depends(require_user)):
    stats = {p["pid"]: p for p in monitor.get_processes()}
    return ark.overview(stats)


@router.post("/api/ark/dir")
async def api_ark_dir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        ark.set_dir(str(d.get("dir", "")))
    except ark.ArkError as e:
        _err(e)
    audit(s["user"], "ARK: dosarul managerului", str(d.get("dir")), s["ip_now"])
    return {"ok": True}


# ============================ eSURVEY AI HUB ============================
@router.get("/api/hub/overview")
async def api_hub(s=Depends(require_user)):
    return await run_in_threadpool(hub.overview)


@router.post("/api/hub/dir")
async def api_hub_dir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        hub.set_dir(str(d.get("dir", "")))
    except hub.HubError as e:
        _err(e)
    audit(s["user"], "AI Hub: dosarul aplicației", str(d.get("dir")), s["ip_now"])
    return {"ok": True}


@router.get("/api/hub/public")
async def api_hub_public(s=Depends(require_user)):
    return await run_in_threadpool(hubpublic.status)


@router.post("/api/hub/public")
async def api_hub_public_set(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        if d.get("enable"):
            await run_in_threadpool(hubpublic.enable, str(d.get("domain", "")), s["user"])
        else:
            await run_in_threadpool(hubpublic.disable, s["user"])
    except hub.HubError as e:
        _err(e)
    audit(s["user"], "AI Hub: acces din internet", f"pornire {d.get('domain')}" if d.get("enable") else "oprire", s["ip_now"])
    return {"ok": True}


@router.get("/api/hub/update")
async def api_hub_update(force: int = 0, s=Depends(require_user)):
    return await run_in_threadpool(hub.check_update, bool(force))


@router.get("/api/hub/install")
def api_hub_install_state(s=Depends(require_user)):
    return hub.install_state()


@router.post("/api/hub/install")
async def api_hub_install(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        hub.install(str(d.get("admin", "")), str(d.get("password", "")), str(d.get("token", "")), str(d.get("name", "")),
                    update=bool(d.get("update")))
    except hub.HubError as e:
        _err(e)
    audit(s["user"], "AI Hub: " + ("actualizare pornită" if d.get("update") else "instalare pornită"),
          "" if d.get("update") else f"administrator {d.get('admin', '')}", s["ip_now"])
    return {"ok": True}
